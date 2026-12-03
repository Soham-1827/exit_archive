"""T4.8.2/3: support email rendering and landing copy."""

from pathlib import Path

import pytest

from tests.web.helpers import build, settings_for

MAIL = 'href="mailto:help@example.com"'


class _Unpaid:
    async def verify(self, session_id: str) -> bool:
        return False


def _pages(client) -> dict[str, tuple[str, int]]:  # type: ignore[no-untyped-def]
    out = {}
    for path in ("/", "/privacy", "/nope"):
        r = client.get(path)
        out[path] = (r.text, r.status_code)
    r = client.post("/jobs", data={"token": "x" * 20_000})
    out["413"] = (r.text, r.status_code)
    return out


def test_set_renders_expected_links(tmp_path: Path) -> None:
    with build(settings_for(tmp_path, support_email="help@example.com")) as c:
        pages = _pages(c)
    assert pages["413"][1] == 413 and pages["/nope"][1] == 404
    assert len(pages["413"][0]) < 5000
    expect = {"/": 1, "/privacy": 2, "/nope": 2, "413": 2}
    for key, n in expect.items():
        text = pages[key][0]
        assert text.count(MAIL) == n, key
        assert "mailto:" in text and "?" not in "".join(
            part.split('"')[0] for part in text.split("mailto:")[1:]
        )
    assert "Questions? Email" in pages["/"][0]
    assert "If this keeps happening, email" in pages["/nope"][0]
    assert "<h2>Contact</h2>" in pages["/privacy"][0]


def test_402_page_has_error_line(tmp_path: Path) -> None:
    cfg = settings_for(tmp_path, payment_required=True, support_email="help@example.com")
    with build(cfg, payments=_Unpaid()) as c:
        r = c.post("/jobs", data={"token": "t" * 20, "session_id": "cs_test_1"})
    assert r.status_code == 402
    assert r.text.count(MAIL) == 2


def test_unset_renders_nothing(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as c:
        pages = _pages(c)
    for text, _ in pages.values():
        assert "mailto:" not in text and "Questions? Email" not in text
        assert "<p></p>" not in text and "Contact" not in text.replace("contact", "")


def test_landing_copy(tmp_path: Path) -> None:
    with build(settings_for(tmp_path)) as c:
        text = c.get("/").text
    for line in (
        "Your records as spreadsheet files.",
        "A PDF for each invoice we could fetch.",
        "A PDF for each estimate we could fetch.",
        "A short guide to the archive.",
    ):
        assert line in text
    for old in ("One PDF per", "One spreadsheet file per", "guide to the folders"):
        assert old not in text


@pytest.mark.parametrize("name", ["base", "error", "privacy", "index"])
def test_templates_stay_static(name: str) -> None:
    src = Path(__file__).resolve().parents[2] / "src/exit_archive/web/templates" / f"{name}.html"
    text = src.read_text()
    for banned in ("<script", "<style", "style=", "http://", "https://"):
        assert banned not in text
