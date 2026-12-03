"""WCAG contrast of the colour tokens in app.css, light and dark."""

import re
from pathlib import Path

import pytest

from exit_archive.web import app as web_app

CSS = (Path(web_app.__file__).parent / "static" / "app.css").read_text(encoding="utf-8")
REQUIRED = [
    *("paper", "surface", "ink", "muted", "accent", "accent-ink"),
    *("cta", "cta-hover", "cta-ink", "focus", "good", "bad"),
]
HEX = re.compile(r"--([a-z-]+):\s*(#[0-9a-fA-F]{6})\s*;")


def _blocks() -> tuple[str, str]:
    dark_at = CSS.index("prefers-color-scheme: dark")
    light = CSS[: CSS.index(":root")]  # nothing before the first :root
    assert light.strip() == "" or "@font-face" in light
    first = CSS.index(":root")
    light_block = CSS[first : CSS.index("}", first)]
    dark_root = CSS.index(":root", dark_at)
    dark_block = CSS[dark_root : CSS.index("}", dark_root)]
    return light_block, dark_block


def _tokens(block: str) -> dict[str, str]:
    return {name: value for name, value in HEX.findall(block)}


def _lum(hex_value: str) -> float:
    def chan(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_value[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


SCHEMES = {"light": _tokens(_blocks()[0]), "dark": _tokens(_blocks()[1])}
TEXT_PAIRS = [
    ("ink", "paper"),
    ("ink", "surface"),
    ("muted", "paper"),
    ("muted", "surface"),
    ("accent", "paper"),
    ("accent", "surface"),
    ("accent-ink", "accent"),
    ("cta-ink", "cta"),
    ("cta-ink", "cta-hover"),
    ("good", "surface"),
    ("bad", "surface"),
]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_required_tokens_exist(scheme: str) -> None:
    assert set(REQUIRED) <= set(SCHEMES[scheme])


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize(("fg", "bg"), TEXT_PAIRS)
def test_text_contrast_at_least_4_5(scheme: str, fg: str, bg: str) -> None:
    tokens = SCHEMES[scheme]
    assert ratio(tokens[fg], tokens[bg]) >= 4.5, (fg, bg, ratio(tokens[fg], tokens[bg]))


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("bg", ["paper", "surface"])
def test_focus_contrast_at_least_3(scheme: str, bg: str) -> None:
    tokens = SCHEMES[scheme]
    assert ratio(tokens["focus"], tokens[bg]) >= 3.0


@pytest.mark.parametrize("scheme", SCHEMES)
def test_every_root_colour_is_a_six_digit_hex(scheme: str) -> None:
    block = _blocks()[0 if scheme == "light" else 1]
    assert not re.search(r"rgba?\(|hsla?\(|oklch\(|#[0-9a-fA-F]{3}\b|#[0-9a-fA-F]{8}\b", block)


def test_css_size_and_card_radius() -> None:
    assert len(CSS.encode()) <= 20 * 1024
    radius = re.search(r"--radius:\s*(\d+)px", CSS)
    assert radius and 14 <= int(radius.group(1)) <= 20
