"""tools/criteria_probe.py: --base alone selects the portal, also for the pages after the first."""
import os
import sys
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

import criteria_probe  # noqa: E402
import portal  # noqa: E402


def results(sno, nxt):
    return (f'<table id="tabList"><tr><td>{sno}.</td><td>2025_X_{sno}_1</td><td>[t][r]</td><td>o</td><td>AOC</td><td></td></tr></table>'
            f'<table><tr><td class="list_footer">Total records: 2</td></tr></table>{nxt}')


def test_the_next_page_is_read_from_the_portal_of_base(monkeypatch, capsys):
    for name in ("APP", "ORIGIN"):
        monkeypatch.setattr(portal, name, getattr(portal, name))            # put back after the test
    monkeypatch.setattr(criteria_probe.so, "portal", portal)
    asked = []

    def get(session, method, url):
        asked.append(url)
        return SimpleNamespace(text=results(2, ""))
    monkeypatch.setattr(criteria_probe, "search", lambda base, over: (results(1, '<a id="loadNext" href="/nicgep/app?component=loadNext">Next</a>'), None))
    monkeypatch.setattr(criteria_probe.so, "safe_request", get)
    monkeypatch.setattr(sys, "argv", ["criteria_probe.py", "page", "--base", "https://wbtenders.gov.in/nicgep/app"])
    criteria_probe.main()
    assert asked == ["https://wbtenders.gov.in/nicgep/app?component=loadNext"]
    assert "listed 2 rows, 2 unique, 2 pages" in capsys.readouterr().out and portal.APP == "https://wbtenders.gov.in/nicgep/app"
