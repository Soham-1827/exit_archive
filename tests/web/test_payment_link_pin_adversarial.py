"""T4.3b adversarial checks for the Payment Link pin. respx only, no network."""

import logging
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from exit_archive.secrets import Secret
from exit_archive.web.app import create_app
from exit_archive.web.payments import PaymentProviderError, StripeVerifier
from exit_archive.web.settings import Settings
from tests.web.helpers import RecordingExport

KEY = "rk_test_FAKEFAKE"
SID = "cs_test_a1B2c3"
URL = f"https://api.stripe.com/v1/checkout/sessions/{SID}"
PLINK = "plink_OURS123"
PAID = {"payment_status": "paid", "status": "complete", "livemode": False}


async def _verify(body: dict[str, Any]) -> bool:
    with respx.mock(assert_all_mocked=True) as m:
        m.get(URL).respond(200, json=body)
        async with httpx.AsyncClient() as c:
            return await StripeVerifier(Secret(KEY), c, payment_link_id=PLINK).verify(SID)


async def test_expanded_object_is_provider_error() -> None:
    with pytest.raises(PaymentProviderError):
        await _verify({**PAID, "payment_link": {"id": PLINK}})


async def test_empty_string_link_refused_with_warning(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    assert await _verify({**PAID, "payment_link": ""}) is False
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


@pytest.mark.parametrize("variant", [PLINK.upper(), PLINK.lower(), PLINK + " ", " " + PLINK])
async def test_case_and_whitespace_variants_refused(variant: str) -> None:
    assert await _verify({**PAID, "payment_link": variant}) is False


async def test_livemode_mismatch_does_not_warn(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    assert await _verify({**PAID, "livemode": True, "payment_link": PLINK}) is False
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_bad_id_and_bad_key_do_not_echo() -> None:
    with pytest.raises(ValueError) as info:
        StripeVerifier(
            Secret("pk_test_SECRETVALUE"), httpx.AsyncClient(), payment_link_id="prod_X1"
        )
    assert "SECRETVALUE" not in str(info.value) and "prod_X1" not in str(info.value)


def test_from_env_keeps_id_when_payment_not_required(tmp_path: Path) -> None:
    s = Settings.from_env(
        {"DATA_DIR": str(tmp_path), "PAYMENT_REQUIRED": "false", "STRIPE_PAYMENT_LINK_ID": PLINK}
    )
    assert s.stripe_payment_link_id == PLINK


def test_direct_settings_without_id_fails_at_startup(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        payment_required=True,
        stripe_payment_link_url="https://buy.stripe.com/test_FAKE",
        stripe_secret_key=Secret(KEY),
    )
    with pytest.raises(ValueError), TestClient(create_app(settings, export=RecordingExport())):
        pass
