"""
src/sync.py — compatibility launcher. Not the real sync script.

The real sync is `google_search_console_sync.py` next to this file. This exists
only so NousViz core's own "Run sync" endpoint can find something to execute.

WHY THIS FILE EXISTS
--------------------
Core's `POST /api/plugins/{plugin_id}/sync` hardcodes the path it looks for:

    # apps/api/src/routes/plugins.py
    sync_script = plugin_dir / "src" / "sync.py"
    if not sync_script.exists():
        raise HTTPException(404, f"Plugin '{plugin_id}' has no sync script")

On cores before v0.9.5.8 (B201) that path is not manifest-driven, so a
slug-prefixed script — which appendix-gotchas.md G-1 *requires* — makes the
button 404. That endpoint is declared statically in core's own router, which
means it is present in every gunicorn worker, unlike plugin-shipped routes that
are registered dynamically into whichever worker happened to serve the install.
For an operator with no shell access on the host, this file is the difference
between being able to trigger a sync and not.

The scheduler and jobs-worker never use this file. They read `sync.script:`
from the manifest (`apps/worker/src/run_jobs.py`: `sync_script = plugin_dir /
cfg["script"]`) and run the slug-prefixed module directly.

WHY IT'S SAFE DESPITE G-1
-------------------------
G-1 forbids bare module names under `src/` because sibling plugins share
`sys.path` and Python caches modules by bare name, so another plugin's
`import sync` could resolve to this one. That risk is real, so this module
defines **nothing** at import time — no functions, no classes, no side effects.
Anything that imports it gets an empty module. All behaviour lives under the
`__main__` guard, which only runs when the file is executed as a script.

REMOVE THIS FILE once the host runs core v0.9.5.8+ and plugin route
registration is confirmed working. Tracked in PLAN.md under v0.2.1.
"""

if __name__ == "__main__":
    import sys
    from pathlib import Path

    # Executed as a script, so sys.path[0] is already this directory — but be
    # explicit rather than relying on it, since the caller controls invocation.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

    from google_search_console_sync import GoogleSearchConsoleSync

    # main() parses --days / --full / --source and handles the job_runs
    # lifecycle. Identical to running the slug-prefixed module directly.
    GoogleSearchConsoleSync().main()
