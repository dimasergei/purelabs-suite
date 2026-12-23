"""Minimal queue/proxy dashboard and start-stop API."""
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from autopilot import engine

app = FastAPI(title="PURE Tiered Link Engine", docs_url=None, redoc_url=None)

PAGE = """<!doctype html><html><head><meta charset=utf-8><title>PURE Link Engine</title>
<style>body{font:16px system-ui;max-width:760px;margin:40px auto;background:#111;color:#eee}
pre{background:#222;padding:20px;white-space:pre-wrap}button{padding:12px;margin:5px}</style></head>
<body><h1>PURE Tiered Link Engine</h1><p>Tier 1 → Tier 2 → Tier 3 queue, verified links and proxy health.</p>
<button onclick=fetch('/api/start',{method:'POST'}).then(load)>Start</button>
<button onclick=fetch('/api/stop',{method:'POST'}).then(load)>Stop</button>
<pre id=s>Loading…</pre><script>async function load(){s.textContent=JSON.stringify(await(await fetch('/api/status')).json(),null,2)}load();setInterval(load,5000)</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
async def home():
    return PAGE


@app.get("/api/status")
async def status():
    return await engine.status()


@app.post("/api/start")
async def start():
    await engine.start()
    return await engine.status()


@app.post("/api/stop")
async def stop():
    await engine.stop()
    return await engine.status()


@app.get("/api/verified")
async def verified():
    await engine.worker().queue.init()
    rows = await engine.worker().queue._rows(
        "SELECT tier,target_url,destination_url,engine_type,posted_at FROM jobs WHERE status='verified_live' ORDER BY posted_at DESC LIMIT 1000"
    )
    return {"count": len(rows), "links": rows}
