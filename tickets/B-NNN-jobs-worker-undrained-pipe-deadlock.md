# B-NNN — jobs-worker async subprocesses deadlock when their stdout/stderr pipe fills (~64KB); run freezes uncancellably and holds the worker lane (target: next patch)

> Number deliberately left as B-NNN per the two-phase promotion rule —
> please assign on intake.

**Severity:** High — any plugin whose sync writes ~64KB to stdout/stderr mid-run freezes permanently, is immune to cooperative cancel, and blocks every other plugin's queued runs until `timeout_seconds` SIGKILLs it. With httpx's default INFO logging (one line per request through the SDK's `basicConfig` handler), that is ~350 HTTP requests — any serious backfill.
**Type:** jobs-worker / subprocess management
**Filed by:** google-search-console v0.5.5
**Filed on:** 2026-12-02

## Mechanism

`apps/worker/src/run_jobs.py` (async path, ~line 719) spawns the sync
subprocess with `stdout=subprocess.PIPE, stderr=subprocess.PIPE`, then waits
in a `proc.poll()` loop and only calls `proc.communicate()` **after** the
child exits. Nothing drains the pipes while the child runs. Once the child
has written one OS pipe buffer (~64KB on Linux), its next write blocks
forever. This is the Popen+PIPE+wait deadlock the stdlib documents:
https://docs.python.org/3/library/subprocess.html#subprocess.Popen.wait

The code is unchanged since the v1.0.0 initial public commit — not a
regression; a day-one landmine that needs a heavy producer to trip it.

## Observed live (2026-12-02, a production instance, core v1.1.0)

A google-search-console backfill run wrote 50 days of data in 4
minutes, then made zero DB writes for 60+ minutes while `job_runs.status`
stayed `running` and `heartbeat_at` stayed fresh (the worker's own liveness
probe — not plugin progress). py-spy dump of the subprocess:

```
Thread 410668 (idle): "MainThread"
    StreamHandler.emit (logging/__init__.py:1163)
    ...
    Logger.info (logging/__init__.py:1539)
    Client._send_single_request (httpx/_client.py:1025)
    ...
    GscClient._request (google_search_console_client.py:362)
    GoogleSearchConsoleSync._sync_day (google_search_console_sync.py:410)
```

Blocked in `StreamHandler.emit` → stderr pipe full. `ss` showed the Google
socket in CLOSE-WAIT (remote hung up while we were blocked). Every earlier
"Sync timed out" / "Worker died mid-run" on long GSC backfills matches the
same signature: freeze after a cumulative ~64KB of subprocess logging, the
position in the backfill varying with per-property day counts.

## Expected

A subprocess may write any amount to stdout/stderr without affecting its
execution. Cancel reaches it. Other plugins' runs are unaffected.

## Suggested fix

Any of these removes the deadlock; (1) preserves today's behavior exactly:

1. Redirect child stdout/stderr to temp files; read the tails in
   `_finalize_run`. The worker only ever uses `stdout_tail` / `stderr_tail`
   (last 500–1000 chars), so bounded files lose nothing.
2. Drain the pipes with two reader threads keeping bounded deques.
3. `stderr=subprocess.DEVNULL` and rely on `log_event` → app_logs
   (simplest; loses crash tracebacks — not recommended).

## Plugin-side workaround shipped

google-search-console v0.5.5 silences the `httpx`/`httpcore` loggers in its
sync subprocess and is no longer exposed. Every other plugin that logs
per-request (or just verbosely) remains exposed until core drains or
redirects the pipes.

## Acceptance criteria

- [ ] A test plugin whose sync writes >1MB to stderr completes successfully
      under the async worker path.
- [ ] Cooperative cancel reaches such a plugin mid-run.
- [ ] `stderr_tail` / `stdout_tail` still populated in `job_runs.details`
      on error exits.
