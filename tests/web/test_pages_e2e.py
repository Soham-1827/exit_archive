"""Browser checks for the redesigned pages: no overflow, skip link, reduced motion, screenshots.

Needs the optional ``e2e`` group (``uv run --offline --group e2e pytest -m e2e``); skips when
Playwright or Chromium is unavailable. Set EXIT_ARCHIVE_E2E_SCREENSHOT=<dir> to save screenshots.
"""

import os
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from exit_archive.web.app import create_app
from tests.web.helpers import RecordingExport, make_job_id, settings_for

pytestmark = pytest.mark.e2e

SCREENSHOT_ENV = "EXIT_ARCHIVE_E2E_SCREENSHOT"
WIDTHS_LIGHT = (375, 768, 1440)
WIDTHS_DARK = (375, 1440)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, dict[str, str]]]:
    tmp = tmp_path_factory.mktemp("site")
    app = create_app(settings_for(tmp), export=RecordingExport())
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started
    store = app.state.store
    ids = {name: make_job_id() for name in ("queued", "running", "done", "failed")}
    for job_id in ids.values():
        store.create(job_id, None)
    store.mark_running(ids["running"])
    store.update_progress(ids["running"], "records", 5, 10)
    store.mark_running(ids["done"])
    store.mark_done(ids["done"], "x.zip", "2026-12-01T00:00:00+00:00", "2099-12-08T00:00:00+00:00")
    store.mark_running(ids["failed"])
    store.update_progress(ids["failed"], "files", 1, 3)
    store.mark_failed(ids["failed"], "RuntimeError")
    paths = {
        "home": "/",
        "start": "/start",
        "privacy": "/privacy",
        "404": "/nothing-here",
        **{f"job-{name}": f"/jobs/{job_id}" for name, job_id in ids.items()},
    }
    yield f"http://127.0.0.1:{port}", paths
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        try:
            instance = p.chromium.launch()
        except Exception as exc:  # noqa: BLE001 - any launch failure means "no browser here"
            pytest.skip(f"Chromium cannot launch: {type(exc).__name__}")
        yield instance
        instance.close()


CHECKED = ("home", "start", "job-running", "404")


@pytest.mark.parametrize("width", [320, 1440])
@pytest.mark.parametrize("name", CHECKED)
def test_layout_skip_link_and_reduced_motion(
    browser: Any, site: tuple[str, dict[str, str]], name: str, width: int
) -> None:
    base, paths = site
    ctx = browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    page = ctx.new_page()
    page.goto(base + paths[name])
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert page.evaluate("document.getAnimations().length") == 0
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.classList.contains('skip')")
    box = page.locator(".skip").bounding_box()
    assert box is not None and box["y"] >= 0 and box["height"] > 0
    ctx.close()


def test_hero_is_two_columns_on_wide_screens(
    browser: Any, site: tuple[str, dict[str, str]]
) -> None:
    base, _ = site
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base + "/")
    hero = page.locator(".hero").bounding_box()
    tree = page.locator(".tree-card").bounding_box()
    assert hero is not None and tree is not None
    assert tree["x"] > hero["x"] + hero["width"] - 1
    ctx.close()


def test_screenshots(browser: Any, site: tuple[str, dict[str, str]]) -> None:
    target = os.environ.get(SCREENSHOT_ENV)
    if not target:
        pytest.skip(f"set {SCREENSHOT_ENV} to save screenshots")
    out = Path(target)
    out.mkdir(parents=True, exist_ok=True)
    base, paths = site
    for scheme, widths in (("light", WIDTHS_LIGHT), ("dark", WIDTHS_DARK)):
        for width in widths:
            ctx = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=scheme)
            page = ctx.new_page()
            for name, path in paths.items():
                page.goto(base + path)
                page.screenshot(path=str(out / f"{name}-{scheme}-{width}.png"), full_page=True)
            ctx.close()
