"""Today's Cloudflare usage against the Workers Free plan's daily limits.

Free limits are per account and reset at 00:00 UTC, so Staging and Production
add up. The script reads today's UTC totals from the GraphQL Analytics API,
projects each to the full day at the rate so far, and prints a Markdown table
with the Free limit and the projected percentage. A second table counts today's
invocations that Cloudflare stopped for exceeding a resource limit, per script.

Exit status:
    0  every projection is at or below 50% of its Free limit, none was stopped
    1  at least one projection is above 50%, or an invocation was stopped
    2  the check could not run (missing settings, HTTP or GraphQL error)

A dataset the account does not have enabled, or a field a dataset does not
offer, is reported as "not available" and left out; the other measures are
still checked and no proxy is substituted.

Environment:
    CLOUDFLARE_ANALYTICS_TOKEN  API token with Account Analytics Read only
    CLOUDFLARE_ACCOUNT_ID       the account whose usage is read

Usage:
    python3 scripts/cloudflare_usage.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Mapping, TextIO

ENDPOINT = "https://api.cloudflare.com/client/v4/graphql"
THRESHOLD_PERCENT = 50
SETTINGS = ("CLOUDFLARE_ANALYTICS_TOKEN", "CLOUDFLARE_ACCOUNT_ID")
SECONDS_PER_DAY = 24 * 60 * 60

Post = Callable[[str, dict], dict]


@dataclass(frozen=True)
class Measure:
    label: str
    dataset: str
    field: str
    limit: int
    decimals: int = 0


# Free plan daily limits, from
# https://developers.cloudflare.com/workers/platform/limits/,
# https://developers.cloudflare.com/durable-objects/platform/pricing/ and
# https://developers.cloudflare.com/d1/platform/pricing/.
MEASURES = (
    Measure("Worker requests", "workersInvocationsAdaptive", "requests", 100_000),
    Measure(
        "Durable Object requests",
        "durableObjectsInvocationsAdaptiveGroups",
        "requests",
        100_000,
    ),
    Measure(
        "Durable Object duration (GB-s)",
        "durableObjectsPeriodicGroups",
        "duration",
        13_000,
        decimals=1,
    ),
    Measure(
        "Durable Object rows read",
        "durableObjectsPeriodicGroups",
        "rowsRead",
        5_000_000,
    ),
    Measure(
        "Durable Object rows written",
        "durableObjectsPeriodicGroups",
        "rowsWritten",
        100_000,
    ),
    Measure("D1 rows read", "d1AnalyticsAdaptiveGroups", "rowsRead", 5_000_000),
    Measure("D1 rows written", "d1AnalyticsAdaptiveGroups", "rowsWritten", 100_000),
)

# The datasets that say how each invocation ended, by the label of their row.
INVOCATIONS = {
    "Worker invocations": "workersInvocationsAdaptive",
    "Durable Object invocations": "durableObjectsInvocationsAdaptiveGroups",
}
ENDING_DIMENSIONS = ("scriptName", "status")

# Cloudflare documents `exceededResources` for Workers and names the outcomes
# `exceededCpu` and `exceededMemory` elsewhere. It does not document the values
# of the Durable Object dataset, so every `exceeded...` status counts.
# https://developers.cloudflare.com/workers/observability/metrics-and-analytics/#invocation-statuses
STOPPED_PREFIX = "exceeded"

DATASETS = tuple(dict.fromkeys(measure.dataset for measure in MEASURES))


class CheckFailed(Exception):
    """The check could not run; the message says why."""


# Up to this many groups per dataset. With no dimensions requested, each
# dataset answers with one group, so this is only a ceiling.
GROUP_LIMIT = 10_000


def graphql_type(dataset: str, part: str) -> str:
    """The type of a dataset's part, e.g. AccountD1AnalyticsAdaptiveGroupsSum."""
    return f"Account{dataset[0].upper()}{dataset[1:]}{part}"


def availability_query() -> str:
    """Which datasets are enabled, and which fields and dimensions they offer."""
    enabled = " ".join(f"{name} {{ enabled }}" for name in DATASETS)
    fields = " ".join(
        f'{alias}_{name}: __type(name: "{graphql_type(name, part)}")'
        " { fields { name } }"
        for alias, part, names in (
            ("fields", "Sum", DATASETS),
            ("dimensions", "Dimensions", INVOCATIONS.values()),
        )
        for name in names
    )
    return (
        "query ($account: string!) { viewer { accounts(filter: {accountTag: $account})"
        f" {{ settings {{ {enabled} }} }} }} {fields} }}"
    )


def usage_query(fields: dict[str, list[str]], endings: list[str]) -> str:
    parts = [
        f"{name}(limit: {GROUP_LIMIT}, filter: {{date: $date}})"
        f" {{ sum {{ {' '.join(names)} }} }}"
        for name, names in fields.items()
    ] + [
        f"endings_{name}: {name}(limit: {GROUP_LIMIT}, filter: {{date: $date}})"
        f" {{ sum {{ requests }} dimensions {{ {' '.join(ENDING_DIMENSIONS)} }} }}"
        for name in endings
    ]
    return (
        "query ($account: string!, $date: Date!) { viewer {"
        f" accounts(filter: {{accountTag: $account}}) {{ {' '.join(parts)} }} }} }}"
    )


def availability(response: dict) -> dict[str, str]:
    """Maps each row that cannot be read to the reason, by label."""
    settings = account_data(response)["settings"]
    data = response.get("data") or {}

    def gap(dataset: str, needed: dict[str, tuple[str, ...]]) -> str | None:
        if not (settings.get(dataset) or {}).get("enabled"):
            return f"`{dataset}` is not enabled on this account"
        for alias, names in needed.items():
            described = data.get(f"{alias}_{dataset}") or {}
            offered = {field["name"] for field in described.get("fields") or []}
            for name in names:
                if name not in offered:
                    return f"`{dataset}` has no `{name}` field"
        return None

    gaps = {
        measure.label: gap(measure.dataset, {"fields": (measure.field,)})
        for measure in MEASURES
    } | {
        label: gap(dataset, {"fields": ("requests",), "dimensions": ENDING_DIMENSIONS})
        for label, dataset in INVOCATIONS.items()
    }
    return {label: reason for label, reason in gaps.items() if reason}


def account_data(response: dict) -> dict:
    errors = response.get("errors")
    if errors:
        messages = "; ".join(str(error.get("message", error)) for error in errors)
        raise CheckFailed(f"GraphQL error: {messages}")
    accounts = ((response.get("data") or {}).get("viewer") or {}).get("accounts")
    if not accounts:
        raise CheckFailed("GraphQL returned no account; check CLOUDFLARE_ACCOUNT_ID.")
    return accounts[0]


def http_post(token: str) -> Post:
    def post(query: str, variables: dict) -> dict:
        request = urllib.request.Request(
            ENDPOINT,
            data=json.dumps({"query": query, "variables": variables}).encode(),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            body = error.read().decode(errors="replace")[:500]
            raise CheckFailed(f"HTTP {error.code} from {ENDPOINT}: {body}") from error
        except urllib.error.URLError as error:
            raise CheckFailed(f"Could not reach {ENDPOINT}: {error.reason}") from error

    return post


def number(value: float, decimals: int) -> str:
    return f"{value:,.{decimals}f}"


def stopped_lines(data: dict, gaps: dict[str, str]) -> tuple[list[str], bool]:
    """Returns the stopped-invocations table and whether there was any."""
    lines = [
        "",
        "Invocations Cloudflare stopped today for exceeding a resource limit."
        " The check fails when there is any.",
        "",
        "| Kind | Stopped today | Script | Status |",
        "| --- | ---: | --- | --- |",
    ]
    any_stopped = False
    for label, dataset in INVOCATIONS.items():
        if label in gaps:
            lines.append(f"| {label} | - | - | not available: {gaps[label]} |")
            continue
        counts: dict[tuple[str, str], int] = {}
        for group in data.get(f"endings_{dataset}") or []:
            script, status = (
                group["dimensions"][key] or "" for key in ENDING_DIMENSIONS
            )
            if status.startswith(STOPPED_PREFIX):
                key = (script, status)
                counts[key] = counts.get(key, 0) + group["sum"]["requests"]
        scripts = ", ".join(
            f"`{script}` {count:,} ({status})"
            for (script, status), count in sorted(counts.items())
        )
        any_stopped = any_stopped or bool(counts)
        lines.append(
            f"| {label} | {sum(counts.values()):,} | {scripts or '-'}"
            f" | {'**stopped**' if counts else 'ok'} |"
        )
    return lines, any_stopped


def check(account: str, now: datetime, post: Post) -> tuple[list[str], bool]:
    """Returns the report lines and whether anything in it fails the check."""
    now_utc = now.astimezone(timezone.utc)
    midnight = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    elapsed = max((now_utc - midnight).total_seconds(), 1.0)
    date = midnight.date().isoformat()

    gaps = availability(post(availability_query(), {"account": account}))
    fields: dict[str, list[str]] = {}
    for measure in MEASURES:
        if measure.label not in gaps:
            fields.setdefault(measure.dataset, []).append(measure.field)
    endings = [name for label, name in INVOCATIONS.items() if label not in gaps]
    totals: dict[str, dict] = {}
    data: dict = {}
    if fields:
        data = account_data(
            post(usage_query(fields, endings), {"account": account, "date": date})
        )
        for name in fields:
            sums: dict[str, float] = {}
            for group in data.get(name) or []:
                for field, value in (group.get("sum") or {}).items():
                    sums[field] = sums.get(field, 0) + (value or 0)
            totals[name] = sums

    hours, rest = divmod(int(elapsed), 3600)
    lines = [
        f"## Cloudflare usage for {date} (UTC)",
        "",
        f"{hours} h {rest // 60:02d} min of the UTC day have passed"
        f" ({elapsed / SECONDS_PER_DAY:.0%}). Projections assume the rest of the"
        f" day runs at the same rate. The check fails above {THRESHOLD_PERCENT}%.",
        "",
        "| Measure | Used today | Projected for the day | Free limit"
        " | Projected % of limit | Status |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    over = False
    for measure in MEASURES:
        if measure.label in gaps:
            lines.append(
                f"| {measure.label} | - | - | {measure.limit:,} | - |"
                f" not available: {gaps[measure.label]} |"
            )
            continue
        used = totals[measure.dataset].get(measure.field, 0)
        projected = used * SECONDS_PER_DAY / elapsed
        percent = projected * 100 / measure.limit
        status = "ok"
        if percent > THRESHOLD_PERCENT:
            status = f"**over {THRESHOLD_PERCENT}%**"
            over = True
        lines.append(
            f"| {measure.label} | {number(used, measure.decimals)}"
            f" | {number(projected, measure.decimals)} | {measure.limit:,}"
            f" | {percent:.1f}% | {status} |"
        )
    stopped, any_stopped = stopped_lines(data, gaps)
    return lines + stopped, over or any_stopped


def main(
    env: Mapping[str, str] | None = None,
    now: datetime | None = None,
    post: Post | None = None,
    out: TextIO | None = None,
) -> int:
    env = os.environ if env is None else env
    now = datetime.now(timezone.utc) if now is None else now
    out = sys.stdout if out is None else out
    try:
        missing = [name for name in SETTINGS if not env.get(name)]
        if missing:
            raise CheckFailed(f"Not set: {', '.join(missing)}.")
        token, account = (env[name] for name in SETTINGS)
        lines, failed = check(account, now, post or http_post(token))
    except CheckFailed as error:
        # Error text can echo the request back, and the report is published in
        # a public run summary, so neither setting's value may appear in it.
        reason = str(error)
        for name, placeholder in zip(SETTINGS, ("<token>", "<account>")):
            if env.get(name):
                reason = reason.replace(env[name], placeholder)
        print(f"Cloudflare usage check could not run: {reason}", file=out)
        return 2
    print("\n".join(lines), file=out)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
