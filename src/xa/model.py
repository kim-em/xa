"""Core data model.

The central split: a *monitor* emits `Observation`s, which are facts. It never
decides severity, never reads a threshold, never knows about snoozing. The
engine turns observations into `Item`s by applying policy.

Keeping monitors policy-free is what lets thresholds live in config, and what
lets someone else's monitors run unchanged on this engine.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

# `fault`: something is wrong and could in principle be fixed.
# `pending`: nothing is broken; a decision is waiting on the user.
# `backlog`: a standing pile, reported as metrics and a trend, never as a list.
# `status`: useful context about a healthy system; no response is expected.
#
# Only faults contribute to the count and are eligible for push. The count is
# the scarce resource: a badge reading 7 has to mean seven things are wrong.
Kind = Literal["fault", "pending", "backlog", "status"]

# `info`: emitted, but too young to have crossed a threshold. Shown, not counted.
# `warn` / `alert`: crossed `warn_after` / `alert_after`.
# `unknown`: the monitor crashed, or its data aged past its TTL. Never `ok`,
#   because a check that cannot see is not a check that sees nothing wrong.
Severity = Literal["info", "warn", "alert", "unknown"]

SEVERITY_ORDER: dict[Severity, int] = {"info": 0, "unknown": 1, "warn": 2, "alert": 3}

# States an item can be in relative to the user's acknowledgements.
Disposition = Literal["active", "acked", "snoozed", "muted"]


def utcnow() -> datetime:
    """The one place the current time is read.

    During the practice run a wrong assumption about "now" turned a 31-minute-old
    commit into an apparent 4.6-hour stall. Every age in the system is derived
    from a stored absolute timestamp against this function, never from a
    timestamp baked in at collection time.
    """
    return datetime.now(timezone.utc)


def parse_ts(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp, tolerating a trailing Z and None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@dataclass(slots=True)
class Observation:
    """A fact reported by a monitor.

    `key` is stable identity: the same problem recurring gets the same key.
    `state_key` is a digest of *what is currently wrong*. Acknowledgements bind
    to the pair, so "I know, stop telling me" lapses the moment the failure
    changes into a different failure.

    Choosing `state_key` is the subtlest part of writing a monitor. Too
    fine-grained and an acknowledgement never sticks, because something
    incidental churns and every collection looks like a new problem. Too coarse
    and a genuinely new failure is silenced by an old acknowledgement.
    """

    key: str
    title: str
    kind: Kind = "fault"
    state_key: str = ""
    detail: str = ""
    since: datetime | None = None
    url: str | None = None
    # Labeled destinations worth surfacing on the status row. `url` remains
    # the primary destination for compatibility; links cover cases where the
    # user can act in more than one place (for example, inspect work or discuss
    # who should take it).
    links: list[dict[str, str]] = field(default_factory=list)
    # Items sharing a cluster collapse into one row. Without this the count
    # lies: 26 merge conflicts were really about 12 problems, because 15 of
    # them were one 55-day-old cluster of agent-authored PRs.
    cluster: str | None = None
    # Opt-in aggregate identity for a cluster whose members must remain
    # independently addressable. The visible row uses cluster_key and formats
    # cluster_title with the number of unsuppressed members.
    cluster_key: str | None = None
    cluster_title: str | None = None
    cluster_metric: str | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    # Everything an escalated session would otherwise have to re-derive: log
    # excerpts, file lists, diffs. Gathering this is the expensive part, and
    # doing it during collection is what keeps reads instant.
    evidence: dict[str, Any] = field(default_factory=dict)
    actions: list[str] = field(default_factory=list)
    # Direct, non-agent commands that are safe to offer as explicit next
    # steps. This keeps output actionable without pretending every remedy
    # belongs in `xa open`.
    commands: list[dict[str, str]] = field(default_factory=list)
    # Optional human label for surfacing the detail view as a distinct next
    # step. Most observations need only their primary action; monitors opt in
    # when `xa why` exposes choices the summary cannot sensibly contain.
    why_label: str | None = None

    def __post_init__(self) -> None:
        if not self.state_key:
            self.state_key = derive_state_key(self)

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> "Observation":
        kind = raw.get("kind", "fault")
        if kind not in ("fault", "pending", "backlog", "status"):
            raise ValueError(f"unknown kind {kind!r} for observation {raw.get('key')!r}")
        return cls(
            key=str(raw["key"]),
            title=str(raw.get("title", raw["key"])),
            kind=kind,
            state_key=str(raw.get("state_key", "")),
            detail=str(raw.get("detail", "")),
            since=parse_ts(raw.get("since")),
            url=raw.get("url"),
            links=[dict(link) for link in raw.get("links") or []],
            cluster=raw.get("cluster"),
            cluster_key=raw.get("cluster_key"),
            cluster_title=raw.get("cluster_title"),
            cluster_metric=raw.get("cluster_metric"),
            metrics=dict(raw.get("metrics") or {}),
            evidence=dict(raw.get("evidence") or {}),
            actions=list(raw.get("actions") or []),
            commands=[dict(command) for command in raw.get("commands") or []],
            why_label=raw.get("why_label"),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "kind": self.kind,
            "state_key": self.state_key,
            "detail": self.detail,
            "since": self.since.isoformat() if self.since else None,
            "url": self.url,
            "links": self.links,
            "cluster": self.cluster,
            "cluster_key": self.cluster_key,
            "cluster_title": self.cluster_title,
            "cluster_metric": self.cluster_metric,
            "metrics": self.metrics,
            "evidence": self.evidence,
            "actions": self.actions,
            "commands": self.commands,
            "why_label": self.why_label,
        }


def derive_state_key(obs: Observation) -> str:
    """Fallback `state_key` when a monitor does not supply one.

    Deliberately excludes `since`, so a snooze survives the clock ticking and
    only lapses when the substance of the problem changes.
    """
    material = "\x1f".join([obs.key, obs.kind, obs.title, obs.detail])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


@dataclass(slots=True)
class MonitorReport:
    """One monitor's output for one collection run."""

    monitor: str
    ok: bool = True
    collected_at: datetime = field(default_factory=utcnow)
    observations: list[Observation] = field(default_factory=list)
    # Set when the monitor itself failed. A crashed monitor is a bug in our
    # tooling; a broken thing is a bug in the world. Conflating them means
    # tooling bugs get triaged as world problems, or real problems get waved
    # away as flaky checks.
    error: str | None = None

    @classmethod
    def from_json(cls, raw: dict[str, Any], monitor: str | None = None) -> "MonitorReport":
        name = str(raw.get("monitor") or monitor or "")
        if not name:
            raise ValueError("monitor report has no name")
        return cls(
            monitor=name,
            ok=bool(raw.get("ok", True)),
            collected_at=parse_ts(raw.get("collected_at")) or utcnow(),
            observations=[Observation.from_json(o) for o in raw.get("observations") or []],
            error=raw.get("error"),
        )

    @classmethod
    def crashed(cls, monitor: str, error: str) -> "MonitorReport":
        return cls(monitor=monitor, ok=False, error=error)

    def to_json(self) -> dict[str, Any]:
        return {
            "monitor": self.monitor,
            "ok": self.ok,
            "collected_at": self.collected_at.isoformat(),
            "error": self.error,
            "observations": [o.to_json() for o in self.observations],
        }


@dataclass(slots=True, frozen=True)
class StoredPlan:
    """An investigation's output as it was recorded.

    The verdict and the time matter as much as the text: without them a failed
    run is indistinguishable from a finished one, which is how a timeout used
    to retire an item from the rung for good.
    """

    plan: str
    ok: bool
    created_at: datetime
    # Whether an agent wrote this. When it did not, the text is a note this
    # engine wrote in its place ("timed out", "not on PATH"), which is worth
    # showing a person and worth nothing to a session.
    from_agent: bool = True


@dataclass(slots=True, frozen=True)
class WorkSession:
    """One agent session working on one exact item state."""

    uid: str
    state_key: str
    monitor: str
    action: str
    agent: str
    status: str
    marker: str
    session_name: str | None
    started_at: datetime
    updated_at: datetime
    session_backend: str = ""
    session_cwd: str = ""
    session_owner: str = ""

    @property
    def session_registry(self) -> str:
        """The folder the session is filed under, which is not where it runs.

        ai-tmux keys its registry by the folder whose VS Code window reopens the
        tab, so a session working in ~/metacortex from a window open on some
        other repository is addressed by that window's folder. Rows written
        before the two came apart carry only the working directory, which was
        also the key, so falling back to it reads them correctly.
        """
        return self.session_owner or self.session_cwd

    def to_json(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "agent": self.agent,
            "status": self.status,
            "started_at": self.started_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            # Where a durable session can be found again, so a client reading
            # the snapshot can open the worker session without asking xa.
            "session_name": self.session_name,
            "session_folder": self.session_registry or None,
        }


@dataclass(slots=True)
class Item:
    """An observation with policy applied. This is what the user sees."""

    monitor: str
    obs: Observation
    severity: Severity = "info"
    disposition: Disposition = "active"
    # When an ack or snooze lapses. None means it is active.
    suppressed_until: datetime | None = None
    # How many separate observations collapsed into this row.
    cluster_size: int = 1
    # The monitor's current autonomy rung: report | investigate | auto.
    mode: str = "report"
    # Attached by an investigate run, when that rung is switched on.
    plan: str | None = None
    # Whether that run finished cleanly. A timed-out or crashed investigation
    # still has text worth reading, but it is not an answer, and presenting it
    # as one is how a half-finished report gets acted on.
    plan_ok: bool = True
    # Human labels for the action IDs offered by the observation. These are
    # copied from policy into the snapshot so the read path can explain the
    # next step without loading config (and without exposing an internal ID as
    # though it were a status).
    action_labels: dict[str, str] = field(default_factory=dict)
    # A working session for this state, or an unfinished session on this item.
    # Completed work is exact-state only; unfinished work follows the stable
    # item UID so a monitor refresh cannot make a live editor disappear.
    work: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return self.obs.key

    @property
    def uid(self) -> str:
        """Globally unique handle, which is what the CLI and TUI address."""
        return f"{self.monitor}/{self.obs.key}"

    def age(self, now: datetime | None = None) -> float | None:
        """Seconds since the condition began, or None if the monitor said nothing."""
        if self.obs.since is None:
            return None
        return ((now or utcnow()) - self.obs.since).total_seconds()

    @property
    def counts(self) -> bool:
        """Whether this item contributes to the headline number."""
        return (
            self.obs.kind == "fault"
            and self.disposition == "active"
            and self.severity in ("warn", "alert")
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "monitor": self.monitor,
            "severity": self.severity,
            "disposition": self.disposition,
            "suppressed_until": self.suppressed_until.isoformat() if self.suppressed_until else None,
            "cluster_size": self.cluster_size,
            "mode": self.mode,
            "plan": self.plan,
            "plan_ok": self.plan_ok,
            "action_labels": self.action_labels,
            "work": self.work,
            "counts": self.counts,
            **self.obs.to_json(),
        }
