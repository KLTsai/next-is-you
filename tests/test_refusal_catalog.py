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

from attention_reason_cases import ATTENTION_REASON_CASES
from next_is_you.refusal_catalog import (
    ATTENTION_REASONS,
    CONFIRMED_MISMATCHES,
    END_REASONS,
    START_REFUSAL_CODES,
    SOURCE_READ_REASONS,
    RefusalCode,
)
from start_refusal_cases import START_REFUSAL_CASES

ROOT = Path(__file__).resolve().parent.parent

# Texts kept while no backend code reaches them. Each entry names the issue
# that removes it: either the code becomes real or the text goes.
KNOWN_UNREACHED_TEXTS = {"clinic_combo_mismatch"}  # #149 makes it real.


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


def backend_codes() -> set[str]:
    codes = set(START_REFUSAL_CODES) | set(ATTENTION_REASONS)
    assert codes, "the backend catalog is empty; the comparison would pass vacuously"
    return codes


def test_every_backend_code_has_a_frontend_text():
    missing = backend_codes() - frontend_text_codes()
    assert not missing, f"backend codes without a frontend text: {sorted(missing)}"


def test_every_frontend_text_has_a_backend_code_or_a_listed_exception():
    unreached = frontend_text_codes() - backend_codes() - KNOWN_UNREACHED_TEXTS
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


def test_catalog_has_no_overlap_between_refusals_and_attention_reasons():
    assert not set(START_REFUSAL_CODES) & set(ATTENTION_REASONS)


# Captain-only 403s (#238): codes of their own, outside the Start refusals,
# with no frontend text until #143 adds them.
CAPTAIN_ONLY_CODES = {RefusalCode.NOT_CAPTAIN, RefusalCode.CAPTAIN_NOT_CONFIGURED}


def test_captain_only_codes_are_not_start_refusals():
    assert not CAPTAIN_ONLY_CODES & set(START_REFUSAL_CODES)


@pytest.mark.parametrize("code", sorted(set(RefusalCode) - CAPTAIN_ONLY_CODES))
def test_each_start_refusal_has_an_http_status(code):
    assert START_REFUSAL_CODES[code] in {409, 503, 404}


def test_every_attention_reason_has_exactly_one_browser_journey_case():
    """test_attention_reason_journeys.py runs one journey per case (#394)."""
    cases = sorted(case.code for case in ATTENTION_REASON_CASES)
    assert cases == sorted(ATTENTION_REASONS)


def test_every_start_refusal_has_exactly_one_browser_journey_case():
    """test_start_refusal_journeys.py runs one journey per case (#146)."""
    cases = sorted(case.code for case in START_REFUSAL_CASES)
    assert cases == sorted(START_REFUSAL_CODES), (
        f"codes without a case: {sorted(set(START_REFUSAL_CODES) - set(cases))}; "
        f"cases without a code: {sorted(set(cases) - set(START_REFUSAL_CODES))}"
    )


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
    assert END_REASONS == {"organizer_stopped", "day_over"}


def test_the_lifecycle_ends_visits_only_with_catalog_end_reasons():
    from next_is_you import visit_lifecycle

    assert {visit_lifecycle.ORGANIZER_STOPPED, visit_lifecycle.DAY_OVER} <= END_REASONS


def test_no_code_name_is_in_two_catalog_kinds():
    kinds = {
        "start refusal": set(START_REFUSAL_CODES),
        "captain-only": {str(code) for code in RefusalCode} - set(START_REFUSAL_CODES),
        "attention reason": set(ATTENTION_REASONS),
        "source-read reason": set(SOURCE_READ_REASONS),
        "end reason": set(END_REASONS),
    }
    names = list(kinds)
    for i, first in enumerate(names):
        for second in names[i + 1 :]:
            shared = kinds[first] & kinds[second]
            assert not shared, f"{sorted(shared)} is in both {first} and {second}"
