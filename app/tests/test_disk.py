"""The storage figures describe the disk the database is on (DB_DISK_PATH), which need not be the system disk."""
import os
from types import SimpleNamespace

import pytest

from gepnic_app import config, db, scrapes, storage

GB = 10 ** 9
DISKS = {"/": (150 * GB, 90 * GB), "/dbdisk": (5000 * GB, 4000 * GB)}       # path: (total, free)


@pytest.fixture
def disks(monkeypatch):
    def statvfs(path):
        if path not in DISKS:
            raise FileNotFoundError(path)
        total, free = DISKS[path]
        return SimpleNamespace(f_frsize=1000, f_blocks=total // 1000, f_bavail=free // 1000)
    monkeypatch.setattr(os, "statvfs", statvfs)


@pytest.mark.parametrize("path, shown", [("/dbdisk", "/dbdisk"), ("/", "/"), ("/not-mounted", "/")])
def test_overview_and_storage_show_the_database_disk(clean, disks, monkeypatch, path, shown):
    monkeypatch.setattr(config, "DB_DISK_PATH", path)
    total, free = DISKS[shown]
    h = scrapes.host()
    assert (h["disk_total"], h["disk_free"], h["root_free"]) == (total, free, DISKS["/"][1])
    with db.conn() as c:
        d = storage.report(c)["database"]
    assert (d["disk_total"], d["disk_free"]) == (total, free)
