"""Minimal queue/proxy dashboard and start-stop API."""
import os
import secrets
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse

from autopilot import engine


def require_dashboard_token(authorization: Optional[str] = Header(default=None)):
    token = os.getenv("DASHBOARD_TOKEN")
    if not token:
        return
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(supplied.strip(), token):
        raise HTTPException(status_code=401, detail="Unauthorized")

app = FastAPI(title="PURE Tiered Link Engine", docs_url=None, redoc_url=None)

PAGE = """<!doctype html><html><head><meta charset=utf-8><title>PURE Link Engine</title>
<style>body{font:16px system-ui;max-width:760px;margin:40px auto;background:#111;color:#eee}
pre{background:#222;padding:20px;white-space:pre-wrap}button{padding:12px;margin:5px}</style></head>
<body><h1>PURE Tiered Link Engine</h1><p>Tier 1 → Tier 2 → Tier 3 queue, verified links and proxy health.</p>
<button onclick="act('/api/start')">Start</button>
<button onclick="act('/api/stop')">Stop</button>
<pre id=s>Loading…</pre><script>
const qs=new URLSearchParams(location.search).get('token');
if(qs)localStorage.setItem('token',qs);
const token=localStorage.getItem('token');
const headers=token?{Authorization:'Bearer '+token}:{};
async function load(){s.textContent=JSON.stringify(await(await fetch('/api/status',{headers})).json(),null,2)}
async function act(p){await fetch(p,{method:'POST',headers});load()}
load();setInterval(load,5000)
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
async def home():
    return PAGE


@app.get("/api/status", dependencies=[Depends(require_dashboard_token)])
async def status():
    return await engine.status()


@app.post("/api/start", dependencies=[Depends(require_dashboard_token)])
async def start():
    await engine.start()
    return await engine.status()


@app.post("/api/stop", dependencies=[Depends(require_dashboard_token)])
async def stop():
    await engine.stop()
    return await engine.status()


@app.get("/api/verified", dependencies=[Depends(require_dashboard_token)])
async def verified():
    await engine.worker().queue.init()
    rows = await engine.worker().queue._rows(
        "SELECT tier,target_url,destination_url,engine_type,posted_at FROM jobs WHERE status='verified_live' ORDER BY posted_at DESC LIMIT 1000"
    )
    return {"count": len(rows), "links": rows}
