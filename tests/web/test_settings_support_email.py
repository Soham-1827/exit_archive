"""T4.8.1: SUPPORT_EMAIL validation; the value never leaks through errors."""

import pytest

from exit_archive.web.settings import Settings, SettingsError

BASE = {"DATA_DIR": "/data", "PAYMENT_REQUIRED": "false"}


def _env(value: str | None) -> dict[str, str]:
    env = dict(BASE)
    if value is not None:
        env["SUPPORT_EMAIL"] = value
    return env


@pytest.mark.parametrize("raw", [None, "", "   ", "\t\n"])
def test_unset_empty_whitespace_is_none(raw: str | None) -> None:
    assert Settings.from_env(_env(raw)).support_email is None


def test_valid_address_kept_and_stripped() -> None:
    assert Settings.from_env(_env("  help@example.com ")).support_email == "help@example.com"
    assert Settings.from_env(_env("a.b+c_d-e@mail.example.co")).support_email


BAD = [
    "a b@x.com",
    "a@x",
    "a@@x.com",
    '"a"@x.com',
    "a@x.com?subject=hi",
    "a@x.com,b@y.com",
    "a@x.com&cc=b@y.com",
    "<a@x.com>",
    "a@x.com\nb@y.com",
    "ä@x.com",
    "a" * 65 + "@x.com",
    "a@" + "b" * 63 + "." + "c" * 63 + "." + "d" * 63 + "." + "e" * 63 + ".com",
    "a@-x.com",
    "javascript:a@x.com",
    "a@x.c",
    "a@x.c0m",
    "a@x.com#f",
    "a@x.com%0a",
    "a@x.com/p",
]


@pytest.mark.parametrize("bad", BAD)
def test_rejected_shapes_do_not_leak(bad: str) -> None:
    with pytest.raises(SettingsError) as info:
        Settings.from_env(_env(bad))
    assert str(info.value) == "SUPPORT_EMAIL must be a plain email address"
    assert bad.strip() not in str(info.value) and bad.strip() not in repr(info.value)


def test_total_length_255_rejected() -> None:
    value = "a@" + ".".join(["b" * 60] * 4) + "." + "c" * 11  # 2 + 240 + 3 + 11 = 256ish
    value = value[:255] if len(value) >= 255 else value + "d" * (255 - len(value))
    assert len(value) == 255
    with pytest.raises(SettingsError):
        Settings.from_env(_env(value))


def test_data_dir_error_wins() -> None:
    with pytest.raises(SettingsError, match="DATA_DIR"):
        Settings.from_env({"SUPPORT_EMAIL": "bad address"})
