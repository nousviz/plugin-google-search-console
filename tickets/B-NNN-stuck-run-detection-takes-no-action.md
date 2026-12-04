# B-NNN — Jobs panel detects stuck runs but never acts; one hung plugin blocks the whole instance's job queue until its full timeout (target: next minor)

> Number deliberately left as B-NNN per the two-phase promotion rule —
> please assign on intake.

**Severity:** Medium-High — correct detection already exists ("Running 1h 31m
— over 3× the recent average"), but nothing is done with it, so a single hung
plugin holds the worker lane for up to `timeout_seconds` (90 minutes for a
backfill job) while every other plugin's runs queue behind it.
**Type:** jobs-worker / run supervision
**Filed by:** google-search-console v0.5.5
**Filed on:** 2026-12-02

## Observed live (2026-12-02, a production instance, core v1.1.0)

Three plugins hung in one day, serially capturing the lane:

1. `sync:google-search-console` — stderr-pipe deadlock (separate ticket,
   B-NNN-jobs-worker-undrained-pipe-deadlock). Held the lane 90 minutes.
2. A second plugin's sync — `SSLSocket.read` with no request timeout, 1h 31m
   against a 7m average. py-spy: blocked in
   `HTTPConnection.getresponse → HTTPResponse._read_status → SSLSocket.read`.
3. A third plugin's sync — same window, same class (stuck 1h 37m against
   a 14m average).

In each case the Jobs panel showed the red Stuck banner with an accurate
diagnosis — and 10+ runs queued behind the corpse. The banner's claim that
"cooperative stop will work" was wrong for all three: a process blocked in a
syscall never reaches `check_cancelled()`.

Note also that `heartbeat_at` freshness is misleading here: the worker's
periodic liveness probe refreshes it for any living process, so a hung run
looks "live". Plugin-reported progress (`job_runs.progress`, merged only by
the plugin's own `heartbeat(progress=...)` calls) is the signal that actually
distinguishes working from hung.

## Expected

A run whose plugin-reported progress hasn't changed for a stall window is
escalated automatically: SIGTERM → grace → SIGKILL, exactly like the
existing timeout branch, with the run finalized as `stalled` (or `timeout`)
and the lane freed. Checkpointed syncs resume safely on their next run, so
force-killing a stalled run loses at most one unit of work.

## Suggested fix

- Track `progress_changed_at` (last time the `progress` JSONB actually
  changed value, not `heartbeat_at`).
- New per-job config `stall_seconds` (manifest-overridable, default e.g.
  10 minutes). When `now - progress_changed_at > stall_seconds`, reuse the
  timeout branch's SIGTERM/SIGKILL escalation and finalization.
- The Stuck banner should say what will happen ("auto-stop in Nm") instead
  of recommending a cooperative stop that cannot work for syscall-blocked
  processes.

## Acceptance criteria

- [ ] A test plugin that sleeps in a blocking syscall is killed within
      `stall_seconds` + grace, its run finalized, and the next queued run
      starts.
- [ ] A slow-but-progressing run (progress JSONB changing) is never killed
      by the stall path.
- [ ] Plugins that never call `heartbeat(progress=...)` keep today's
      behavior (timeout only) rather than being falsely stalled.
