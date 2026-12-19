"""Monitors assigned to machines, and reports pushed from a leaf to a hub."""

import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from xa import config as config_mod
from xa import hub
from xa.collect import collect
from xa.jobs import run_due_jobs
from xa.model import MonitorReport, Observation, utcnow
from xa.store import Store

CONFIG = """
default_host = "hub"

[host.leaf]
push = ["{python}", "{sink}"]

[monitor.network]
exec = "monitors/network"
interval = "1h"

[monitor.archive]
exec = "monitors/archive"
host = "leaf"
interval = "1h"

[monitor.anywhere]
exec = "monitors/anywhere"
host = []
interval = "1h"

[job.backup]
exec = "jobs/backup"
host = "leaf"
"""


@pytest.fixture
def policy(tmp_path, monkeypatch):
    monkeypatch.setenv("XA_STATE", str(tmp_path / "state"))
    root = tmp_path / "policy"
    (root / "monitors").mkdir(parents=True)
    (root / "jobs").mkdir()
    sink = tmp_path / "sink.py"
    sink.write_text(
        "import sys, pathlib\n"
        f"pathlib.Path({str(tmp_path / 'pushed.json')!r}).write_text(sys.stdin.read())\n"
    )
    (root / "config.toml").write_text(CONFIG.format(python=sys.executable, sink=sink))
    for name in ("network", "archive", "anywhere"):
        script = root / "monitors" / name
        script.write_text(
            "#!/bin/sh\n"
            f"echo '{{\"monitor\": \"{name}\", \"observations\": "
            f"[{{\"key\": \"k\", \"title\": \"{name} says\"}}]}}'\n"
        )
        script.chmod(0o755)
    job = root / "jobs" / "backup"
    job.write_text("#!/bin/sh\necho '{\"ok\": true}'\n")
    job.chmod(0o755)
    return root


def test_host_assignment_and_default(policy):
    cfg = config_mod.load(policy, host="hub")
    assert cfg.monitors["network"].hosts == ("hub",)
    assert cfg.monitors["archive"].hosts == ("leaf",)
    assert cfg.monitors["anywhere"].hosts == ()
    assert cfg.push == []
    assert sorted(n for n in cfg.monitors if cfg.runs_here(n)) == ["anywhere", "network"]

    leaf = config_mod.load(policy, host="leaf")
    assert leaf.push and leaf.pushed() == ["archive"]
    assert sorted(n for n in leaf.monitors if leaf.runs_here(n)) == ["anywhere", "archive"]


def test_xa_host_overrides_the_hostname(policy, monkeypatch):
    monkeypatch.setenv("XA_HOST", "leaf")
    assert config_mod.load(policy).host == "leaf"


def test_each_machine_collects_only_its_own_monitors(policy, tmp_path):
    cfg = config_mod.load(policy, host="hub")
    store = Store(tmp_path / "hub.db")
    snapshot = collect(cfg, store)
    assert sorted(m["name"] for m in snapshot.monitors) == ["anywhere", "network"]

    leaf = config_mod.load(policy, host="leaf")
    snapshot = collect(leaf, Store(tmp_path / "leaf.db"))
    assert sorted(m["name"] for m in snapshot.monitors) == ["anywhere", "archive"]


def test_a_leaf_does_not_show_reports_for_monitors_it_handed_on(policy, tmp_path):
    leaf = config_mod.load(policy, host="leaf")
    store = Store(tmp_path / "leaf.db")
    store.save_report(MonitorReport(monitor="network", collected_at=utcnow()))
    snapshot = collect(leaf, store)
    assert "network" not in {m["name"] for m in snapshot.monitors}


def test_jobs_run_only_on_their_host(policy):
    assert run_due_jobs(config_mod.load(policy, host="hub")) == []
    results = run_due_jobs(config_mod.load(policy, host="leaf"))
    assert [r["name"] for r in results] == ["backup"]


def test_push_then_ingest_merges_the_leaf_into_the_hub(policy, tmp_path):
    leaf = config_mod.load(policy, host="leaf")
    leaf_store = Store(tmp_path / "leaf.db")
    collect(leaf, leaf_store)

    state = hub.push(leaf, leaf_store)
    assert state["ok"] and state["monitors"] == ["archive"]
    body = json.loads((tmp_path / "pushed.json").read_text())
    assert body["host"] == "leaf"
    assert [r["monitor"] for r in body["reports"]] == ["archive"]

    # Nothing new: no second push.
    assert hub.push(leaf, leaf_store) is None

    cfg = config_mod.load(policy, host="hub")
    store = Store(tmp_path / "hub.db")
    assert hub.ingest(cfg, store, body)["stored"] == ["archive"]
    # The same push again, or a late one, changes nothing.
    assert hub.ingest(cfg, store, body)["older"] == ["archive"]

    snapshot = collect(cfg, store)
    names = {m["name"] for m in snapshot.monitors}
    assert names == {"network", "anywhere", "archive"}
    archive = next(m for m in snapshot.monitors if m["name"] == "archive")
    assert archive["hosts"] == ["leaf"]
    assert any(i.monitor == "archive" for i in snapshot.items)


def test_pushed_reports_age_into_unknown(policy, tmp_path):
    cfg = config_mod.load(policy, host="hub")
    store = Store(tmp_path / "hub.db")
    old = utcnow() - timedelta(hours=4)   # TTL is three intervals
    report = MonitorReport(monitor="archive", collected_at=old,
                           observations=[Observation(key="k", title="t", since=old)])
    hub.ingest(cfg, store, {"host": "leaf", "reports": [report.to_json()]})
    items = [i for i in collect(cfg, store).items if i.monitor == "archive"]
    assert items and all(i.severity == "unknown" for i in items)


def test_ingest_rejects_reports_the_sender_does_not_own(policy, tmp_path):
    cfg = config_mod.load(policy, host="hub")
    store = Store(tmp_path / "hub.db")
    reports = [MonitorReport(monitor=m).to_json() for m in ("network", "anywhere", "nope", "archive")]
    result = hub.ingest(cfg, store, {"host": "leaf", "reports": reports})
    assert result["stored"] == ["archive"]
    assert len(result["rejected"]) == 3
    with pytest.raises(ValueError):
        hub.ingest(cfg, store, {"reports": reports})


def test_failed_push_is_recorded_and_retried_later(policy, tmp_path):
    leaf = config_mod.load(policy, host="leaf")
    leaf.push = [sys.executable, "-c", "import sys; sys.exit('hub unreachable')"]
    store = Store(tmp_path / "leaf.db")
    collect(leaf, store)
    state = hub.push(leaf, store)
    assert not state["ok"] and "hub unreachable" in state["error"]
    assert hub.read_push_state()["ok"] is False
    # Within the retry window, nothing is attempted.
    assert hub.push(leaf, store) is None
    later = utcnow() + hub.PUSH_RETRY + timedelta(seconds=1)
    assert hub.push(leaf, store, now=later) is not None
