# Performance lab

Open [Performance lab](http://localhost:8000/intelligence#lab) in **SEO Intelligence → Technical SEO**.

## Compare Lighthouse results

1. Choose **Import a Lighthouse report** and select a JSON report for a public HTTPS page on `getpurelabs.com`. Both a Lighthouse export and an export containing `lighthouseResult` are supported. The upload limit is 16 MiB. Screenshots, snippets, selectors and arbitrary report descriptions are discarded.
2. Select a page, test profile and metric. The chart shows up to 24 runs in date order, with the newest measured value on the right. History includes the latest 500 imported reports. Blank values indicate missing evidence.
3. Review **Regressions** and repeat any affected test under similar conditions. Comparisons use the two latest runs with matching URLs, device classes, throttling methods and Lighthouse major versions. Machine load, browser versions and connection quality may vary.
4. Use **Accessibility** to find failed check IDs and item counts. Open the original report for specific elements. Check keyboard interaction and assistive technology separately.

| Review signal | Trigger |
| --- | --- |
| Performance or accessibility | Score falls by at least 5 points out of 100 |
| Largest contentful paint | Increase of at least 20% and 200 ms |
| Total blocking time | Increase of at least 100 ms |
| Cumulative layout shift | Increase of at least 0.05 |

These are local review thresholds. A lab result cannot establish visitor experience, search placement or accessibility compliance. Imported measurements are supplied by the operator. Matching reimports leave the existing observation intact. A conflict for the same timestamp, URL and profile is rejected.

## Optional live measurements from Terminal

The runner uses an existing `lighthouse` executable on the Mac's PATH and an installed Chrome browser. It never installs software. No live run starts from opening the dashboard or importing a file. After verifying Proton VPN is active, run one of the following from the suite folder.

```bash
./venv/bin/python -m site_auditor.lab_runner --vpn
./venv/bin/python -m site_auditor.lab_runner --vpn --device desktop --url https://getpurelabs.com/research-documentation --days 7
```

- The default is one mobile homepage check. The URL option accepts the same public Pure research paths as Google inspection imports. The runner checks public DNS, robots rules and a direct public HTML response before launching Lighthouse. It rejects redirects and private or noindex responses. The browser may load third-party resources referenced by the page.
- `--days` accepts 1–30. The first run starts immediately. The next starts 24 hours after the previous run completes. Keep Terminal open, the Mac awake and Proton VPN active throughout. A failed check stops the schedule. Closing the process ends future runs. No background service is installed.
- Refresh the lab to read the results. Raw CLI output stays in a temporary directory during the run. The retained measurements go to the owner-only `data/lighthouse.sqlite` database.

## Analyze a saved public crawl

Choose one of the 20 latest completed Pure homepage audits and select **Analyze saved crawl**. The analysis reads local evidence, leaves the underlying crawl unchanged and runs only on demand. It considers up to 1,500 direct HTTPS 200 responses in URL order. It excludes private, blocked, noindex and incomplete JavaScript pages. **Coverage** reports partial structured data samples and skipped malformed records.

| Table | How to use it |
| --- | --- |
| Schema and schema types | Review JSON-LD syntax, contexts, graph types, names, breadcrumbs, FAQ entries, product images and offers, article authors and publication dates. Each page is limited to 32 blocks, 65,536 characters and 128 top-level or graph entities. Review warnings against the actual page before editing. The checks cannot establish rich result eligibility. |
| Accessibility | Distinguish the selected crawl's saved markup checks from each profile's latest Lighthouse observations. Each source shows up to 250 findings. |
| Similarities | Compare the strongest 250 pairs by TF-IDF cosine similarity on saved titles, descriptions and headings. Each document uses up to 64 terms. Terms recurring on more than 80% of pages are excluded in corpora of five or more. Pairs require at least three shared terms and a score of at least 70%. This measures wording overlap and cannot establish matching search intent. |
| Search visibility | Exact page URLs join the latest saved Google URL inspections, paired Search Console sample and up to 500 Bing AI pages. Review index verdicts, canonical conflicts, or at least 50 impressions without a click. Search Console uses Pacific dates. Bing AI uses UTC. Missing rows remain unknown. |
| GA4 landing pages | Match the audited URL to a saved GA4 landing path on the canonical host. Google performance requests sessions, engaged sessions and key events for up to 500 eligible public paths per 28-day period across channels. No row means unmeasured. These dates can differ from the paired Google reports. |
| GA4 periods and channels | Compare property totals, organic sessions, engagement and key events across the two paired Google windows. GA4 uses property-local dates. Channel totals cannot establish page-level attribution. |

For missing search evidence, use [Paired Google](http://localhost:8000/intelligence#paired_google) and [Bing AI citations](http://localhost:8000/intelligence#ai). No provider connections or credentials are required for analysis of existing reports.

## Local interfaces and verification

- `POST /api/intelligence/lab/import` accepts the report JSON as the request body. It returns the refreshed lab history and import receipt.
- `POST /api/intelligence/lab/analyze` accepts `{"audit_id": 1}` with the selected audit ID. It returns the lab history and the on-demand crawl analysis.
- Run `./venv/bin/python -m pytest -q test_lab.py` offline. Set `PURE_TEST_CHROMIUM` to a local browser executable to include the editor test. Tests use temporary databases and a simulated Lighthouse process.
