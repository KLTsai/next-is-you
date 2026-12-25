"""The backend refusal catalog and the frontend text map must name the same codes.

A backend code without a frontend text shows the organizer a generic error; a
frontend text no backend code reaches is dead wording nobody can see. Both
directions fail here (#145, seam 3 of #144).

The catalog must also have a browser journey case for every Start refusal
(#146) and for every attention reason (#394).

Fixture/mock evidence: reads the catalog module, the frontend text module and
the journey case list only, no network.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from attention_reason_cases import ATTENTION_REASON_CASES, DELIVERY_REASON_CODES
from next_is_you.recipient_lifecycle import OwnRecordProblem
from next_is_you.refusal_catalog import (
    ATTENTION_REASONS,
    ATTENTION_RULES,
    ReasonClass,
    reasons_of,
    CONFIRMED_MISMATCHES,
    END_REASONS,
    NOTICE_PLACES,
    PreLiveReadOutcome,
    START_REFUSAL_CODES,
    SOURCE_READ_REASONS,
)
from next_is_you.request_errors import (
    ACCESS_REFUSAL_ERRORS,
    REQUEST_ERROR_STATUSES,
    status_of,
)
from next_is_you.access import Refusal
from start_refusal_cases import START_REFUSAL_CASES, START_REQUEST_ERRORS

ROOT = Path(__file__).resolve().parent.parent

# Texts kept while no backend code reaches them. Each entry names the issue
# that removes it: either the code becomes real or the text goes.
KNOWN_UNREACHED_TEXTS: set[str] = set()


def frontend_text_codes() -> set[str]:
    node = shutil.which("node")
    assert node, "node is required to read the frontend text map"
    script = (
        "import { REFUSAL_TEXTS } from './frontend/src/refusal-texts.js';"
        "console.log(JSON.stringify(Object.keys(REFUSAL_TEXTS)));"
    )
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    codes = json.loads(result.stdout)
    assert codes, "the frontend text map is empty; the comparison would pass vacuously"
    return set(codes)


def frontend_only_codes() -> set[str]:
    node = shutil.which("node")
    assert node, "node is required to read the frontend text map"
    script = (
        "import { FRONTEND_ONLY_CODES } from './frontend/src/refusal-texts.js';"
        "console.log(JSON.stringify(FRONTEND_ONLY_CODES));"
    )
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return set(json.loads(result.stdout))


def backend_codes() -> set[str]:
    codes = (
        set(START_REFUSAL_CODES) | set(ATTENTION_REASONS) | set(REQUEST_ERROR_STATUSES)
    )
    assert codes, "the backend catalog is empty; the comparison would pass vacuously"
    return codes


def test_every_backend_code_has_a_frontend_text():
    missing = backend_codes() - frontend_text_codes()
    assert not missing, f"backend codes without a frontend text: {sorted(missing)}"


def test_every_frontend_text_has_a_backend_code_or_a_listed_exception():
    unreached = (
        frontend_text_codes()
        - backend_codes()
        - KNOWN_UNREACHED_TEXTS
        - frontend_only_codes()
    )
    assert not unreached, f"frontend texts no backend code reaches: {sorted(unreached)}"


def test_listed_exceptions_are_still_unreached_texts():
    """An exception that became a real code, or lost its text, must be removed."""
    texts = frontend_text_codes()
    stale = {
        code
        for code in KNOWN_UNREACHED_TEXTS
        if code in backend_codes() or code not in texts
    }
    assert not stale, f"exceptions to remove from the list: {sorted(stale)}"


def test_every_confirmed_mismatch_is_an_attention_reason():
    assert CONFIRMED_MISMATCHES <= ATTENTION_REASONS


def test_the_page_knows_which_reasons_are_delivery_problems_and_acknowledgeable():
    node = shutil.which("node")
    assert node, "node is required to read the frontend text map"
    script = (
        "import { REFUSAL_TEXTS } from './frontend/src/refusal-texts.js';"
        "const marked = (key) => Object.keys(REFUSAL_TEXTS)"
        ".filter((code) => REFUSAL_TEXTS[code][key]);"
        "console.log(JSON.stringify([marked('delivery'), marked('acknowledge')]));"
    )
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    delivery, acknowledge = map(set, json.loads(result.stdout))

    assert delivery == set(reasons_of(ReasonClass.DELIVERY_PROBLEM))
    assert acknowledge == {
        code for code, rule in ATTENTION_RULES.items() if rule.acknowledgeable
    }


def test_catalog_has_no_overlap_between_refusals_and_attention_reasons():
    assert not set(START_REFUSAL_CODES) & set(ATTENTION_REASONS)


@pytest.mark.parametrize("code", sorted(START_REFUSAL_CODES))
def test_each_start_refusal_has_an_http_status(code):
    assert START_REFUSAL_CODES[code] in {409, 503}


@pytest.mark.parametrize("code", sorted(REQUEST_ERROR_STATUSES))
def test_each_request_error_has_an_http_status_and_the_helper_finds_it(code):
    assert REQUEST_ERROR_STATUSES[code] in {400, 401, 403, 404, 409, 503}
    assert status_of(code) == REQUEST_ERROR_STATUSES[code]


def test_the_status_lookup_still_finds_every_start_refusal_and_refuses_unknown_codes():
    assert status_of("another_visit_running") == 409
    assert status_of("service_unavailable") == 503
    assert status_of("visit_not_found") == 404
    assert status_of("visit_action_not_allowed") == 409
    assert status_of("send_resume_refused") == 409
    with pytest.raises(KeyError):
        status_of("invalid_lifecycle_state")
    with pytest.raises(KeyError):
        status_of("not_a_catalog_code")


def test_every_access_refusal_maps_to_a_catalog_code():
    assert set(ACCESS_REFUSAL_ERRORS) == set(Refusal)
    for code in ACCESS_REFUSAL_ERRORS.values():
        status_of(code)


def test_the_three_403_refusals_map_to_three_codes():
    causes = (
        Refusal.NOT_ALLOWED,
        Refusal.CSRF_REJECTED,
        Refusal.NOT_AN_ACTIVE_RECIPIENT,
    )
    codes = {ACCESS_REFUSAL_ERRORS[cause] for cause in causes}
    assert len(codes) == 3
    assert {status_of(code) for code in codes} == {403}


def test_every_attention_reason_has_exactly_one_browser_journey_case():
    """test_attention_reason_journeys.py runs one journey per case (#394), and
    test_line_delivery_journeys.py the delivery reasons."""
    cases = sorted(
        [case.code for case in ATTENTION_REASON_CASES] + list(DELIVERY_REASON_CODES)
    )
    assert cases == sorted(ATTENTION_REASONS)


def test_every_start_answer_has_exactly_one_browser_journey_case():
    """test_start_refusal_journeys.py runs one journey per case (#146, #429).

    Start looks codes up in both kinds: every Start refusal, and the request
    errors a Start can answer.
    """
    cases = sorted(case.code for case in START_REFUSAL_CASES)
    answers = set(START_REFUSAL_CODES) | START_REQUEST_ERRORS
    assert cases == sorted(answers), (
        f"codes without a case: {sorted(answers - set(cases))}; "
        f"cases without a code: {sorted(set(cases) - answers)}"
    )


def test_the_request_errors_start_answers_are_request_errors():
    assert START_REQUEST_ERRORS <= set(REQUEST_ERROR_STATUSES)


def frontend_source_read_text_codes() -> set[str]:
    node = shutil.which("node")
    assert node, "node is required to read the frontend text map"
    script = (
        "import { SOURCE_READ_TEXTS } from './frontend/src/refusal-texts.js';"
        "console.log(JSON.stringify(Object.keys(SOURCE_READ_TEXTS)));"
    )
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return set(json.loads(result.stdout))


def test_every_source_read_reason_has_a_frontend_text_and_no_text_is_extra():
    texts = frontend_source_read_text_codes()
    assert SOURCE_READ_REASONS - texts == set(), "reasons without a frontend text"
    assert texts - SOURCE_READ_REASONS == set(), "frontend texts without a reason"


def test_the_api_type_lists_exactly_the_source_read_reasons():
    declaration = (ROOT / "frontend/src/organizer-api.d.ts").read_text()
    match = re.search(r"export type SourceReadReason =([^;]*);", declaration)
    assert match, "organizer-api.d.ts has no SourceReadReason type"
    assert set(re.findall(r'"([a-z_]+)"', match.group(1))) == SOURCE_READ_REASONS


def test_source_read_reasons_are_not_start_refusals_or_attention_reasons():
    assert not SOURCE_READ_REASONS & (set(START_REFUSAL_CODES) | set(ATTENTION_REASONS))


def frontend_end_reason_text_codes() -> set[str]:
    node = shutil.which("node")
    assert node, "node is required to read the frontend text map"
    script = (
        "import { END_REASON_TEXTS } from './frontend/src/refusal-texts.js';"
        "console.log(JSON.stringify(Object.keys(END_REASON_TEXTS)));"
    )
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return set(json.loads(result.stdout))


def test_every_end_reason_has_a_frontend_sentence():
    missing = END_REASONS - frontend_end_reason_text_codes()
    assert not missing, f"end reasons without a frontend sentence: {sorted(missing)}"


def test_every_frontend_end_sentence_has_an_end_reason():
    extra = frontend_end_reason_text_codes() - END_REASONS
    assert not extra, f"frontend end sentences no end reason reaches: {sorted(extra)}"


def test_the_catalog_holds_the_end_reasons_that_have_a_sentence():
    assert END_REASONS == {
        "organizer_stopped",
        "day_over",
        "number_left_list",
        "clinic_quiet",
    }


def test_the_lifecycle_ends_visits_only_with_catalog_end_reasons():
    from next_is_you import visit_lifecycle

    assert {
        visit_lifecycle.ORGANIZER_STOPPED,
        visit_lifecycle.DAY_OVER,
        visit_lifecycle.NUMBER_LEFT_LIST,
        visit_lifecycle.CLINIC_QUIET,
    } <= END_REASONS


def catalog_problems(
    kinds: dict[str, set[str]],
    request_errors: set[str],
    frontend_texts: set[str],
    frontend_only: set[str],
) -> list[str]:
    """What is wrong with the catalog and the frontend text map, one line each."""
    problems = []
    names = list(kinds)
    for i, first in enumerate(names):
        for second in names[i + 1 :]:
            shared = kinds[first] & kinds[second]
            if shared:
                problems.append(f"{sorted(shared)} is in both {first} and {second}")
    backend = set().union(*kinds.values())
    missing = request_errors - frontend_texts
    if missing:
        problems.append(f"request errors without a frontend text: {sorted(missing)}")
    textless = frontend_only - frontend_texts
    if textless:
        problems.append(
            f"frontend-only codes without a frontend text: {sorted(textless)}"
        )
    clash = frontend_only & backend
    if clash:
        problems.append(f"frontend-only codes that are backend codes: {sorted(clash)}")
    return problems


def catalog_kinds() -> dict[str, set[str]]:
    return {
        "start refusal": set(START_REFUSAL_CODES),
        "request error": {str(code) for code in REQUEST_ERROR_STATUSES},
        "attention reason": set(ATTENTION_REASONS),
        "source-read reason": set(SOURCE_READ_REASONS),
        "end reason": set(END_REASONS),
        "notice": {str(code) for code in NOTICE_PLACES},
    }


def test_the_catalog_has_no_problem():
    assert (
        catalog_problems(
            catalog_kinds(),
            catalog_kinds()["request error"],
            frontend_text_codes(),
            frontend_only_codes(),
        )
        == []
    )


def test_the_catalog_check_fails_when_a_request_error_has_no_frontend_text():
    kinds = catalog_kinds() | {"request error": {"session_expired", "brand_new_error"}}
    problems = catalog_problems(
        kinds, kinds["request error"], frontend_text_codes(), frontend_only_codes()
    )
    assert problems == ["request errors without a frontend text: ['brand_new_error']"]


def test_the_catalog_check_fails_when_a_frontend_only_code_equals_a_backend_code():
    problems = catalog_problems(
        catalog_kinds(),
        set(),
        frontend_text_codes(),
        frontend_only_codes() | {"session_expired"},
    )
    assert problems == [
        "frontend-only codes that are backend codes: ['session_expired']"
    ]


def test_the_catalog_check_fails_when_a_frontend_only_code_has_no_text():
    problems = catalog_problems(
        catalog_kinds(),
        set(),
        frontend_text_codes(),
        frontend_only_codes() | {"brand_new_unreachable"},
    )
    assert problems == [
        "frontend-only codes without a frontend text: ['brand_new_unreachable']"
    ]


def test_the_catalog_check_fails_when_a_code_is_in_two_kinds():
    kinds = catalog_kinds() | {"end reason": {"day_over", "session_expired"}}
    problems = catalog_problems(kinds, set(), frontend_text_codes(), set())
    assert problems == ["['session_expired'] is in both request error and end reason"]


def test_service_unreachable_is_the_one_frontend_only_code():
    assert frontend_only_codes() == {"service_unreachable"}


def test_every_pre_live_read_outcome_has_a_frontend_text_and_no_text_is_extra():
    node = shutil.which("node")
    assert node, "node is required to read the frontend text map"
    script = (
        "import { PRE_LIVE_OUTCOME_TEXTS } from './frontend/src/refusal-texts.js';"
        "console.log(JSON.stringify(Object.keys(PRE_LIVE_OUTCOME_TEXTS)));"
    )
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert set(json.loads(result.stdout)) == {o.value for o in PreLiveReadOutcome}


def frontend_notice_texts() -> dict[str, dict[str, dict[str, str]]]:
    node = shutil.which("node")
    assert node, "node is required to read the frontend text map"
    script = (
        "import { NOTICE_TEXTS } from './frontend/src/refusal-texts.js';"
        "console.log(JSON.stringify(NOTICE_TEXTS));"
    )
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def notice_problems(texts: dict[str, dict[str, dict[str, str]]]) -> list[str]:
    """Where the notice catalog and the frontend notice texts differ, one line each."""
    catalog = {
        f"{code}.{place}" for code, places in NOTICE_PLACES.items() for place in places
    }
    worded = {
        f"{code}.{place}"
        for code, places in texts.items()
        for place, entry in places.items()
        if entry.get("text")
    }
    named = {f"{code}.{place}" for code, places in texts.items() for place in places}
    problems = []
    if catalog - worded:
        problems.append(f"notices without a frontend text: {sorted(catalog - worded)}")
    if named - catalog:
        problems.append(
            f"frontend notice texts without a code: {sorted(named - catalog)}"
        )
    return problems


def test_every_notice_code_and_place_has_a_frontend_text_and_no_text_is_extra():
    assert notice_problems(frontend_notice_texts()) == []


def test_the_notice_check_fails_when_a_code_has_no_frontend_text():
    (problem,) = notice_problems({})
    assert problem.startswith("notices without a frontend text:")
    assert "send_interrupted.header" in problem


def test_the_notice_check_fails_when_a_place_has_no_frontend_text():
    texts = frontend_notice_texts()
    del texts["send_interrupted"]["draft_card"]
    assert notice_problems(texts) == [
        "notices without a frontend text: ['send_interrupted.draft_card']"
    ]


def test_the_notice_check_fails_when_a_frontend_notice_text_has_no_code():
    texts = frontend_notice_texts()
    texts["brand_new_notice"] = {"header": {"text": "x"}}
    assert notice_problems(texts) == [
        "frontend notice texts without a code: ['brand_new_notice.header']"
    ]


def test_the_send_interruption_notice_has_the_decided_texts():
    """The table in #160."""
    assert frontend_notice_texts()["send_interrupted"] == {
        "header": {"text": "LINE 通知暫停發送"},
        "summary": {"text": "LINE 通知暫停發送"},
        "panel_row": {
            "text": "家人暫時收不到 LINE 通知。恢復後，系統會重新讀取院方進度，再接著發 LINE 通知。"
        },
        "active_card": {
            "text": "LINE 通知暫停發送中，這筆追蹤暫時不會發通知。恢復後會先重新讀取院方進度。",
            "note": "仍可按停止追蹤。",
        },
        "draft_card": {"text": "現在可以開始，但要等恢復發送後才會發 LINE 通知。"},
    }


def test_every_own_record_problem_has_a_frontend_text_and_no_text_is_extra():
    node = shutil.which("node")
    assert node, "node is required to read the frontend text map"
    script = (
        "import { OWN_RECORD_TEXTS } from './frontend/src/refusal-texts.js';"
        "console.log(JSON.stringify(Object.keys(OWN_RECORD_TEXTS)));"
    )
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert set(json.loads(result.stdout)) == {p.value for p in OwnRecordProblem}
