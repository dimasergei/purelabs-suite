# Molecule Dept. Link Engine

Single-purpose, headless Python/FastAPI/SQLite backlink and parasite SEO engine for `https://www.moleculedept.com` and `https://www.moleculedept.com/lab-reports`.

## Runtime and deployment

- Target platform: Ubuntu Linux VPS, not macOS or Apple Silicon.
- Run the headless service with `run_headless.py` under systemd as `purelabs-engine`.
- The dashboard is a minimal FastAPI UI/API for queue counts, verified links, proxy health, and start/stop controls.
- Docker and the systemd unit are provided for deployment. Do not assume a browser, phone, or desktop GUI is available.

## Modules that exist

- `autopilot/`: asynchronous worker, crash recovery, SQLite-backed Tier 1 → Tier 2 → Tier 3 queue.
- `seo_engine/`: proxy rotation, footprint harvesting, posting adapters, catch-all IMAP verification, indexing submission, RUO content generation, and local content planning.
- `antidetect/`: CAPTCHA adapters, image OCR, and small navigation timing helpers.
- `dashboard/`: minimal dashboard and API.

There are no `video_factory`, `mobile_bot`, Instagram, TikTok, macOS menubar, or social/video automation modules in this repository. Do not add dependencies on them.

## Configuration and secrets

- Copy `.env.example` to `.env`; keep `.env` at `chmod 600` and never commit it.
- `.env.example` documents the environment variables used by the engine, including proxy pools, IMAP, CAPTCHA providers, indexing providers, tier limits, worker settings, and dashboard settings.
- `SITE_BASE_URL` defaults to `https://www.moleculedept.com`; brand anchors are `Molecule Dept.` and `moleculedept.com`.
- Proxies are read from `proxies.txt`, with `tier1_isp` and `tier2_dc` pools.

## State and tests

- `autopilot/data/tier_queue.db` and `seo_engine/data/verified_targets.db` contain live state. Copy them before inspection or maintenance; do not modify live databases casually.
- Run the full test suite after every change: `pytest -q`.
- Keep posting, verification, retry, schema, content, and indexing behavior unchanged unless the task explicitly requires a change.
- The service may be stopped or disabled for maintenance; do not restart it unless requested.

## Development rules

- Keep the engine Linux-compatible and headless.
- Use the existing async HTTP, SQLite, Playwright, CAPTCHA, and queue primitives rather than adding a second orchestration system.
- Verify live links before promoting jobs to the next tier.
- Do not commit credentials, `.env`, database files, or generated artifacts.
