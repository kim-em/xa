"""Moving reports between machines: a leaf pushes, the hub ingests.

Some monitors need something only one machine has. That machine runs them and
pushes its reports, as JSON on the stdin of a configured command (usually
`ssh hub xa ingest`), to the machine you read on. Nothing on the hub reaches
out to a leaf, so a leaf behind a firewall or asleep costs nothing but
staleness, and staleness is already visible: a pushed report ages against its
monitor's TTL exactly as a local one does, from when it was collected rather
than when it arrived.

Reports are facts, so this is all that moves. Acknowledgements, snoozes, modes
and thresholds live on the hub, where you read and respond.
"""

from __future__ import annotations

import json
import logging
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import config as config_mod
from .config import Config
from .model import MonitorReport, parse_ts, utcnow
from .store import Store

log = logging.getLogger("xa.hub")

PUSH_TIMEOUT = timedelta(minutes=2)
# After a failed push, how long to wait before trying again. The hub being
# unreachable is the usual cause, and a tick-rate retry would only fill the log.
PUSH_RETRY = timedelta(minutes=5)


def push_state_path() -> Path:
    return config_mod.state_dir() / "push.json"


def read_push_state() -> dict[str, Any]:
    try:
        return json.loads(push_state_path().read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def _write_push_state(state: dict[str, Any]) -> None:
    path = push_state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp")
    tmp.write_text(json.dumps(state, indent=1))
    tmp.replace(path)


def payload(cfg: Config, store: Store) -> dict[str, Any]:
    """This machine's latest report for every monitor it pushes."""
    names = set(cfg.pushed())
    return {
        "version": 1,
        "host": cfg.host,
        "sent_at": utcnow().isoformat(),
        "reports": store.latest_reports(known=names),
    }


def _newest(reports: list[dict[str, Any]]) -> datetime | None:
    stamps = [parse_ts(r.get("collected_at")) for r in reports]
    stamps = [s for s in stamps if s is not None]
    return max(stamps) if stamps else None


def push(cfg: Config, store: Store, force: bool = False,
         now: datetime | None = None) -> dict[str, Any] | None:
    """Send this machine's reports to the hub if anything is new.

    Returns the recorded push state, or None when there was nothing to do.
    The whole set goes every time: it is small, and the hub keeps only what is
    newer than what it has, so a push that repeats or arrives late is harmless.
    """
    if not cfg.push:
        return None
    now = now or utcnow()
    body = payload(cfg, store)
    newest = _newest(body["reports"])
    state = read_push_state()
    if not force:
        if newest is None:
            return None
        through = parse_ts(state.get("pushed_through"))
        if state.get("ok", True) and through is not None and newest <= through:
            return None
        attempted = parse_ts(state.get("last_attempt"))
        if not state.get("ok", True) and attempted is not None and now - attempted < PUSH_RETRY:
            return None

    error = None
    try:
        proc = subprocess.run(
            cfg.push, input=json.dumps(body), capture_output=True, text=True,
            timeout=PUSH_TIMEOUT.total_seconds(),
        )
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
            error = f"exit {proc.returncode}: {' / '.join(tail)}"[:500]
    except subprocess.TimeoutExpired:
        error = f"timed out after {PUSH_TIMEOUT}"
    except OSError as exc:
        error = f"{type(exc).__name__}: {exc}"

    state = {
        **state,
        "ok": error is None,
        "last_attempt": now.isoformat(),
        "error": error,
        "command": cfg.push,
        "monitors": sorted(r["monitor"] for r in body["reports"]),
    }
    if error is None:
        state["last_success"] = now.isoformat()
        state["pushed_through"] = newest.isoformat() if newest else state.get("pushed_through")
    _write_push_state(state)
    return state


def ingest(cfg: Config, store: Store, body: dict[str, Any]) -> dict[str, list[str]]:
    """Store pushed reports that are newer than what the hub already has.

    A report is accepted only for a monitor this config assigns to the sending
    host and not to this one. Anything else is a misconfiguration somewhere,
    and quietly letting two machines overwrite each other's view of the same
    monitor is how the picture stops being trustworthy.
    """
    sender = str(body.get("host") or "")
    out: dict[str, list[str]] = {"stored": [], "older": [], "rejected": []}
    if not sender:
        raise ValueError("payload names no sending host")
    for raw in body.get("reports") or []:
        name = str(raw.get("monitor") or "")
        spec = cfg.monitors.get(name)
        if spec is None:
            out["rejected"].append(f"{name or '?'}: not a configured monitor")
            continue
        if sender not in spec.hosts:
            out["rejected"].append(f"{name}: not assigned to {sender}")
            continue
        if spec.runs_on(cfg.host):
            out["rejected"].append(f"{name}: runs here on {cfg.host}")
            continue
        report = MonitorReport.from_json(raw)
        have = store.report_collected_at(name)
        if have is not None and report.collected_at <= have:
            out["older"].append(name)
            continue
        # The report is one row written by one statement, so a reader sees
        # the old report or the new one and never a mixture.
        store.save_report(report)
        store.record_run(name, report.collected_at, report.ok, report.error, 0)
        out["stored"].append(name)
    return out
