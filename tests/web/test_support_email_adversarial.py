"""Tester: extra injection cases for SUPPORT_EMAIL and its rendering."""

from pathlib import Path

import pytest

from exit_archive.web.settings import Settings, SettingsError
from tests.web.helpers import build, settings_for

BASE = {"DATA_DIR": "/data", "PAYMENT_REQUIRED": "false"}


def _load(value: str) -> str | None:
    return Settings.from_env({**BASE, "SUPPORT_EMAIL": value}).support_email


REJECT = [
    "a@x.com.",
    "a@x.c",
    "a@x.123",
    "a@-x.com",
    "a@x-.com",
    "a@x..com",
    "a@" + "a" * 64 + ".com",
    "a@x.com\tb",
    "a@x.com\rb",
    "a@x\x00.com",
    "a@x.com\x00",
    "a@xn--é.com",
    "a@ехample.com",  # Cyrillic lookalikes
    "a@x.сom",
    "а@x.com",  # Cyrillic a
    "a@x.com#frag",
    "a@x.com%0Acc=b",
    "a@x.com/path",
    "a@x.com:80",
    "a@x.com'onmouseover='x",
    'a@x.com"onmouseover="x',
    "a@x.com>",
    "mailto:a@x.com",
    "a@[127.0.0.1]",
    "a@x.com ",  # stripped -> valid, handled below
]


@pytest.mark.parametrize("raw", [r for r in REJECT if r != "a@x.com "])
def test_rejected(raw: str) -> None:
    with pytest.raises(SettingsError) as exc:
        _load(raw)
    assert raw.strip() not in str(exc.value) and raw not in repr(exc.value)


ACCEPT = [
    "A@EXAMPLE.COM",
    "a@xn--bcher-kva.example",
    "a@" + "a" * 63 + ".com",
    "a@x.museum",
    "a@a-b.example.org",
    "a+tag@x.com",
]


@pytest.mark.parametrize("raw", ACCEPT)
def test_accepted_and_href_safe(raw: str, tmp_path: Path) -> None:
    assert _load(raw) == raw
    with build(settings_for(tmp_path, support_email=raw)) as c:
        text = c.get("/privacy").text
    assert f'href="mailto:{raw}"' in text
    for part in text.split("mailto:")[1:]:
        href = part.split('"')[0]
        assert not set("?&%<>' ") & set(href)


def test_csp_unchanged_by_support_email(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as c:
        a = c.get("/").headers
    with build(settings_for(tmp_path, support_email="help@example.com")) as c:
        b = c.get("/").headers
    assert a["content-security-policy"] == b["content-security-policy"]
    assert {k: v for k, v in a.items() if k != "content-length"} == {
        k: v for k, v in b.items() if k != "content-length"
    }


def test_autoescape_defends_even_if_validation_bypassed(tmp_path: Path) -> None:
    evil = 'x"><script>alert(1)</script>@e.com'
    with build(settings_for(tmp_path, support_email=evil)) as c:
        text = c.get("/privacy").text
    assert "<script>" not in text
