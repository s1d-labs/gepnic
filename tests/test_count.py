"""count.py: what a worker does when the portal, the hub or the dashboard stops it."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

import count  # noqa: E402

EMPTY = {"pending": 0, "claimed": 0, "retry": 0}


def item(key="w1"):
    return {"key": key, "payload": {"org_id": "5", "org_name": "PWD", "from_date": "01/01/2020", "to_date": "31/01/2020"}}


class Hub:
    """Gives out `claims`, one answer per claim: a list of items, "paused", or an exception. Then the queue is empty."""

    def __init__(self, claims, threads=1):
        self.claims, self.settings, self.queue = list(claims), {"threads": threads}, {}
        self.completed, self.records, self.closed = [], [], None

    def claim(self, *a, **kw):
        c = self.claims.pop(0) if self.claims else []
        if isinstance(c, Exception):
            raise c
        self.settings["paused"] = c == "paused"
        self.queue = {} if c == "paused" else dict(EMPTY)
        return [] if c == "paused" else c

    def complete(self, keys, status, error="", fetched=None):
        self.completed.append((keys[0], status, error))

    def record(self, key, data):
        self.records.append(key)

    def close(self, state, note=""):
        self.closed = state

    def block(self):
        pass

    def metric(self, *a):
        pass


@pytest.fixture
def run_main(monkeypatch):
    """main() with 3 workers, a portal that counts 3 tenders in every window, and no waiting."""
    real_sleep, hubs = time.sleep, []

    def sleep(s):
        real_sleep(0.01)
        hubs[0].settings["paused"] = False                     # the owner resumes the project
    monkeypatch.setattr(count.time, "sleep", sleep)
    monkeypatch.setattr(count, "HubClient", lambda *a, **kw: hubs[0])
    monkeypatch.setattr(count, "label_matches", lambda org_id, name: True)
    monkeypatch.setattr(count.counting, "window_count", lambda *a: 3)
    monkeypatch.setattr(count, "seed_queue", lambda project, items: None)
    monkeypatch.setattr(sys, "argv", ["count.py", "--workers", "3", "--max-hours", "0.01"])
    count.ALL_DONE.clear()

    def go(hub):
        hubs.append(hub)
        t = time.time()
        try:
            count.main()
        finally:
            assert time.time() - t < 10                        # the workers above the threads setting stopped too
    yield go
    count.ALL_DONE.clear()


def once(error, after):
    """A function that raises `error` the first time and returns `after` later."""
    left = [error]

    def f(*a):
        if left:
            raise left.pop()
        return after
    return f


def test_an_organisation_list_that_does_not_load_fails_the_window_and_the_run_goes_on(run_main, monkeypatch):
    monkeypatch.setattr(count, "label_matches", once(ConnectionError("reset"), True))
    hub = Hub([[item("w1")], [item("w2")]])
    run_main(hub)
    assert [c[:2] for c in hub.completed] == [("w1", "failed"), ("w2", "done")] and "organisation list" in hub.completed[0][2]
    assert hub.closed == "finished"


def test_a_window_whose_new_items_the_hub_refuses_is_failed_not_lost(run_main, monkeypatch):
    monkeypatch.setattr(count, "seed_queue", once(RuntimeError("hub: 500"), None))
    hub = Hub([[item("w1")], [item("w2")]])
    run_main(hub)
    assert [c[:2] for c in hub.completed] == [("w1", "failed"), ("w2", "done")] and "hub: 500" in hub.completed[0][2]


def test_a_hub_that_stops_answering_ends_the_run_as_failed(run_main):
    hub = Hub([[item("w1")], RuntimeError("hub: 502")])
    with pytest.raises(RuntimeError, match="502"):
        run_main(hub)
    assert hub.closed == "failed"


def test_a_pause_at_the_claim_is_not_an_empty_queue(run_main):
    hub = Hub(["paused", [item("w1")]])
    run_main(hub)
    assert [c[:2] for c in hub.completed] == [("w1", "done")] and hub.closed == "finished"
