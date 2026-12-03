"""T4.3b: the Stripe check is pinned to our Payment Link. respx only, no network."""

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from exit_archive.secrets import Secret
from exit_archive.web.app import create_app
from exit_archive.web.payments import PaymentProviderError, StripeVerifier
from exit_archive.web.settings import Settings, SettingsError
from tests.web.helpers import RecordingExport, post_job

KEY = "rk_test_FAKEFAKE"
SID = "cs_test_a1B2c3"
URL = f"https://api.stripe.com/v1/checkout/sessions/{SID}"
PLINK = "plink_OURS123"
PAID = {"payment_status": "paid", "status": "complete", "livemode": False}
LINK_URL = "https://buy.stripe.com/test_FAKE"


@pytest.fixture
def stripe() -> Iterator[Any]:
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as m:
        yield m


async def _verify(body: dict[str, Any]) -> bool:
    with respx.mock(assert_all_mocked=True) as m:
        m.get(URL).respond(200, json=body)
        async with httpx.AsyncClient() as c:
            return await StripeVerifier(Secret(KEY), c, payment_link_id=PLINK).verify(SID)


async def test_matching_link_is_paid() -> None:
    assert await _verify({**PAID, "payment_link": PLINK}) is True


async def test_other_link_is_refused() -> None:
    assert await _verify({**PAID, "payment_link": "plink_OTHER"}) is False


@pytest.mark.parametrize(
    "body", [{**PAID, "payment_link": None}, dict(PAID)], ids=["null", "absent"]
)
async def test_null_or_absent_link_is_refused(body: dict[str, Any]) -> None:
    assert await _verify(body) is False


async def test_unpaid_with_matching_link_is_refused() -> None:
    body = {**PAID, "payment_status": "unpaid", "payment_link": PLINK}
    assert await _verify(body) is False


async def test_non_string_link_is_provider_error() -> None:
    with pytest.raises(PaymentProviderError):
        await _verify({**PAID, "payment_link": 123})


async def test_mismatch_warns_once_without_ids(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    assert await _verify({**PAID, "payment_link": "plink_OTHER"}) is False
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "cs_" not in caplog.text and "plink_" not in caplog.text


@pytest.mark.parametrize("bad", ["", "prod_x", "plink_", "plink_a b", "plink_" + "a" * 251])
def test_constructor_rejects_bad_id(bad: str) -> None:
    with pytest.raises(ValueError, match="Payment Link id") as info:
        StripeVerifier(Secret(KEY), httpx.AsyncClient(), payment_link_id=bad)
    assert bad not in str(info.value) or bad == ""


def _client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path,
        payment_required=True,
        stripe_payment_link_url=LINK_URL,
        stripe_payment_link_id=PLINK,
        stripe_secret_key=Secret(KEY),
    )
    return TestClient(create_app(settings, export=RecordingExport()), raise_server_exceptions=False)


def test_other_link_refused_like_unpaid(stripe: Any, tmp_path: Path) -> None:
    results = []
    for body in ({**PAID, "payment_status": "unpaid"}, {**PAID, "payment_link": "plink_OTHER"}):
        stripe.get(URL).respond(200, json=body)
        with _client(tmp_path) as client:
            start = client.get("/start", params={"session_id": SID}, follow_redirects=False)
            post = post_job(client, session_id=SID)
            results.append((start.status_code, start.text, post.status_code, post.text))
    assert results[0] == results[1]


def test_non_string_link_is_503(stripe: Any, tmp_path: Path) -> None:
    stripe.get(URL).respond(200, json={**PAID, "payment_link": 123})
    with _client(tmp_path) as client:
        assert client.get("/start", params={"session_id": SID}).status_code == 503
        assert post_job(client, session_id=SID).status_code == 503


def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    return {
        "DATA_DIR": str(tmp_path),
        "STRIPE_SECRET_KEY": KEY,
        "STRIPE_PAYMENT_LINK_URL": LINK_URL,
        **extra,
    }


def test_settings_requires_link_id(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="STRIPE_PAYMENT_LINK_ID"):
        Settings.from_env(_env(tmp_path))


@pytest.mark.parametrize("bad", ["prod_x", "plink_", "plink_a b", "plink_" + "a" * 251])
def test_settings_rejects_bad_shape(tmp_path: Path, bad: str) -> None:
    with pytest.raises(SettingsError, match="STRIPE_PAYMENT_LINK_ID") as info:
        Settings.from_env(_env(tmp_path, STRIPE_PAYMENT_LINK_ID=bad))
    assert bad not in str(info.value)


def test_settings_link_id_valid_and_optional_when_not_required(tmp_path: Path) -> None:
    s = Settings.from_env(_env(tmp_path, STRIPE_PAYMENT_LINK_ID=PLINK))
    assert s.stripe_payment_link_id == PLINK
    off = Settings.from_env({"DATA_DIR": str(tmp_path), "PAYMENT_REQUIRED": "false"})
    assert off.stripe_payment_link_id is None


def test_link_url_error_keeps_priority(tmp_path: Path) -> None:
    env = {"DATA_DIR": str(tmp_path), "STRIPE_SECRET_KEY": KEY}
    with pytest.raises(SettingsError, match="STRIPE_PAYMENT_LINK_URL"):
        Settings.from_env(env)
