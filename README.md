# PURE tiered link engine

Single-purpose, headless Python backlink and parasite SEO engine for `https://www.moleculedept.com` and `https://www.moleculedept.com/lab-reports`.

## Pipeline

- **Tier 1:** Telegraph, public GitHub Gists, Playwright Web 2.0 and WordPress placements. Brand/partial/exact anchors follow the 70/20/10 split and the Tier-1 daily cap.
- **Tier 2:** MediaWiki, WordPress, Telegraph and Gists link only to verified Tier-1 URLs.
- **Tier 3:** WordPress comments and generic forms link only to verified Tier-2 URLs.
- Posted pages are re-fetched for HTTP 200 and a matching live `<a href>` before promotion. Verified Tier-1 URLs are sent to configured indexing providers.
- Proxy pools quarantine failed proxies for ten minutes. Catch-all IMAP aliases support verification-email extraction.

## Run locally

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/python run_headless.py
```

Open `http://127.0.0.1:8000` for queue counts, verified links, proxy health and start/stop controls. Set `AUTOSTART=true` to start the worker on boot. Set `ENABLE_FOOTPRINT_HARVEST=true` to enable search-footprint discovery.

## Docker

```bash
docker build -t purelabs-engine .
docker run --env-file .env -p 8000:8000 purelabs-engine
```

## Ubuntu systemd

Copy the repository to `/opt/purelabs-suite`, create `/opt/purelabs-suite/.env` and a virtual environment, then install `systemd/purelabs-engine.service`. The service restarts automatically after crashes.

## Configuration

See `.env.example`. `GITHUB_TOKEN` is needed for public Gists. Proxies use one `tier1_isp` or `tier2_dc` label followed by a URL per line in `proxies.txt`; unlabelled lines default to `tier2_dc`. No proxies or credentials are required for local dry-run tests.

## Tests

```bash
pytest -q
```

## sitehub

Standalone per-site records, reporting and a read-only health page for posts on blogs the site owner controls. It does not publish anything and shares no database or code with the link engine.

```
.venv/bin/python -m sitehub --help
SITEHUB_TOKEN=... .venv/bin/uvicorn sitehub.health:app --host 127.0.0.1 --port 8090
```

The database is `sitehub/data/sitehub.db`; override it with `SITEHUB_DB_PATH`. The page returns 503 until `SITEHUB_TOKEN` is set.
