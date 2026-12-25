import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "captcha"))

import pytest  # noqa: E402

import scrape_organization as so  # noqa: E402


def page(text):
    return SimpleNamespace(content=text.encode())


def test_both_wordings_of_the_portals_expired_page_are_recognised():
    assert so._is_expired(page("<html>Your session in the client area has expired. A session will time out</html>"))
    assert so._is_expired(page("<html><body>Stale Session Your session has timed out. Web applications store information</body></html>"))
    assert not so._is_expired(page("<html>Tender Details Basic Details Organisation Chain</html>"))


def test_an_expired_page_after_relogin_fails_the_tender():
    with pytest.raises(so.PortalSessionExpired):
        so._must_not_be_expired(page("<html>Stale Session Your session has timed out.</html>"), "https://eprocure.gov.in/x")
    so._must_not_be_expired(page("<html>Tender Details</html>"), "https://eprocure.gov.in/x")


def test_a_details_page_without_sections_fails_the_tender(monkeypatch):
    """A portal error page that answers HTTP 200 must not be stored as a tender with empty fields."""
    pages = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "pages", "2023_NTA_745082_1")
    read = lambda n: open(os.path.join(pages, n + ".html"), encoding="utf-8", errors="ignore").read()
    monkeypatch.setattr(so, "get_thread_session", lambda **kw: None)

    def fetch(details):
        answers = [read("status"), details, read("summary")]
        monkeypatch.setattr(so, "safe_request", lambda s, m, url: SimpleNamespace(text=answers[0], content=answers.pop(0).encode()))
        return so.fetch_tender_details("https://eprocure.gov.in/x", "2023_NTA_745082_1")
    assert fetch(read("details"))[2] == read("details")
    with pytest.raises(RuntimeError, match="no sections"):
        fetch("<html><body>The system is under maintenance</body></html>")


def test_every_saved_details_page_has_sections():
    import glob
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
    files = glob.glob(os.path.join(root, "pages", "*", "details.html")) + glob.glob(os.path.join(root, "details_*.html"))
    assert len(files) >= 5
    for f in files:
        assert so.BeautifulSoup(open(f, encoding="utf-8", errors="ignore").read(), "html.parser").find("td", class_="section_head"), f
