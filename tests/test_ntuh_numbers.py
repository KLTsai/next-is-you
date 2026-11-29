"""How the NTUH detail page parser turns a shown number into a number.

The detail page usually pads a light to three digits ("008"), but a light shown
unpadded ("8") is the same number (#205 decision 6). This case is covered here,
on the normalizer, rather than by a hand-built page.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from next_is_you.ntuh_detail import MAX_NUMBER_DIGITS, parse_detail_page

# 骨科部 03診 at 10:15:24 on 2026-11-25, light 019 敬老號.
PAGE = (
    Path(__file__).parent
    / "fixtures"
    / "hospitals"
    / "ntuh_captures"
    / "detail_orth03_senior_2026-11-25_1015.html"
).read_text(encoding="utf-8")
_LIGHT = re.compile(r'(目前燈號</div>\s*<div class="number">\s*)019')


def shown_light(text: str) -> int | None:
    """The current light the parser reads from a page showing `text` as its light."""
    html, replaced = _LIGHT.subn(lambda match: match.group(1) + text, PAGE)
    assert replaced == 1
    status, observation = parse_detail_page(html)
    if status != "ok":
        # A light that is not a blank or a positive number fails the whole page.
        assert (status, observation) == ("invalid", None)
        return None
    assert observation is not None
    return observation.current_light


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("008", 8, id="padded"),
        pytest.param("8", 8, id="unpadded"),
        pytest.param("123", 123, id="three-digits"),
        pytest.param(" 008 ", 8, id="surrounding-space"),
        pytest.param(
            "9" * MAX_NUMBER_DIGITS, int("9" * MAX_NUMBER_DIGITS), id="max-digits"
        ),
    ],
)
def test_shown_number_is_read_as_its_value(text: str, expected: int) -> None:
    assert shown_light(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("　", id="blank-ideographic-space"),
        pytest.param("", id="empty"),
        pytest.param("000", id="zero"),
        pytest.param("1" * (MAX_NUMBER_DIGITS + 1), id="too-many-digits"),
    ],
)
def test_text_that_is_not_a_positive_number_is_none(text: str) -> None:
    assert shown_light(text) is None
