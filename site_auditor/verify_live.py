"""Run a bounded replay repair and two timed HTML checks against the public Pure site."""
import argparse
import asyncio
import fcntl
import time
import shutil
import sqlite3
from pathlib import Path

from . import accelerate, api, render_retry, report, resume, lab, lab_runner
from .extraction import _ROOT


def _html_key(opts):
    with report.database() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM audits WHERE state='Running'").fetchone():
            raise ValueError("Another audit is active. Its checkpoint is unchanged.")
        return db.execute("INSERT INTO audits(url,options,state,checked) VALUES(?,?,'Running',0)",
                          (_ROOT,opts.model_dump_json())).lastrowid


async def _timed(worker, name):
    start = time.monotonic()
    audit = await accelerate.watch(worker)
    elapsed = time.monotonic()-start
    if audit["state"]!="Complete":
        raise ValueError(f"Check audit #{audit['id']} before continuing. State {audit['state']}.")
    rows = report.query("""SELECT count(*) AS total,sum(in_sitemap) AS listed,
              sum(status IS NULL OR status<200 OR status>=400) AS errors,
              sum(CASE WHEN json_valid(quality) THEN coalesce(json_extract(quality,'$.reused_from'),0)>0 END) AS reused
              FROM pages WHERE audit=? AND internal IS NOT NULL""",audit["id"])[0]
    total = audit["sitemap_urls"]
    print(f"{name} #{worker.key} · {elapsed:.1f}s · {rows['total']} checked · "
          f"{rows['listed'] or 0}/{total or 'unknown'} listed · {rows['errors'] or 0} HTTP problems · "
          f"{rows['reused'] or 0} analyses reused",flush=True)
    return {**audit, "listed_checked": rows["listed"] or 0}


async def verify(key):
    audit = api.lookup(key)
    opts = api.Options.model_validate_json(audit["options"])
    if (audit["url"]!=_ROOT or opts.url!=_ROOT or not opts.render_js or not opts.vpn or
            opts.sample_only or audit["state"]!="Complete"):
        raise ValueError("Choose a completed, VPN-confirmed Pure homepage JavaScript audit.")
    counts = render_retry.progress(audit)
    if not counts or counts["retryable"]>50:
        raise ValueError("Review the original rendering coverage in Site Audit first.")
    if counts["retryable"]:
        repair = render_retry.RenderRetry(key,opts)
        repair.fork(audit)
        audit = await _timed(repair,"Replay repair")
        counts = render_retry.progress(audit)
    print(f"JS #{audit['id']} · {counts['measured']} measured · {counts['incomplete']} incomplete · "
          f"{counts['failed']} failed",flush=True)
    if counts["measured"]:
        diagnostic = lab.analyze(audit["id"])
        print(diagnostic["summary"],flush=True)
    for reuse in (False,True):
        options = api.Options(url=_ROOT,max_urls=1500,max_depth=3,vpn=True,incremental=reuse)
        await api.validate_scope(options,True)
        worker = resume.CheckpointCrawler(_html_key(options),options)
        item = await _timed(worker,"Incremental HTML" if reuse else "Full HTML")
        if (not item["sitemap_urls"] or item["listed_checked"] != item["sitemap_urls"]
                or "URL limit reached" in item["message"] or worker.gate.throttled):
            print("Check sitemap coverage and origin backoffs before further work.",flush=True)
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit",type=int)
    parser.add_argument("--history",action="store_true",help="Enable offline evidence history in this workspace.")
    parser.add_argument("--lighthouse",action="store_true",help="Run the installed Lighthouse CLI on the public homepage if present.")
    parser.add_argument("--vpn",required=True,action="store_true",help="Confirm Proton VPN is connected.")
    args = parser.parse_args()
    if not 0 < args.audit < 2**63:
        parser.error("Invalid audit ID.")
    try:
        with (Path(__file__).resolve().parents[1]/"enable_autopilot.command").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
            asyncio.run(verify(args.audit))
            if args.history:
                from seo_engine import source_history
                source_history.configure({"enabled":True})
                source_history.capture()
                print(source_history.snapshot()["summary"],flush=True)
            if args.lighthouse:
                if shutil.which("lighthouse"):
                    asyncio.run(lab_runner.run(_ROOT,vpn=True))
                else:
                    print("Lighthouse is absent. No software installed.",flush=True)
    except BlockingIOError:
        parser.exit(1,"Installer or audit handoff is already running. Left it alone.\n")
    except (ValueError,api.HTTPException,lab_runner.Unavailable) as exc:
        parser.exit(1,str(exc)+"\n")
    except (RuntimeError, OSError, sqlite3.Error, TimeoutError):
        parser.exit(1,"Check the saved runs, local files and installed tools before continuing.\n")
    except KeyboardInterrupt:
        parser.exit(130,"Check saved audits before resuming.\n")


if __name__=="__main__":
    main()
