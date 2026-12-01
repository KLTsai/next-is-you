"""Reject a pull request body whose closing reference is wrapped in backticks.

GitHub links an issue to a pull request only when the closing keyword is
followed by a plain `#N`. A backticked number, which the no-mistakes pipeline
sometimes writes when it rewrites a body, links nothing, so
`closingIssuesReferences` stays empty. This check reads the body from the BODY
environment variable and exits 1 with each offending reference.
"""

from __future__ import annotations

import os
import re
import sys

KEYWORDS = "close|closes|closed|fix|fixes|fixed|resolve|resolves|resolved|refs?"
BACKTICKED = re.compile(
    rf"\b(?P<keyword>{KEYWORDS}):?\s+`+\s*(?P<ref>(?:[\w.-]+/[\w.-]+)?#\d+)\s*`+",
    re.IGNORECASE,
)


def check(body: str) -> str | None:
    """Return a failure message, or None when no closing reference is backticked."""
    found = [m.group(0) for m in BACKTICKED.finditer(body)]
    if not found:
        return None
    listed = "\n".join(f"  {text}" for text in found)
    return (
        "A closing keyword is followed by a backticked issue number, which "
        f"GitHub does not link:\n{listed}\n"
        "Write the number without backticks, for example Closes #123."
    )


def main() -> int:
    failure = check(os.environ.get("BODY", ""))
    if failure:
        print(failure, file=sys.stderr)
        return 1
    print("No closing reference in the pull request body is backticked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
