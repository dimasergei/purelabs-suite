"""Mac Terminal handoff for a Pure JS crawl without interrupting the graph download.

This process waits for a normal Stop in the existing dashboard, takes an
exclusive claim on that exact saved audit and continues with the new code.
The existing login-service installer can restart after the handoff releases
its lock. Stop the handoff with Ctrl-C in this Terminal.
"""
import argparse
import asyncio
import fcntl
import json
import time
from pathlib import Path
from . import api, render_retry, report, resume
from .extraction import _ROOT


def source(key):
    rows = report.query("SELECT * FROM audits WHERE id=?", key)
    if not rows:
        raise ValueError("No audit with this ID in this checkout.")
    row = rows[0]
    opts = api.Options.model_validate_json(row["options"])
    cfg = json.loads(row["options"])
    if (row["url"] != _ROOT or opts.url != _ROOT or not opts.render_js or not opts.vpn or
            opts.sample_only or {"sitemap_completion_of", "retry_rendering_of"} & cfg.keys()):
        raise ValueError("Expected the original VPN-confirmed Pure homepage JavaScript audit.")
    return row, opts


async def watch(worker):
    started = time.monotonic()
    base = api.lookup(worker.key)["checked"]
    print(f"Fast crawl #{worker.key} · {base} saved pages · Ctrl-C to stop here.", flush=True)
    task = asyncio.create_task(worker.run())
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=15)
            item = api.lookup(worker.key)
            rate = (item["checked"] - base) * 60/max(.001, time.monotonic()-started)
            print(f"#{worker.key} · {item['state']} · {item['checked']} checked · "
                  f"{rate:.1f}/min · {worker.gate.hits} script cache hits", flush=True)
        await task
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        report.query("UPDATE audits SET state='Stopped' WHERE id=? AND state='Running'", worker.key)
    return api.lookup(worker.key)


async def handoff(key, wait_seconds=1800):
    audit, opts = source(key)
    if audit["state"] == "Running":
        print(f"Ready for dashboard stop · audit #{key}. Leave this tab open.", flush=True)
        end = time.monotonic() + wait_seconds
        while audit["state"] == "Running":
            if time.monotonic() >= end:
                raise ValueError("Still active. The original crawl was left running.")
            await asyncio.sleep(1)
            audit, opts = source(key)
    if audit["state"] in ("Stopped", "Interrupted"):
        worker = resume.CheckpointCrawler(key, opts)
        worker.claim(audit)
        audit = await watch(worker)
    if audit["state"] != "Complete":
        raise ValueError("The crawl is not complete. Review its status before resuming.")
    progress = render_retry.progress(audit)
    if progress.get("retryable"):
        second = render_retry.RenderRetry(key, opts)
        second.fork(audit)
        audit = await watch(second)
        progress = render_retry.progress(audit)
    print(f"#{audit['id']} · {audit['state']} · {progress['measured']} measured · "
          f"{progress['incomplete']} incomplete · {progress['failed']} failed.", flush=True)
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", type=int)
    parser.add_argument("--vpn", required=True, action="store_true", help="Confirm Proton VPN is connected.")
    args = parser.parse_args()
    if not 0 < args.key < 2**63:
        parser.error("Invalid audit ID.")
    try:
        # Same file as enable_autopilot.command. Hold across the stop-to-resume
        # gap and the transition between the main pass and a single retry.
        with (Path(__file__).resolve().parents[1] / "enable_autopilot.command").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            asyncio.run(handoff(args.key))
    except BlockingIOError:
        parser.exit(1, "Another installer or handoff owns the service. No work interrupted.\n")
    except ValueError as exc:
        parser.exit(1, str(exc)+"\n")
    except KeyboardInterrupt:
        parser.exit(130, "Handoff cancelled. Check the saved audit before resuming.\n")


if __name__ == "__main__":
    main()
