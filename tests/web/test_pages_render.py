"""Rendered-page checks for the redesigned templates (no browser)."""

import re
from pathlib import Path

from tests.web.helpers import build, make_job_id, post_job, settings_for, wait_idle

HERO = "Leaving Harvest? Take every record with you."


def _job(client, status: str, stage: str | None = None, done: int = 0, total: int = 0) -> str:  # type: ignore[no-untyped-def]
    store = client.app.state.store
    job_id = make_job_id()
    store.create(job_id, None)
    if status in ("running", "failed", "done"):
        store.mark_running(job_id)
    if stage:
        store.update_progress(job_id, stage, done, total)
    if status == "failed":
        store.mark_failed(job_id, "RuntimeError")
    return job_id


def _in_order(text: str, parts: list[str]) -> None:
    pos = -1
    for part in parts:
        nxt = text.find(part, pos + 1)
        assert nxt > pos, part
        pos = nxt


def test_landing_page_content(tmp_path: Path) -> None:
    with build(settings_for(tmp_path, public_base_url=None)) as client:
        text = client.get("/").text
    assert HERO in text
    assert "Get my archive - $49" in text or "Purchase is not open yet" in text
    _in_order(text, ["Pay $49", "Paste your Harvest token", "Download your zip"])
    for needle in ("index.html", "MANIFEST.json", "id.getharvest.com/developers", "7 days"):
        assert needle in text
    assert "records/" not in text.replace("data/", "")
    assert "<details" in text
    assert text.count("<h1") == 1


def test_landing_page_has_no_dashes_or_emoji(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as client:
        for path in ("/", "/start", "/privacy"):
            text = client.get(path).text
            assert "—" not in text
            assert not re.search("[\U0001f300-\U0001faff☀-➿]", text)


def test_start_page_step_and_guide(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as client:
        text = client.get("/start").text
    assert "Step 2 of 3" in text
    assert "id.getharvest.com/developers" in text
    assert "Create new personal access token" in text
    assert "Build my archive" in text


def test_running_page_marks_copy_records(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as client:
        text = client.get(f"/jobs/{_job(client, 'running', 'records', 5, 10)}").text
    assert text.count('aria-current="step"') == 1
    assert re.search(r'aria-current="step"[^>]*>(?:(?!</li>).)*Copy records', text, re.S)
    assert "<ol" in text and "<progress" in text


def test_queued_page_has_no_current_step(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as client:
        text = client.get(f"/jobs/{_job(client, 'queued')}").text
    assert 'aria-current="step"' not in text
    assert "<ol" in text


def test_failed_page_marks_step_failed_in_text(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as client:
        text = client.get(f"/jobs/{_job(client, 'failed', 'files', 1, 3)}").text
    assert "Failed" in text
    assert 'aria-current="step"' not in text


def test_done_page_has_download_and_ready(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as client:
        location = post_job(client).headers["location"]
        wait_idle(client)
        text = client.get(location).text
    assert f"{location}/download" in text
    assert "Ready" in text


def test_expired_page_has_no_steps(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as client:
        store = client.app.state.store
        job_id = _job(client, "queued")
        store.mark_expired(job_id)
        text = client.get(f"/jobs/{job_id}").text
    assert "<ol" not in text
    assert "expired" in text


def test_font_is_served_with_security_headers(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as client:
        css = client.get("/static/app.css").text
        match = re.search(r'url\("(/static/fonts/[a-z0-9-]+\.woff2)"\)', css)
        assert match
        resp = client.get(match.group(1))
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" in resp.headers
    assert len(resp.content) > 1000
