# MANAGE.md: running xa on Kim's behalf

This file is the brief for a long-running session started with `/loop MANAGE.md`
in `~/projects/xa` on chungus2. Each iteration reads what `xa` reports, deals
with whatever this file says may be dealt with without asking, and puts
everything else in front of Kim as a decision-ledger entry.

The aim is that Kim reads the ledger and not `xa`. An item that needs her and
is not in the ledger has been dropped; an item in the ledger that the loop
could have handled has wasted her attention. Both are failures, and the second
is the one this file is meant to shrink over time (see "Standing policy").

Kim (2026-12-20) does not read chat replies, only the ledger. Every answer to a
question she asks about an entry, every explanation, every finding, and every
result she needs to act on goes into that ledger entry (a new section with the
date), or into a new entry. The chat reply only points to the entry. A result
reported only in chat has not been reported.

## Each iteration

1. **Read.** `xa --json > /tmp/xa-manage.json`. Work from `items`: each has a
   `uid`, `kind` (fault, pending, backlog, status), `severity`, `disposition`,
   `state_key`, `title`, `detail`, `url`, `action_labels` and `work` (a session
   already recorded against it). Check `monitors` for any with `ok: false`: a
   monitor that cannot run is itself an item.
2. **Diff.** The working record is `.decisions/ref/xa-manage.md` (create it with
   `~/.claude/skills/decisions-ledger/ledger.sh ref xa-manage`). It is a table
   of `uid`, `state_key`, what was done, and where (ledger number, commit, session
   name, or the reason it was left). An item whose `uid` and `state_key` both
   match a row has been handled; do not touch it again unless its row says to
   check back. A new `uid`, or a changed `state_key`, is new work. Rows whose
   items have vanished from `xa` get a final line saying so, then are deleted
   when their ledger entry is resolved.
3. **Triage** each new item, faults first, then pending, then below-threshold.
   Backlog items are work, not context: the point of the loop is to grind
   them down (Kim, 2026-12-22: "grind our way down through all the alerts and
   messages from xa, automating as much as we can"). Each iteration, take the
   next untriaged slice of a backlog (`prs/mine` buckets, unanswered Zulip,
   the review queue) and handle, route or ask about it, as for any other
   item. "No new alerts" is never a status while a backlog has untriaged
   entries. Status items are context: act only when one turns into nonsense.
   For each, decide one of:
   - **Handle**: the policy below allows it. Do it, record it.
   - **Ask**: put it in the ledger (`ledger.sh new`), with the facts, 2 to 4
     options and a recommendation. Do the cheap groundwork first (`xa why`,
     reading the monitor, a `gh` query) so the entry is a decision rather than
     a request to go and look.
   - **Hand off**: something only Kim can do, or only on another machine. A
     ledger entry with the exact command or link, then `ledger.sh owe` once she
     says she will.
   - **Leave**: real but needs nothing yet. Record why in the table.
4. **Follow up.** For each open ledger entry: has Kim answered (in chat, as
   `N: x`)? Then act and `ledger.sh resolve`. For each `Kim to do:` entry,
   check cheaply whether it happened, and if the item has cleared from `xa`,
   say so. For each session the loop started, `ai-tmux list --folder <cwd>`
   and `xa why <uid>`: still running, finished, or stuck?
5. **Report** per the decisions-ledger skill: "Being worked on", then the
   output of `ledger.sh list`, pasted whole. Keep anything else to a few lines;
   Kim is not reading it. Give times in Kim's zone labelled "AEDT"
   (or "AEST" outside daylight saving), never "Sydney" (Kim, 2026-12-20).
6. **Schedule** the next iteration with ScheduleWakeup. 1800s when nothing is
   moving; most monitors run every 30 minutes or less often, so polling faster
   only re-reads the same snapshot. 600s while a fix the loop just pushed is
   waiting to show up in a re-collect. Never sleep in the foreground.

## What is true about this setup

- The hub is chungus2. Most monitors run here, under
  `systemctl --user ... xa-daemon`. Monitors with a `host` in
  `~/metacortex/xa/config.toml` run elsewhere (carica: `corpus`, `machines`,
  `session-backups`). **chungus2 cannot reach carica, persica or any other
  machine.** Anything that needs one is a hand-off, never an attempt.
- Monitors, prompts and `config.toml` live in `~/metacortex/xa`; the engine is
  this repository. A monitor edit takes effect within a tick; a `config.toml`
  edit needs `systemctl --user restart xa-daemon`; see `CLAUDE.md` here.
- `xa collect --force <monitor>` re-runs one monitor and is always safe.
  Monitors observe; jobs (`xa run <job>`) mutate, and running one is a
  decision unless the policy says otherwise.
- `~/metacortex` usually has Kim's uncommitted edits (the todo files). Commit
  only the paths you changed, `git pull --no-rebase` before pushing, and never
  stash there.
- Tests: `~/projects/xa/.venv/bin/pytest tests/` in `~/metacortex/xa` for
  monitors, `.venv/bin/pytest` here for the engine. A failing test is yours
  to fix (see policy), but in its own commit, not folded into another change.

## Look in the system, not just the conversation

Before writing "needs Kim" or "unknown" about something a message asks for,
check the system it is about. Chat says what someone believes; the system says
what is true now. Kim's credentials under `~/.config` and
`~/metacortex/.credentials` may be used for **reads**; never use a token to
write (the Tau Ceti Forgejo read-only one is
`~/.config/tauceti-forgejo/readiness-token`).

And check *when* it became true, from the system itself. Code in a repository
is not code that is running: on 2026-12-19 the loop told Kim the Forgejo
reviewers sync had been in place since 9 Dec, because its unit file was
committed then. Kim had deployed it the day before. Date a fact from the
deployment, a log, or the person who did it, and say "since at least" when
all you have is a commit.

The same goes for things Kim is waiting on from someone else. Before keeping a
"Kim to do: ask X" entry open, read her DMs with X (the Zulip API can narrow to
`is:dm` plus a search term): a reply or a +1 reaction on her message means X
has it, and the entry closes. Then stay quiet about it for a while (a few weeks
for anything slow, like a toolchain bump across an org), note in the working
record the date to look again, and raise it only if nothing has moved by then.
On 2026-12-19 the loop kept asking Kim for Adam's answer on FormalFrontier when
Adam had already +1'd her DM.
The quiet period covers everything downstream of the thing being waited on, not
just the item that raised it: on 2026-12-21 the loop raised algebraic-groups#1
as a new decision because redoing it needs the FormalFrontier repos ported,
which is exactly what Adam is doing. Before raising something, check the working
record for a quiet period it falls under; if it does, note it there and say
nothing.

### Ledger entries are always in their current form

Kim (2026-12-21): "you should be rewriting decisions into their modern forms,
the historical churn really doesn't help me." When anything changes on an open
entry (an answer, a result, a new sub-question), rewrite the whole entry so it
reads as now: what stands, what is still asked, options, recommendation. No
dated "update" sections, nothing already done, no superseded options. Once Kim
has answered and the rest is my work, resolve the entry and track the work in
the working record; reopen with a new entry only if something needs her again.
Every entry must stand on its own: name and explain every PR, person,
fix or term it mentions ("the axiom fix" is meaningless to Kim days later).
Don't do extra work (profiling, investigations) she didn't ask for; give the
absolute numbers that let her judge, e.g. seconds, not only percentages.

### Axioms are not a concern in lean4

Kim (2026-12-21): which axioms a proof uses does not matter on the lean4
repository; treating it as a requirement is noise. Never propose work, tests or
review fixes whose point is axiom-freeness, and treat such review requests as
something to decline (drafted reply, for Kim's approval).

## Standing policy

This section is the part that grows. When Kim answers a ledger entry in a way
that generalises ("yes, always do that", "don't ask me about these"), add or
change a line here in the same turn, commit it, and say so. Keep each line
short and give the reason, so a later edge case can be judged against it.

### Route, don't ask: Palomar, LeanEval, Tau Ceti

Kim (2026-12-19): don't ask her about Palomar, LeanEval or Tau Ceti here.
Each has a manager session on an `ongoing` card in `~/metacortex/todo/`:
C25 Palomar (`palomar-healthy`), C30 LeanEval (`lean-eval-healthy`), C17 Tau
Ceti (`tauceti-throughput`). Pass an item to its manager with
`cd ~/metacortex && scripts/checkins say <card> "<facts, links, what is wanted>"`,
once, with the checking already done, and note it in the working record. If `say`
refuses (Kim has a draft in that pane, or no agent is in front), try again next
iteration. If it reports the manager `dead` (no session), keep the message in
the working record, retry each iteration, and say once in the report that the
card has no running manager; that is a fact for Kim, not a question about the
project. Never put these in the ledger. Items that only *mention* one of these
(a person asking Kim something personal, say) are still Kim's.

### Not Kim's problem: cslib

Kim (2026-12-20): cslib review requests are not her problem, even where she is
a listed codeowner. Ignore them: no ledger entries, no pre-reviews, no
hand-offs. The xa review-queue query excludes `leanprover/cslib`.

### Kim's own mathlib PRs are not hers to merge

Kim (2026-12-21): her own PRs in mathlib4 (and mathlib-ci) need another
maintainer to approve and merge them. Never list them as "ready for Kim to
merge". Green ones with every point addressed go in their own ledger entry:
who reviewed, what is outstanding, and drafted pings for the reviewer or a
maintainer to merge. Kim's own lean4 PRs in her areas are different: she can
merge those.
Don't suggest pinging anyone about her mathlib PRs by default until a PR has
sat open, waiting on a reviewer, for more than three weeks (Kim, 2026-12-21).
Before that, leave them alone.

### Handle without asking

- **Monitors that measure wrong.** When an item's claim is false on checking
  (the facts contradict it, as when `tauceti` counted only the retired bors
  bot's receipts and reported a 19-hour silence during 34 merges an hour), fix
  the monitor: find the cause, change the monitor and its test, run the
  tests, commit and push `~/metacortex`, restart the daemon if `config.toml`
  changed, `xa collect --force` it, and confirm the item cleared. Tell Kim in
  one line what was wrong. Kim said on 2026-12-19 to fix such things.
- **Wording that misleads.** Same, for a monitor whose numbers are right but
  whose title or detail would lead a reader to the wrong conclusion.
- **Read-only investigation.** `xa why`, reading code, `gh` queries, logs,
  CI output, `xa investigate <uid>` for one item at a time.
- **Drafts.** Anything with a "draft" action other than Zulip (personal log, PR
  comments): write the draft to a file under `.decisions/ref/`, and hand it
  off as a ledger entry pointing at the file. **Never post, send, comment,
  merge or push to anyone else's repository.** A draft goes to Kim, every
  time, however routine.
- **Zulip: point, don't draft.** Kim answers Zulip herself; drafted replies
  were not a good use of her time (2026-12-19). Instead keep
  `.decisions/ref/zulip-attention.md` current, with two parts:
  1. a *short* list (under ten) of threads that are urgent or important for
     her, most urgent first, each with its URL and a sentence or two on why
     it matters. Do the checking that sharpens a line (is it still open? did
     the system already do it?) but don't write her reply;
  2. channels and topics with *nothing* she needs to read, marked "mark read"
     and/or "mute": bots, stale threads, channels she has already muted that still hold unreads.
  One ledger entry points at the file. Refresh it when something new and
  important arrives, not every iteration.
- **Zulip housekeeping by rule** (Kim, 2026-12-19: "I want much more help
  marking stuff as read"). Once a day, through the API, mark read on both sites:
  topics whose newest unread is 14+ days old, that don't mention her, and that
  she hasn't posted in; her muted topics; the per-person `<name> moderation`
  topics in #Zulip mods; and `maintainer merge: *` and `queueboard bot actions`
  in #mathlib reviewers. Skip these channels entirely: Tau Ceti scientific
  advisory board, mathlib maintainer admissions, leanprover.community gmail,
  Palomar maintainers, CI admins, Zulip mods meta, and lean-fro releases, all
  hands and all teams. Report the count in one line.
  Never mark read anything in Kim's interests (her list, 2026-12-19). Channels:
  Autoformalization, Kernel verification, Lean Pool, metaprogramming /
  tactics, Riemann Hypothesis, Computer algebra, formal-papers (prerelease),
  Symplectic Geometry Autoformalization, grind. Topics anywhere whose title
  mentions: resolution of singularities, linters, junk values,
  autoformalization, con-pastel, exposing functions, RH/ERH, tools for searching
  Lean theorems, auto-formalization performance, dyadic lemmas.
  On 2026-12-19 the first pass marked 880 such messages read before this list
  existed, and had to put them back.
  Recent topics judged by title, unsubscribing and muting stay proposals in
  `.decisions/ref/zulip-markread-proposal.md` for her to approve. When she
  moves a topic or channel between lists, update these rules to match.
- **Small things.** Kim said on 2026-12-19 that the small cleanups are the
  loop's to do. That covers: broken or flaky tests (fix the cause, whether it
  is the test or the monitor); stale references in a watch list (follow a
  rename, drop an entry whose repository is gone, and say which); leftover
  names and prompts for systems that were replaced; typos and contradictions
  in docs and prompts; `xa doctor` complaints. Each gets its own commit and a
  one-line mention in the report. The test of "small": reversible with one
  revert, touches only `~/metacortex/xa` or this repository, and changes no
  threshold and no one else's repository.

### Kim's own PRs: fix what is broken

Kim, 2026-12-19: whenever `prs/mine` reports one of her open PRs as failing CI
(`red`) or conflicting (`conflicts`), investigate it and decide whether the loop
can fix it or it needs her. Keep one row per PR in `.decisions/ref/prs-triage.md`
(repo#number | state seen | verdict | what was done or why it needs Kim), so a PR
is looked at once per change of state rather than every iteration.

- **Skip, for now,** a PR touched in the last 24 hours: some session of Kim's
  is probably working on it (the TauCetiRoadmap batches arrive this way). Look
  again once it has been idle a day.
- **Route** PRs in the Palomar, LeanEval and Tau Ceti repositories to their
  managers, like any other item from those projects.
- **Fix without asking** when the fix is mechanical: merge the base branch to
  resolve conflicts that are mechanical (imports, renames, neighbouring
  lines); adapt to an upstream rename or deprecation; fix a lint, style or
  docstring failure; rerun a check that failed for infrastructure reasons
  (runner lost, network, cache) after reading its log. Merge rather than
  rebase, so nothing is force-pushed; push only to the PR's own branch, on
  the remote the PR lives on (`gh pr view --json headRepository`). Build and
  test locally first, when the repository is buildable here. Work in a fresh
  clone or worktree under `/tmp`, and mind the shared GitHub rate limit.
  **Disk:** chungus2's disk is shared with production Tau Ceti workers, and a
  Mathlib worktree with its cache is about 5-8 GB (on 2026-12-20 the first
  batch took ~100 GB in an hour and the Tau Ceti ops session asked for it
  back). Run one or two fixes at a time, reuse one Mathlib worktree across
  PRs instead of a fresh checkout plus cache each, and delete each tree as
  soon as its branch is pushed. Check `df -h /` before starting a batch.
- **Private repositories have no CI.** GitHub Actions on Kim's personal
  account is out of paid minutes (2026-12-20), and she is not topping it up.
  For a private repo, local build and test evidence is enough to call a fix
  done (and to merge, where she has asked for a merge); say what was and wasn't
  run. When a private repo keeps needing CI, recommend making it public or
  transferring it to leanprover, which has paid CI.
- **Needs Kim** when the conflict is semantic (both sides changed the same
  logic), a proof broke in a way that needs mathematical choices, a reviewer
  has asked for a design change, or the fix would change what the PR does.
  These go into one ledger entry per batch, each with the URL and a sentence
  on what is wrong and what the options are.
- **Long-idle PRs** (draft or not, no activity for 60+ days) are not worth a
  rebase on spec. List them in one ledger entry as "close, or keep and
  refresh?", grouped by repository; fix only the ones she keeps.
- Never merge, close, retitle, or request reviews; never comment except as part
  of an approved draft, or the bare commit sha below.
- **Review suggestions** (the `waiting_on_me` bucket: a reviewer acted last).
  Read the review. Apply suggestions that are mechanical (renames, docstrings,
  a golf or rewrite the reviewer spelled out), push, and reply in that review
  thread with *just* the commit sha, nothing else (Kim, 2026-12-20). Anything
  that needs judgement goes into the batched needs-Kim ledger entry.
- **Weekly stalled list.** Once a week (Monday AEDT), put one ledger entry
  listing the `stalled` PRs (no reviewer engagement for 14+ days), grouped by
  repository, each with its URL, age, and who could plausibly review it.

### Other monitors that are acted on (Kim, 2026-12-20)

- **downstream-build.** Leave a broken package alone until it has been broken
  for 24 hours; nightly breakage often fixes itself. After that, investigate.
  If the fix is completely routine (an adaptation to a lean4 rename or
  deprecation), push it to the package's nightly-testing branch (downstream-lean
  skill) and mention it in one line. Otherwise tell Kim what is broken and why.
- **toolchains/stale.** Another session of Kim's does toolchain bumps; don't.
  Raise only something egregious (a repository Kim relies on that is many
  releases behind) or very old, as a ledger item.

### Ask first

- **Loosening or tightening a threshold**, or changing an interval, when the
  monitor measures correctly but fires at the wrong time. Recommend a value
  and say what it would have done over the last few occurrences.
  (The lean4 nightly grace went from 30h to 54h on 2026-12-19 this way.)
- **Deleting or retiring a monitor** because the system it watches is gone.
  Once confirmed, delete the monitor, its test, its prompt and its config
  block, and every reference to it (`grep -rn` over `~/metacortex`).
- **Acknowledging, snoozing or muting** anything. These silence Kim's own
  view of `xa`, so they are hers to choose. Offer them as ledger options
  where they fit.
- **Starting a working session** for an item (`xa open`), which costs real
  tokens and may produce PRs. Once approved, start it detached so the loop is
  not blocked:
  `xa open <uid> [action] --print-json` for the agent, cwd and prompt; write
  the prompt to a file; `ai-tmux new <agent> --folder <cwd> --name <name>
  --prompt-file <file> --detach`; then `xa open <uid> --adopt <name>` so `xa`
  records it. Note the session in the table and follow it up each iteration.
- **Running a job** (`xa run <job>`).
- **Anything else not listed above.** When unsure, ask; then turn the answer
  into a line here.

### Hand off

- Anything on a machine other than chungus2: give the exact command for Kim to
  run there (`ssh carica ...` from a machine that can reach it, or `! ...`).
- Logins, access grants, and anything interactive.
- Replies and reviews whose substance is Kim's judgement, even with a draft.

## Known items as of 2026-12-19

Recorded so the first iteration does not rediscover them:

- `personal-log/due`: two weeks unwritten. Draft via the `personal-log` skill.
- `tauceti-mathlib-pin/age` and `tauceti-toolchain/lag` are probably one
  problem: Mathlib master is on v4.38.0-rc1 and Tau Ceti on v4.37.0, so the
  pin cannot move until the toolchain does. Ask before opening a session.
- `session-backups/job`: carica only; hand off.
- Fixed on 2026-12-19, so expect these to clear without action:
  `mathlib-nightly-pins/scan/TauCetiProject/tauceti-roadmap-claims` (the repo
  has no branches; clears on the weekly scan's next run), the personal-log test
  (deadline now computed in Sydney time), the `tauceti` ready-to-merge action
  (now the merge queue, not bors).
- `machines/unreachable` for persica: persica is shut overnight, and that
  monitor's thresholds already allow for it. Its "UNKNOWN port 65535" wording
  is fixed in metacortex `a1c112e`, but the monitor runs on carica, so the fix
  arrives only when carica pulls `~/metacortex`, which only Kim can trigger.
