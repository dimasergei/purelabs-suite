# PureStudio

**Operator and developer handbook for the local PureLabs Growth Suite** · [SEO capability map](SEO_CAPABILITY_MAP.md) · macOS on Apple Silicon · Python 3.11+

PureStudio runs on one Mac. One FastAPI process serves six workspaces, seven detailed tools and eight background workers. SQLite stores the queues, history and evidence. Managed browser profiles and most media are stored under the checkout by default. Some adapters transfer media to remote services. The menu bar app and a regular browser use the same engine.

**Already installed?** Open [Autopilot](http://127.0.0.1:8000/autopilot). If it is unavailable, follow [Start and stop](#start-and-stop). **Taking over an existing installation?** Check [what can run automatically](#what-runs-in-the-background) before starting the server. A restart can resume work that sends email, posts content or contacts providers.

## Current local release

### Publisher outreach and source files · December 22, 2026

- The [next outreach round](observations/publisher-invitations-2026-12-22.csv) is separate from the earlier 14 submissions. Gmail confirmed 17 individual messages in Sent. One address at Ultimate Free Tools bounced, leaving 16 without a known failure. A Sent label does not prove delivery. The American Statistical Association, Investigative Reporters and Editors and KIS.tools returned form receipts. KIS.tools took a URL and business contact without a narrative field. This adds 19 submissions with a send record or receipt and no known failure. Six other forms have no confirmed receipt and three returned errors. No independent editorial link has been verified from this round.
- Use both submission registers and Sent mail to exclude prior organizations, including failed and uncertain attempts. Do not resend, pay for placement or treat applications as backlinks. The [earlier register](observations/publisher-submissions-2026-12-22.csv) and this one cover the two rounds under the expanded permission only. Earlier pitches are separate.
- [Pure Research Guides](https://getpurelabs.com/research-guides.xml) now has 165 dated items. The 148 archive entries without a date use the timestamp of their first feed release on December 10. Their article dates, the other 17 feed dates, all GUIDs and all destinations are unchanged. CheckRSS passed 11 checks including date validity and unique identifiers. The [feed repair](https://github.com/dimasergei/PURE/commit/d98a78bcd390753b97a24e2f9a925c0d44abccee) affects public distribution only.
- The [final search build](https://github.com/dimasergei/PURE/commit/b5fb25ed8a79799418b52b107c65dad562be52dc) refreshes the downloads in [llms.txt](https://getpurelabs.com/llms.txt) after the report exporter runs. The index identifies the commercial source and links directly to the 87-row CSV, its RIS and BibTeX citations, and both worksheet formats. The production index contains each of the five download URLs once. All five returned HTTP 200. All 20 focused storefront tests passed, including a repeated build and missing-file handling. Public links in this file help readers find primary sources. They do not establish a search ranking or an AI citation.

### Distribution and link accounting · December 22, 2026

- The [public Hugging Face dataset](https://huggingface.co/datasets/dimasrgh/supplier-coa-lot-code-audit) displays 87 rows. The header and every record match the original CSV after normalizing line endings. The card includes the data source, commercial affiliation, AI disclosure and a Python check. The check reproduced 34 repeated, 40 unique and 13 missing observations. The percentages 39.1% and 45.9% use all 87 rows and the 74 nonblank rows respectively. No new license was selected.
- [Two outbound links](observations/owned-dataset-2026-12-22.csv) on the card point to the CSV and analysis. Both are `nofollow` and owned. The updated suite excludes this dataset and its subpaths from earned counts and keeps other contributors on the same host eligible. Ten tool and feed directories are classified separately. No independent placement has been verified for this batch.
- [Submission log](observations/publisher-submissions-2026-12-22.csv) covers only the additional round. Gmail confirmed six individual messages to editors who invited resources. Each included the [standalone handoff CSV](https://getpurelabs.com/downloads/research/record-handoff-worksheet.csv). The UK Department for Education acknowledged receipt automatically. After installing the December 22 publisher update (`d411c5f`), the suite watches six public resource pages for that exact file. These checks never send messages. A publisher may use another page or target, so compare accepted URLs with the register. No repeat submissions or follow-ups.
- The [unit converter](https://getpurelabs.com/research-tools/unit-conversion), [research feed](https://getpurelabs.com/research-guides.xml) and [worked dataset](https://getpurelabs.com/research-documentation/report-traceability#repeated-lot-codes) received eight free form receipts in total. FORRT and UW–Madison acknowledged the worked dataset. The NHS R&D Forum and NoSignupTools returned no unambiguous receipt. Keep both attempts out of confirmed totals and check for a response before reconsidering them.
- The unbranded lot-code question was repeated after publishing the dataset. None of the 15 sources linked to Pure or this mirror. This is one immediate retest. Different source lists and indexing delays limit comparisons.
- Tests on Linux passed 1,061 suite tests and 705 subtests. Three tests require an unavailable browser profile package and one expects the macOS Arial Black font. The 211 focused tests and 37 subtests passed in a separate run. All seven storefront dataset, reference and feed tests passed. Targeted checks overlap with the full suite.

### Live verification · December 22, 2026

- On the Mac, the dashboard and Terminal comparison agreed on three imported domains for Pure. Peptilab and Hims are unmeasured. The Google filter returned two pairs from one domain in 1.25 seconds. The Bing filter returned two pairs from two domains in 1.18 seconds. Clearing the filter restored five pairs across three domains. The bulk job stayed cancelled and the five-minute schedule was enabled. The timer controls checks only. The active plan showed 51 of 600 shared checks used, 6 pending, 16 unavailable and 29 unlinked. The discovery provider was cooling down until 2:03 a.m. Toronto time. This snapshot is separate from the online sample and publisher decisions.
- A separate offline load test used 25,000 synthetic source–destination pairs over 5,000 domains in both local indexes. With DNS and sockets disabled, three quick comparisons finished in 71, 68 and 70 ms on the Linux test runner. Each matched the expected totals, kept both unmeasured peers blank and left the database modification times unchanged. These are test fixtures only.
- Production serves the [source data and citation panel](https://getpurelabs.com/research-documentation/report-traceability#lot-index-citation), [RIS](https://getpurelabs.com/downloads/research/supplier-lot-index-2026-12-16.ris) and [BibTeX](https://getpurelabs.com/downloads/research/supplier-lot-index-2026-12-16.bib) with HTTP 200. Both references point to the dated study. The Dataset markup links to the 18,161-byte CSV and identifies the Hugging Face copy with `sameAs`. The article links directly to the count check. The 165-item RSS feed discloses the publisher and AI assistance.
- Two additional exploratory Perplexity searches about lot-code datasets and record handoff worksheets showed no direct Pure source among 30 and 32 sources respectively. Keep these separate from the fixed five-question sample below. Availability on other platforms does not establish an AI citation.

### Publisher distribution · December 22, 2026

- The existing [Pure Research Guides feed on RSSAmp](https://rssamp.com/pure-research-guides) was overdue. A manual refresh changed its total from 50 to 55. [Five newly listed reader pages](observations/feed-refresh-2026-12-22.csv) linked to the five calculator URLs. A browser check of each source found a direct link with `rel="noopener"` and page-level `noindex, follow`. All five older readers displaced from page one still linked to Pure. Treat the new links as syndication on one existing domain. No new referring domains or independent editorial placements were verified in this refresh.
- Across the two dated checks there were 72 distinct source–destination pairs on 63 source pages across seven domains. This is a sample, not a claim that search engines indexed these links. The original 67-row check remains unchanged. Directory and syndication findings stay outside the editorial total.
- Follow-up tests passed all 38 focused checks and 18 subtests. The offline dashboard rendered all 56 views at 390 and 1,400 pixels, including the saved-link comparison. The public converter returned 125 mg for 0.125 g without sign-in. Keep Common Crawl off for quick checks. Previous partial bytes are retained unless deliberately discarded.

### Quick backlink checks · December 22, 2026

Open [Web graph](http://localhost:8000/intelligence#open_graph) for online links or a local comparison. Neither needs the Common Crawl download.

1. [Google Search Console Links](https://search.google.com/search-console/links?resource_id=https%3A%2F%2Fgetpurelabs.com%2F) shows Google's sample for the verified property. [Ahrefs' free checker](https://ahrefs.com/backlink-checker) accepts a public domain, subject to its own limits. Results stay with the provider until you import an export.
2. **Compare saved links** accepts one domain and up to five peers, even during a transfer. The same read-only lookup is available immediately after a pull with `./venv/bin/python -m seo_engine.quick_links getpurelabs.com peptilab.ca hims.com`. It reads local Reference index rows, Backlink Gap and completed graph summaries. Missing data stays unmeasured. Separate providers overlap. The GSC column is part of the Reference index count. A stored pair alone cannot establish a live editorial link.
3. The lookup uses a two-second processing budget and labels incomplete coverage. Reference index checks at most 25,001 recent non-owned rows per target. Backlink Gap has a 100,000-pair cap. Examples are limited to 16 per source per target. Graph counts come from the latest completed comparison containing that target, with the release date shown. The lookup never opens the compressed graph files.
4. **Optional full Common Crawl scan** is for historical competitor overlap. The first run needs about 8 GB plus local processing time. It requires separate confirmation. Transfer estimates now use byte progress and validated file size. Unknown sizes show speed only. Estimates cover the current pass. Keep the Mac awake for a full scan. Cancelling leaves previous reports intact. Use **Discard saved transfer** only when intentionally deleting partial files.

**Online sample.** The [December 22 source list](observations/public-links-2026-12-22.csv) records 67 existing source URL and final destination pairs on 58 source pages across seven domains. Of those pairs, 50 came from distinct RSSAmp reader URLs, one from its feed listing and 16 from directory pages. The check followed links to 41 different final Pure URLs, collapsing repeats on the same source. Redirects can consolidate older destinations. These observations establish neither indexation nor follow attributes. Keep them separate from new editorial placements and do not add the Google totals to this overlapping sample.

**Validation.** The Mac suite passed 1,056 tests and 705 subtests in the Linux workspace. Three browser profile tests lacked camoucat and one OCR test could not load its macOS font. The 54 reports, overview and report builder passed offline Chromium checks at widths of 390 and 1,400 pixels, including the quick comparison and signed-in sample form. Production serves the [worked example](https://getpurelabs.com/research-documentation/report-traceability#research-record-handoff), [printable worksheet](https://getpurelabs.com/downloads/research/record-handoff-worksheet.html) and [CSV template](https://getpurelabs.com/downloads/research/record-handoff-worksheet.csv). A fresh crawl is still needed to measure changes to older audit findings.

The December 22 Reference index contained five imported pairs on three directory domains, including Google's two links from peptideslookup.com. These counts overlap. No new educational placement was confirmed. [The record handoff worksheet and calculation example](https://github.com/dimasergei/PURE/commit/6d0986f97b9fb94848a14d0858abe0334343b0a5) extend the guide used for outreach.

### December 22, 2026 · Growth, links and AI visibility

- **Live site.** All 54 report keys and titles work through the matching [Admin Studio release](https://github.com/dimasergei/PURE/commit/a8eeccc26baf0cbf9ec40b1f8bcfd0c2886a2950). The [shop](https://getpurelabs.com/shop) now links to 20 catalog references. The measurement and unit-price pages link to each other. [llms.txt](https://getpurelabs.com/llms.txt) includes the research guides and collections. Publication alone cannot establish discovery or citation.
- **Google.** The December 22 inspection of 34 research pages returned 32 passes and no canonical mismatches. The supplier checklist and tirzepatide comparison were outside the index. Search Console accepted indexing requests for both. Check again in URL Inspection after Google recrawls them. In the absence of compatible service reports or CSV data, Search Console and Analytics show labeled, read-only results from paired Google history. Those figures do not populate native imports or forecasts. The 24-hour owner refresh requires both paired tabs open and signed in.
- **Earlier outreach.** The Links report in Google Search Console showed two directory links from one site. Neither qualifies for the new educational publisher goal. Twelve individual pitches were sent to editors inviting resources on December 22. One address rejected external senders. All twelve institutions are excluded from suggestions, including on clean installations. The worker only monitors the public reading lists. It never sends a pitch. Keep bounces, directory listings and unverified candidates out of earned totals.
- **Milestones.** Autopilot and Domain Overview track 300 new, distinct publishers separately from 300, 1,000 and 3,000 verified source–destination pairs. An additional qualifying page on an eligible publisher can increase the link count. Repeated checks cannot. Baseline, owned, restricted, unattributed, unverified and directory results do not qualify. The verifier can retain up to 6,400 pairs on 3,200 pages. Its ceiling is 600 page checks per UTC day, including renewals. Capacity is not a forecast.
- **Rank publishers.** Open [Web graph](http://localhost:8000/intelligence#open_graph) and choose **Rank publisher prospects**. Use the Backlink Gap imports alone or combine them with a completed Pure scan that includes competitors. A publisher needs evidence from two distinct competitor groups. A Pure-only scan provides no peer overlap. The local comparison supports 250,000 graph publishers and 100,000 imported pairs, with 200 results per page. It excludes previously targeted publishers, ignored sites, recorded contacts, owned domains and opt-outs. Check source pages and current editorial terms individually. Ranking never visits publishers or awards credit.
- **Observed AI visibility.** On December 22 one signed-in Perplexity session listed Pure in the branded answer (7 of 10 source URLs) and in none of four unbranded answers (0 of 40 URLs). This is a five-question sample of source lists. Public answer citations, Bing reports, model comparisons and referrals are separate measurements. The [reviewed observations](observations/perplexity-2026-12-22.json) contain only fixed questions, date, provider and counts.
- **Record another sample.** In [AI citations](http://localhost:8000/intelligence#ai) open **Signed-in AI search samples**. Select the provider and Toronto date, count distinct source URLs and the subset on getpurelabs.com or www.getpurelabs.com, then confirm your review. Leave unanswered questions blank. A segment needs all of its questions before a rate appears. Owners and admins with import access can post 1–50 rows with `confirmed: true` to `/api/intelligence/ai/search-samples`. Conflicts roll back the entire batch. Identical repeats add nothing. The latest 3,000 observations are displayed from private `data/search_samples.sqlite`. No answer text or session links are accepted.
- **Recheck the crawl.** The crawler now excludes inert template controls from extracted content after privacy checks and invalidates older incremental parses. Run a fresh homepage audit to measure remaining accessibility flags, orphan pages and title similarities. Review genuinely distinct pages individually before changing any canonical.

For an existing Mac, keep the VPN connected and use the short wait below. The five-question import is optional and repeated imports are deduplicated. The installer waits for active work before restarting. It does not start a bulk transfer.

```bash
cd "$HOME/purelabs-suite" && git pull --ff-only origin main && ./venv/bin/python -m seo_engine.search_samples observations/perplexity-2026-12-22.json && /bin/bash ./enable_autopilot.command --boost --wait
```

### Other installed tools

- [Identity, roles and workspaces](TEAM.md) covers optional OIDC, SCIM Users, denied permissions, activity integrity and isolated workspace processes. The owner remains a local account. Each workspace uses its own private data directory and port.
- [Performance lab](PERFORMANCE_LAB.md) includes local Lighthouse measurements, accessibility checks, JSON-LD diagnostics and metadata similarity. In Site Audit the VPN-confirmed Pure homepage uses bounded concurrent workers, rechecks response bytes on incremental passes and honors origin cooldowns.
- After a completed JavaScript audit, run `./venv/bin/python -m site_auditor.verify_live AUDIT_ID --vpn` from the checkout while connected to Proton VPN. Use the numeric ID. The command makes at most one repair pass for up to 50 incomplete pages, then measures two public HTML passes of up to 1,500 URLs each. The second can reuse identical analysis. Reaching the URL cap, leaving listed URLs unchecked or triggering a slowdown stops the benchmark before the next HTML pass. **Sitemap checked** shows checked entries divided by discovered entries. A check can record a block, redirect or failure. Keep Terminal open. Stop with Control-C. A partial scan stays in the history. The optional `--history` enables local evidence updates. The optional `--lighthouse` uses the installed CLI for the homepage. No automatic installation occurs.
- In Source history, **Update index now** reads one batch from each saved source. Optional automatic updates run every 15 minutes or once a minute while a batch remains. Observations are retained across imports and status corrections. Missing rows cannot establish loss. This ledger excludes known owned and directory publishers. The original indexes retain their own data. Common Crawl partial downloads resume only when the server supports strong validation and correct byte ranges. Earlier releases' in-flight transfers retain their original behavior. Web graph shows a rolling rate and time remaining for the current pass only. Each restart restores the last recorded result. A rejected second file can leave the first file available for verification.
- In Model comparison, load already installed Ollama models and choose languages. Saving pins the selected versions. A stopped or failed run can resume missing responses. The latest 5,000 samples from the prior 90 days feed model history. AI markets handles separately authorized OpenRouter free models with one shared daily limit. No external route is activated by the update.
- Under Report schedule choose a title, brand, color, sections and Toronto schedule. In Report inbox enable private copies or macOS notifications for new reports. Files in `data/report-outbox/` outlive the internal report inventory. The OS may suppress desktop notifications. Browser filters and comparisons stay in memory for the current tab.
- Search the report menu by name. Use **View** beside a row, choose **Compare with another row**, then open the second record. Numeric differences are selected minus pinned. Only compare rows with matching measurement units and scopes.

### Additional measurements

- Under **Domain rankings → Import a ranking list or host counts**, select **Common Crawl · host counts**. Use an authorized [host annotation export](https://github.com/commoncrawl/cc-index-annotations) with the columns `surt_host_name,crawl,hcrank10,webgraph_outdegree,webgraph_indegree`. A host name such as `getpurelabs.com` appears in a quoted CSV field as `"com,getpurelabs"`. The import can read one CSV, including a zipped CSV, within the 160 MiB limit. Only requested hosts with measured counts are saved, up to 5,000 unique host and crawl pairs. Compare counts within the same crawl. These aggregates include technical links and never increase earned publisher counts.
- **Google performance** requests GA4 landing pages separately from referrals and overall sessions. An unavailable dimension leaves the other reports intact. **Performance lab** matches these saved sessions to audited public pages by exact URL. Google service permissions and property configuration are required for a new sync.

## Find the right control

| Goal | Start here | What counts as a result |
| --- | --- | --- |
| Run research daily or check one site now | [Autopilot](#autopilot) → Daily Growth Loop or SEO Fixer | A run with messages, provider results and a saved audit. Proposed edits await implementation. |
| Review potential publishers, compare link evidence, inspect markup and search performance, or request checks from Admin Studio | [SEO Intelligence](#seo-intelligence) | Separate reports for imported data, observed answers and verified publishers. |
| Check rankings, competitors and keyword opportunities | [Growth](#growth) → SEO | Saved metrics by engine, country and device. Check the report source, date and completeness. |
| Review technical issues and compare crawls | [Site Audit](#site-audit) | A crawl ID, page details, issue filters, differences and CSV export. |
| Track independent backlinks and citation paths | [Link campaigns](#read-the-numbers-and-verify-a-citation) | A verified URL pair at each hop. Directory listings, owned publications and pitches are separate. |
| Write, export or publish a document | [Drafts](#draft-review-export-and-publish) and [publishing campaigns](#publishing-campaigns) | Draft ID, exported file or remote receipt. Check the public destination separately. |
| Notify search engines | [Indexing](#indexing-and-feed-notifications) | Submission state by URL and provider. Search visibility requires separate evidence. |
| Manage publishers, correspondence, citations and reports | [Outreach](#outreach) | Local stages, delivery attempts, suppression and verified placement reports. |
| Collect ad references, edit authorized media or create captions | [Studio](#studio) | Saved creative or playable render with matching subtitle files. |
| Manage local browser sessions or Android devices | [Fleet](#fleet) | Session logs, selected device and user, task results and any remote confirmation. |
| Configure credentials or diagnose connections | [Settings and integrations](#settings-and-integrations) | Separate results for saved configuration, connectivity and individual operations. |

**For operators** · [First installation](#first-installation) · [Controls and navigation](#controls-and-navigation) · [Background work](#what-runs-in-the-background) · [Backup and restore](#backup-and-restore) · [Troubleshooting](#troubleshooting)

**For maintainers** · [Architecture](#architecture) · [SQLite schema](#sqlite-schema) · [Files and browser state](#files-and-browser-state) · [HTTP reference](#http-reference) · [Request models](#request-models) · [Function index](#function-index) · [Change recipes](#change-recipes) · [Testing](#testing)

> **Operating boundary**
> This repository is the dashboard served on port 8000. The public storefront, WordPress.com, publishing accounts, connected Gmail mailbox and any independently scheduled assistants are separate systems. A local switch cannot stop an already submitted remote job. A configured integration may be unavailable or billable. Use your own authorized data, devices, media and destinations. Keep this server on loopback.

## First installation

### Choose the deployment

- **Existing Mac** — keep the checkout, its virtual environment and private files together. To locate the running copy, use the commands below. Check the printed folder before changing anything. A second clone will start with different data.
- **New Mac** — use a stable, user-writable folder with space for render outputs, models and browser profiles. The supported desktop target is macOS. Python needs SQLite, SSL, timezone data and Unix file locking. The launcher build also needs Apple's command-line developer tools and a loadable Python shared library.
- **Development** — use a separate checkout with empty storage and no production credentials. Tests exercise real filesystem writes. Never copy the live queue to a running test instance. The app assumes one process per checkout.

Locate an existing listener from Terminal on the Mac.

```bash
pid=$(/usr/sbin/lsof -nP -t -iTCP@127.0.0.1:8000 -sTCP:LISTEN | head -n 1)
if [ -n "$pid" ]; then
  /bin/ps -p "$pid" -o command=
  /usr/sbin/lsof -a -p "$pid" -d cwd -Fn | sed -n 's/^n//p'
fi
```

For **a new checkout only**, use a Python 3.11+ interpreter. The example uses Python 3.12. From then on, run all commands in the repository root.

```bash
git clone https://github.com/dimasergei/purelabs-suite.git
cd purelabs-suite
python3.12 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python -m pip check
mkdir -p data/raw_videos data/audio data/processed_videos
chmod 700 data
/bin/bash ./restart_dashboard.command --start
```

[requirements.txt](requirements.txt) includes unpinned dependencies as well as exact pins. A fresh install can resolve differently from the last working environment. Record a known good environment privately before upgrading. Review installation failures instead of assuming the app's optional import fallbacks installed a missing package. Use the directory name `venv` because launch scripts reference it explicitly.

| Capability | Additional setup and verification |
| --- | --- |
| Core dashboard | FastAPI, Pydantic, Uvicorn, SQLite and the packages in the requirements file. HTML, CSS and JavaScript are served directly. No frontend build or separate database server is needed. |
| Browser-backed features | Install the browser runtime with `./venv/bin/python -m playwright install chromium` if needed. Playwright's Python package and browser binaries are separate. Camoufox additionally needs a compatible package and browser runtime. Check Settings and a blank profile before depending on browser work. |
| Android | On macOS use `./venv/bin/python -m mobile_bot.setup_adb` to check or install the pinned adbutils binary. It validates a bundled download before writing and runs the version check. Connect only an authorized device and approve debugging on it. Fleet's simulator can be used without a phone. |
| Local writing | Run Ollama separately and install the selected model. Check **Settings → Local AI**. The endpoint, model and fallback vary with the tool. |
| Video | FFmpeg comes from imageio-ffmpeg. Test local audio, subtitle support and available fonts before a long batch. Speech models may require separate downloads. See [speech and processing boundaries](#speech-and-processing-boundaries). |
| Credentials | First launch initializes the local settings files. Enter secrets only in the local interface or protected configuration. Configure the minimum required services and check each before enabling automatic work. |

### First smoke check

1. Run `/bin/bash ./restart_dashboard.command --check`. Expect the page availability message. This compares the served Autopilot HTML with the current checkout and checks the pages and assets. It does not exercise every API or provider.
2. Open [the dashboard](http://127.0.0.1:8000/). Use **Quick jump** to open Settings. Check the server indicator and local tools. A disconnected phone is expected on a workstation without Android hardware.
3. For a new installation, leave the daily switch off. Read the plan and pending queues. For an existing machine, avoid changing a schedule merely to test the UI.
4. Try **Growth → SEO → Load saved**. An empty result on a fresh database is normal. Use the [private testing procedure](#testing) for operations with external effects.

## Start and stop

| From the repository root | Behavior |
| --- | --- |
| `/bin/bash ./restart_dashboard.command --check` | Readiness check only. Checks the HTML and route responses. |
| `/bin/bash ./restart_dashboard.command --start` | Starts an idle installation or verifies the listener already in place. Preferred for opening the dashboard. |
| `/bin/bash ./restart_dashboard.command` | Restarts a verified engine. Wait until work is idle. This command does not perform the full queue preflight used by the installer. |
| `/bin/bash ./restart_dashboard.command --stop` | Stops the local server. Unloads an installed agent from this login session while keeping its plist. |
| `/bin/bash ./enable_autopilot.command` | Installs or checks a per-user LaunchAgent. Existing work and daily choices remain separate. |
| `/bin/bash ./enable_autopilot.command --growth` | Also opts an existing active Pure plan into the growth bundle. Read [Autopilot](#autopilot) first. |
| `/bin/bash ./enable_autopilot.command --boost` | Enables five-minute discovery and verification on the active Pure plan. Can restart the dashboard. Makes no publisher submissions. |
| `/bin/bash ./enable_autopilot.command --boost --wait` | Wait up to 90 minutes for active work to finish before the boost restart. Keep Terminal open and the Mac awake. |
| `/bin/bash ./enable_autopilot.command --boost --wait-long` | Wait up to 48 hours for an overnight crawl or graph scan. The installer checks for active jobs again before restarting. A timeout leaves the service running. |
| `/bin/bash ./enable_autopilot.command --disable` | Removes the matching startup agent and stops its supervised server. Start manually afterward if desired. Local schedule records remain. |
| `/bin/sh ./start.sh` | Convenience startup. On an idle Mac it activates an existing venv, installs requirements, sets up ADB and calls the launcher. If the Mac already has a listener it delegates to `--start`. The non-Mac branch still invokes the Mac-oriented ADB helper. |

**Wait for active jobs.** To update the standard installation from any Terminal folder, first confirm your checkout is on `main` and review local edits. Use the following command when you also want the five-minute link checks enabled on the active Pure plan.

```bash
cd "$HOME/purelabs-suite" && git pull --ff-only origin main && /bin/bash ./enable_autopilot.command --boost --wait
```

The optional wait checks running Autopilot jobs, campaign passes, crawls, video work, Android actions, publishing, indexing and outgoing mail every five seconds. A search cooldown alone does not block restart. The installer names the blocking queue and prints progress about once per minute. Ctrl-C cancels the wait. A 90-minute timeout skips the restart. Any Git update already downloaded remains on disk. The installer checks again before acting and can still stop if another job starts.

**Login and sleep.** The plist is `~/Library/LaunchAgents/com.purelabs.purestudio.engine.plist`. It specifies the checkout's absolute working directory, RunAtLoad, KeepAlive, a 30-second throttle, owner-only umask and a 90-second exit timeout. The internal `--agent` path runs Uvicorn with a power assertion. Manual macOS launch also uses `caffeinate -i`. Keep the Mac logged in, powered, online, awake and connected to the required network. Closing a laptop lid, logging out or losing connectivity can interrupt work. Check the actual service with

```bash
/bin/launchctl print "gui/$(id -u)/com.purelabs.purestudio.engine"
tail -n 60 data/dashboard-server.log
```

Treat logs as private. The installer refuses conflicting agents and can defer restarts while tasks are active. Normal restart checks the listener and avoids killing an unrelated service. Do not terminate an unidentified process. If moving the checkout, disable the old agent while the original path is valid, back up data, recreate the venv at its final path and rebuild the launchers.

**If a boost stops at “Port still occupied.”** The discovery option can already be saved while the server still shows **Manual startup**. Wait for running work to finish, then run `/bin/bash ./enable_autopilot.command --boost` from the installed checkout. This reuses the saved plan. A manual server must match the current user, working directory, Uvicorn command and open dashboard lock before the installer will stop it. A different listener appearing during shutdown is left alone. If the port stays busy, inspect the printed listener table and resolve the conflict before retrying. The installer checks both the loaded login service and the live Autopilot plan. Confirm **Starts at login · Crash recovery on** and **Every 5 min** in [Autopilot](http://localhost:8000/autopilot#citations). These indicate supervision and scheduling. The latest campaign result shows what was actually found.

**Temporary launchd jobs.** An earlier `launchctl submit` job named `com.purelabs.suite.dashboard` can keep the dashboard online even when Autopilot reports **Manual startup**. That label only checks for the installed engine's environment flag. If the matching login plist is already present, `--boost` recognizes the submitted job by its service record, Python path, user, Uvicorn application, dashboard lock and single listener. It registers the login service first, rechecks idle work and ownership, then unloads only the submitted job by label. It waits for `com.purelabs.purestudio.engine` to own the port and verifies the HTTP responses and saved plan. A different checkout, a persistent service under the old label or a replacement process requires inspection. Do not kill the process by port.

### Menu bar and desktop window

The menu in [menubar_app.py](menubar_app.py) offers **Open PureStudio**, **Restart Engine** and **Quit PureStudio**. Opening ensures the server is ready and launches the helper window. Closing the window leaves the engine running. Quit requests `--stop`. The menu's status reflects its last command. Use the readiness check for current status.

Building the optional viewer requires an existing `assets/` directory. Run the first two commands only if you want the application bundle. The last command replaces the installed app under `/Applications` and opens it. Inspect the generated app before installing it.

```bash
mkdir -p assets
./venv/bin/python build_purestudio.py
/bin/bash ./update_viewer.command
```

[build_purestudio.py](build_purestudio.py) reads three logo polygons from [dashboard/shell.js](dashboard/shell.js), writes the icons and uses clang to build the menu and embedded webview helper under `build/PureStudio.app`. Both depend on the local Python installation and checkout. If changing the logo, update its extraction rule too. [update_viewer.command](update_viewer.command) checks both bundles, stages the new app, stops matching launchers, preserves the previous bundle and attempts rollback if installing or opening fails. It then checks the engine and opens the helper. Record the printed backup location.

## Controls and navigation

**⌘K** on Mac or **Ctrl+K** opens Quick jump. Type part of a workspace name. Return opens the first match and Escape closes the dialog. The six workspace links appear in the sidebar or the research header. In SEO Intelligence, press `/` outside a text field to search local evidence and use **Tools** to show the report list on narrow screens. A focused editor opens inside a workspace with **Done** to return. Opening its own URL shows the longer tool with related sections together.

| Workspace | Direct links | Detailed tools |
| --- | --- | --- |
| Autopilot | [Home](http://127.0.0.1:8000/autopilot) · [Link campaigns](http://127.0.0.1:8000/autopilot#citations) | Run messages and metrics lead into the corresponding workspace. |
| Growth | [SEO](http://127.0.0.1:8000/growth#seo) · [Audit](http://127.0.0.1:8000/growth#audit) · [Outreach](http://127.0.0.1:8000/growth#outreach) · [Indexing](http://127.0.0.1:8000/growth#indexing) | [SEO and publishing](http://127.0.0.1:8000/seo) · [Crawler](http://127.0.0.1:8000/audit) · [CRM](http://127.0.0.1:8000/outreach) |
| Studio | [Ads](http://127.0.0.1:8000/studio#ads) · [Video](http://127.0.0.1:8000/studio#video) | [Swipe File](http://127.0.0.1:8000/ads) · [Video Factory](http://127.0.0.1:8000/video) |
| Fleet | [Browsers](http://127.0.0.1:8000/fleet#browsers) · [Devices](http://127.0.0.1:8000/fleet#devices) | [Browser profiles](http://127.0.0.1:8000/antidetect) · [Mobile Bot](http://127.0.0.1:8000/mobile) |
| [SEO Intelligence](#seo-intelligence) | [Domain Overview](http://127.0.0.1:8000/intelligence) · [All 54 reports and tools](#report-directory) · [Report builder](#report-builder) | [Domain and traffic imports](#domain-and-traffic-imports) · [Keyword and writing workflow](#keyword-and-writing-workflow) · [Publisher decisions](#publisher-decisions) · [Custom checks and crawler logs](#custom-checks-and-crawler-logs) · [Brand performance panels](#brand-performance-panels) |
| Settings | [Services and checks](http://127.0.0.1:8000/settings) | Service groups, saved state, account tests and WordPress authorization. |

Use one origin consistently. `localhost` and `127.0.0.1` can reach the same engine but have separate browser storage and cookies. The links in this handbook open the reader's own machine. In **System health**, verify the VPN independently before confirming it. The switch records your assertion in the browser. It cannot start Proton, detect a disconnect or guarantee a provider's IP allowlist still matches.

## Autopilot

Open [Autopilot](http://127.0.0.1:8000/autopilot) to run a task, edit the single local plan or review recent work. The dashboard process owns the workers. Closing the tab leaves a running server alone. Keep the Mac awake, logged in, online and connected to Proton VPN for scheduled research. The sidebar switch records your confirmation in browser storage. It cannot detect a disconnected tunnel, and unchecking it leaves saved schedules in place.

### Run once, schedule or pause

1. **Enter the site and search terms.** Use a bare domain. The form accepts an HTTPS root, normalizes case and strips a leading `www.`. Separate 1–10 keywords with commas or newlines, up to 140 characters each. Exact duplicates collapse after trimming. The starting plan targets `getpurelabs.com` with `research peptides`, `GHK-Cu`, `BPC-157`, `TB-500` and `third party tested peptides`. Scheduling and all four options start off. Editing Website clears the option checkboxes.
2. **Start small.** Confirm the VPN and use **Find fixes** for a read-only crawl. Select **Save changes** before **Run growth loop**. The daily button works with 24/7 off for research and a small audit. With 24/7 on, a manual daily run matching the saved domain and ordered keyword list can also execute the enabled options, including external IndexNow submissions.
3. **Schedule.** Select the desired options and enable **24/7**. This saves the form and makes the plan due immediately. Subsequent runs are due 86,400 seconds after a worker claims the schedule. Editing an active plan preserves its due time. An overdue plan gets one pass when the worker is available. A queued or running daily job matching the due plan can satisfy that pass.
4. **Check results.** Select a run in **Live output** and follow its linked results into Growth or Studio. **Run history** shows the last 15 runs, five per page, with filtering, sorting and expandable messages. The page polls while visible, every 1.5 seconds during work or 6 seconds while idle. Metrics also refresh every 30 seconds.
5. **Pause.** Turning off **24/7** uses the last saved values and clears the due time. It stops future scheduled runs and disables the linked citation checks. It leaves queued jobs and already dispatched work intact. Check Growth, Outreach, Fleet and WordPress separately for active trackers, queued delivery, scheduled posts and other work. External calendar or email automations have their own controls.

On macOS, `enable_autopilot.command --growth` requires an enabled Pure plan and matching `SITE_HOST`. It switches on authority, drafts and IndexNow and queues a daily job if those three options were not already on and the Autopilot queue is idle. `--boost` enables placement checks on the active Pure plan and refreshes the supervised dashboard when idle. Neither flag creates the initial enabled plan. The login agent and the daily switch control different things.

### What the three run buttons do

| Button | Work and results |
| --- | --- |
| **Run growth loop** | Runs eligible authority and placement steps, then keyword research, optional local drafting, the audit and eligible crawler checks and IndexNow processing. The main loop never sends email or publishes a post. |
| **Find fixes** | Crawls up to 10 URLs from the HTTPS homepage, depth 2. Suggests repairs for HTTP errors and edits for title, description, canonical, H1 and image alt issues. The log shows up to 12 proposals, prioritizing errors and frequently linked pages. Review the full audit before editing the site. |
| **Create five videos** | Enter an authorized public clip URL. One Studio submission requests five variants. All five must reach `Ready` for a completed run with five download links. Check individual Studio jobs for partial output. No social post is made. |

The daily loop uses free US desktop DuckDuckGo results, with suggestions from the keyword research providers. Each term gets up to 120 seconds. A position refers to the site or its subdomains in that organic response. A full ten results with no match means outside the top ten. A shorter list with no match leaves the rank unknown. An individual failure usually leaves the remaining terms and audit runnable. HTTP 429 ends keyword processing for that run. Suggestions are saved in SEO research. Use Growth to configure persistent rank trackers separately.

### Daily options and external effects

| Option | Behavior and troubleshooting |
| --- | --- |
| **Monitor Open PageRank** | `autopilot/authority_watch.py` reserves one automatic attempt per domain per UTC day before the request and allows 25 seconds. A missing key releases the reservation. A valid 0–10 result updates the free Growth report. Errors preserve earlier scores. Check the key for 401 and the registered IPv4 address for 403. A 404 means no score is available. The lookup cannot enroll a domain. |
| **Discover and verify backlinks** | On Pure, this enables the separate five-minute worker below. Other sites get daily checks of saved external placements when the site matches the configured host. With IndexNow and placements both active on a completed Pure daily sitemap crawl, `bot_access.check` evaluates robots.txt for Googlebot, Bingbot and OAI-SearchBot against eligible pages. The counts estimate permission only. They provide no evidence of visits or indexing. |
| **Save private drafts** | For Pure only. `autopilot/private_drafts.py` maps supported keywords and aliases to up to 40 curated documentation topics. It removes near-duplicates against existing drafts and the editorial series, then rotates subjects. **Topics left** counts eligible topics. Configure a local Ollama text model on a loopback HTTP endpoint, default `http://localhost:11434`. The worker checks model metadata, reserves one generation attempt per UTC day before inference and allows 180 seconds. Invalid, duplicate or out-of-scope output is skipped. Review successful local drafts in Growth. |
| **IndexNow · new or changed public pages** | Requires the saved host to match the plan. Changes the daily audit from the 10-URL crawl to a homepage and sitemap scan of up to 500 URLs at depth 0. Settings must verify a root-level HTTPS key file before delivery. Open **Growth → Indexing** for queue status. |

**IndexNow eligibility.** The first comparable audit provides a baseline. Later scans compare eligible body hashes, titles and descriptions against previous comparable audits. A previously listed sitemap placeholder alone cannot prove a URL is new. Eligible pages require successful HTML extraction, HTTP 200, sitemap membership and identical same-host requested, final and canonical URLs. The filters exclude duplicates, redirects, private paths, query strings and blocked or non-indexable pages. A failed key check can hold changes until a comparable audit. Existing failed or cancelled deliveries stay in their current state. The overview reports the latest automated batch, including HTTP 202 receipts awaiting validation. A submission receipt does not establish inclusion in search results.

### Read the numbers and verify a citation

- **Tracked keywords** counts distinct active tracker keywords across the workspace, ignoring case. **Videos queued** includes waiting, downloading and processing jobs. **Last 7 days** counts run creations in all states and compares them with the preceding seven UTC dates.
- **Audit score** is the rounded percentage of checked URLs returning HTTP 200 with no reported issues. Click it to compare the last two completed, nonempty homepage crawls for the saved domain, including its `www` variant. The delta is in percentage points. Check crawl scope before interpreting a change.
- **Direct sites** on Pure counts distinct Tier 1 sites with an unrestricted direct link checked in the last seven days. The smaller labels show the restricted, directory and owned totals separately. Other sites show today's verified external placement pairs. **All activity** samples video jobs, mobile events, browser logs and SEO publications every seven seconds. It interleaves up to four records per source, or up to 16 for a single filter. Use individual workbenches for detailed history.

**New sites linking directly to Pure** tracks the goal of 300 new referring sites. The first enabled worker poll snapshots previously observed direct domains, including older and restricted links. An empty baseline is valid. Subsequent restarts and pauses preserve it. Each new publisher domain counts once while it has current unrestricted in-content evidence, an explicit Pure Labs or getpurelabs.com credit in the visible anchor, and an exact educational target confirmed by a completed homepage audit within seven days. The root URL, unverified targets and missing attribution stay out of the goal. Open **Citation coverage → Goal evidence** for the reason per pair. This conservative filter can miss a credit in surrounding prose. Inspect publisher independence and attribution on the rendered page before reporting editorial acquisitions. Multiple pages, repeated buttons, owned blogs, known directories, WordPress referrals and indirect paths add nothing to this counter. Expired or unavailable evidence leaves the active count until reverified. An unavailable check does not establish that a link was removed. The first observation date can differ from the publication date.

Open [Link campaigns](http://127.0.0.1:8000/autopilot#citations) → **View verified links**. Inspect the source, exact destination, anchor, rel values, page restrictions and check time. Older observations without saved link details show an unavailable label until the next successful check. Tier 1 links directly to Pure. Tier 2 links to a verified Tier 1 page. Tier 3 links to a verified Tier 2 page. A stale or missing parent breaks the path. A restricted hop carries its restriction forward. Each publisher receives credit at its closest tier. Citations of Pure's WordPress pages have a separate evidence list. Owned pages cannot act as independent intermediate publishers. Known directories and paths through them are labeled separately. The two destination counts track outside domains linking to `getpurelabs.com` and `purelabsresearch.wordpress.com` independently.

The worker polls at least once per minute when idle. It reserves a five-minute interval before each pass and skips missed intervals after a restart. It migrates older completed one-hour and six-hour schedules automatically. It requires an enabled matching Pure plan and placement option. Each pass can check three saved CRM placement pages (50 per UTC day), plus eight other public source pages (600 per UTC day across renewals and discovery). Up to half the source batch is reserved for the second verification step, where newly discovered URLs get priority. The daily budgets and the once-per-source daily limit still apply. Each pass has up to three paced searches in total. The engine and country rotate across DuckDuckGo and Bing in the US and Canada. They share a search cooldown. The worker always schedules a Pure destination and a search for educational invitations. A spare slot looks for a different teaching need. When the only other target is the owned WordPress site, its search alternates with that second invitation. Search order rotates. An explicit zero-result page allows the next independent query. An unrecognized response, challenge or HTTP error stops the search batch. Search pauses for an hour on the first failure, doubling on successive failures up to 24 hours. A longer Retry-After takes precedence. The pause survives restarts and leaves ordinary link checks running. A previous ambiguous challenge keeps the original one-hour wait. The status shows the number of searches attempted and any interruption. Stored candidates are capped at 6,400 pairs on 3,200 source pages. Verified sources due for renewal after five days get priority. A full batch reserves the final slot for discovery unless all slots are needed for evidence aged six days or more. Evidence expires at seven days.

**Unverified search leads** appears for results with at least two distinct signals. Zero and one point results stay out of both the reading queue and the invitation checker. This rule never filters direct citation candidates. Old unscored rows disappear from the queue on the next maintenance pass. Prior contact decisions and check records remain separate. The worker rotates through 23 topics, from public datasets to source evaluation. It stores up to three new candidate sites from a search, with one URL per publisher, the topic and discovery time. The search queue collects no contact addresses. An independent invitation check can read an eligible public page when the campaign is enabled. The queue keeps up to 120 publishers for 30 days, ranked by matches in the result title and URL path. Invitation wording, a specific teaching material and a relevant topic each add one point. Ties favor recent finds. The score measures text matches only. It cannot establish editorial consent, authority or an earned link. A result here is unverified. Check the exact invitation, contributor and AI terms, parent institution, recipient, previous Sent mail and opt-outs before considering any suggestion. Autopilot, Invitations and imported backlink opportunities check known parents, local CRM records, opt-outs and the [publisher register](#publisher-decisions). Suppressed suggestions disappear on refresh. Historical pass counts and independently checked links remain available. If the exclusion lookup fails, new suggestions are withheld. Reconcile Gmail separately. This queue creates no CRM sequences, posts or emails.

**Invitation review** in [Publishers](http://127.0.0.1:8000/intelligence#publishers) reads one eligible page per enabled campaign pass. Sources include the CS-DCC training resources, Teaching with Real Data, the [Auburn University Research Resource Hub](https://research.auburn.edu/resource-hub.php) and the filtered discovery queue. Autopilot shows recent matches, a link to the evidence and the Toronto daily publisher check count separately from search leads. It reads only local receipts during dashboard refresh. Stanford SPORR and CASP remain eligible for public link checks only. A section link is checked at the page level. Inspect the fragment manually. It reserves a publisher before making a request. At most 12 publisher checks can run per Toronto day, additionally limited by the shared source budget. An unavailable result waits at least one day. A completed check waits at least seven days. A longer Retry-After takes precedence. Review a match within seven days. The local screen excludes known contacted parents, CRM domains, opt-outs, directories and owned sources. Gmail history still requires separate review. It pairs invitation language with a possible lesson, audience and destination. Reopen both pages and verify the publisher's terms before using a suggestion. Files imported into Backlinks contribute comparison data only. This check creates no mail, submissions or placements. The separate [Gmail rules](#mail-consent-and-replies) govern any outreach.

**Reading progress** starts with [Activity](http://127.0.0.1:8000/intelligence#activity). Compare rolling 24-hour totals with up to 2,016 pass receipts from the last seven UTC days, then [Sources](http://127.0.0.1:8000/intelligence#sources) and [Link history](http://127.0.0.1:8000/intelligence#history). A successful search can yield zero new candidates. A page containing a candidate anchor still needs verification. To reconcile a goal change, compare exact source, destination, dates, publisher, restrictions and latest status. Verify the rendered page, editorial attribution and final destination separately before reporting an earned placement.

**Discovery log** distinguishes saved CRM placement attempts from other source checks and invitation checks. During a search cooldown, read the pass note for source activity and remaining constraints. The daily source allowance resets at midnight UTC, independently of the search cooldown. The [campaign initializer](autopilot/campaigns.py) adds `campaign_passes.placement_checks` on upgrade. Historical NULL values mean the attempt count was never recorded. Totals include known attempts only.

**Check one potential citation** using the reports in sequence.

1. In **Sources**, look for an exact source–target match to a current educational resource. A related reference on a third-party page is useful research context only. The verifier can queue up to 20 new pairs from the index per lookup under its regular limits. A related reference becomes a candidate only when the unrestricted href matches a verified independent Tier 1 or Tier 2 source exactly. Each hop still requires verification.
2. In **Link history**, inspect the most recent evidence and previous visible text. A new URL pair on a known domain can improve destination coverage without increasing the distinct site total. A newly added restriction changes the link's eligibility even if its URL stays the same.
3. In **Citation coverage**, inspect the destination's status and the separate independent, restricted, owned and directory classifications. Compare the direct and WordPress tables separately. An unresolved URL or unavailable source should remain unverified.
4. Open the public page and inspect the live anchor, attribution, rel tokens and redirects. Only an independent editorial attribution with a working unrestricted destination qualifies for the campaign objective. For a multi-hop chain, repeat this verification on each intervening domain.

**Destination rotation** starts with 14 public Pure pages. A completed local sitemap audit from the last seven days can extend the pool to 96. This includes the canonical https://getpurelabs.com/sitemap.xml used by `/suite grow` and `/suite audit`. Custom maps and JavaScript crawls are excluded. Only fetched, canonical, non-duplicate, indexable HTML pages with eligible research paths qualify. The allowed paths include the exact `/research-library/study-design` page alongside the documentation, tools and glossary guides. A missing audit falls back to the base pool. A short audit can reuse a page’s most recent check from the past seven days if the current sitemap still lists it. A newer failure or exclusion blocks reuse. The rotation count is the pool size, not the number of recent lookups. A search can return up to three new potential referring sites for each destination. The separate verifier must check their public links.

A search result, an email or a CRM stage alone earns no credit. **Pending** can mean a candidate still needs verification or a parent link. **Unavailable** covers failures such as private responses and redirects. **Unlinked** indicates the expected target was absent. **Restricted** includes `nofollow`, `ugc`, `sponsored` or relevant robots directives. The checks inspect fetched HTML. Verify attribution and editorial context manually before describing a site as an endorsement. This worker neither requests nor places links. Growth's publishing campaigns are separate.

### Educational publishing and distribution helpers

Run each command from the repository root with `./venv/bin/python -m` followed by the module and flags below. Initialize the dashboard first. Review the effects before running publication commands.

| Module and flags | Effect |
| --- | --- |
| `autopilot.distribution --links` | Enables Pure placement monitoring, checks saved placement URLs immediately and prints the latest IndexNow delivery summary and robots.txt access estimate. |
| `autopilot.research_shorts [directory]` | Renders the four silent 1080×1920, 24 fps editorial MP4s offline. Defaults to `data/research_shorts/`. Caption text and `.renders.json` accompany the files. |
| `autopilot.distribution --clips` | Renders to `data/processed_videos/`, reuses matching render receipts and registers Studio previews. Adding `--main` stages the clips on Android Main. Adding `--share N` with both flags opens a single numbered clip (1–4) for manual review. See Fleet for the separate `autopilot.tiktok` controls. |
| `autopilot.distribution --calendar` | Requires the first article to exist. Reconciles the approved series and records already published entries in the CRM as owned. Can schedule missing future entries outside the native calendar case below. |
| `autopilot.wp_calendar --confirm` | **Can publish immediately and schedule future posts.** Add `--first-already-published` to require the starter post. Neither mode is a dry run. |

The calendar is a finite set of four entries in `autopilot/editorial.py`. It accepts only `https://purelabsresearch.wordpress.com` with matching `WP_URL`, `WP_COM_TOKEN`, public visibility and posting rights. Manually verify newsletter emails are disabled, the byline is correct and the content is approved. The code checks the first post and source link signed out. It compares normalized text, links, identity, status and dates, and records claims before remote writes.

For the native starter URL ending in `/2026/12/21/trace-a-research-record/`, the remaining slots are December 27, 2026 and January 3 and 10, 2027 at 8 p.m. Toronto time. Missing native entries stop reconciliation. Other supported starter URLs use weekly offsets from the first post's UTC timestamp. Inspect WordPress after a timeout or mismatch. Keep the saved claims to prevent duplicate submissions. WordPress executes scheduled entries independently. No continuing weekly writer or private draft publisher is installed by these commands.

### Recover and extend Autopilot

`autopilot/engine.py` claims queued runs in ID order under `BEGIN IMMEDIATE` and an exclusive worker lock. Duplicate active requests of the same kind return HTTP 409. A busy audit can delay a run by up to five minutes. Standard crawls have a 1,200-second wait budget, extended by 5,000 seconds for the full sitemap scan. The worker stops only its own timed-out crawl.

A **Partial** run may still contain a usable audit or keyword results. Check messages even for **Complete** runs because providers can return a skip reason. For **Failed** or **Interrupted**, review saved progress, related queues and `data/dashboard-server.log` before starting another run. Startup recovery marks abandoned running jobs interrupted and retains queued jobs.

When adding a daily option, update `Schedule`, storage initialization, `options`, `schedule`, `active` and `tick` in the engine, plus the form and `extras` in `dashboard/autopilot.html`. Keep old plans opted out by default. Extend `autopilot/campaigns.py` for monitored URL pairs, `autopilot/referral_search.py` for search and publisher grouping, and `autopilot/earned.py` for classification. Cover the change in `test_autopilot.py`, `test_growth_schedule.py`, `test_campaigns.py` and the relevant feature tests, especially pause, restart, stale evidence and uncertain delivery cases.

## SEO Intelligence

Open [Domain Overview](http://127.0.0.1:8000/intelligence) for getpurelabs.com. This workspace brings together 54 reports and tools. Use the left navigation, or the report picker on a small screen. **Refresh** rereads local evidence. **Check backlinks** requests a due check within the campaign limits. Verify Proton VPN and confirm it in PureStudio before **Check backlinks** or **Run audit**. Neither action requests an editorial placement.

1. **Look up a domain, keyword or URL.** Press `/`, enter a term and press Return. Searches match the values in local report tables, including their preview limits. A bare public hostname also opens a domain profile from saved organic and paid positions, imported links and homepage audits. It strips a leading `www.` and distinguishes other hostnames. A dash denotes unavailable evidence. The domain lookup makes no live requests to the target or a data vendor.
2. **Compare and export.** Choose a report and table. Pick a field and a condition, then **Add filter**. Filters combine with AND. Use **Empty** to find absent values, or **At least** and **At most** for numeric thresholds. Click a chip to remove it. Sort a column and choose 10, 25, 50 or 100 rows per page. **Export CSV** and **Export JSON** cover matching rows across pages within that report’s returned sample. **Print / PDF** opens the browser’s print dialog for the current view. Keep private exports outside Git.
3. **Interpret a result.** Check the source, market, observation date, missing values and sample limits. Read **How to read these results** before comparing rates. See the [input checklist](SEO_CAPABILITY_MAP.md#input-checklist) and [capability map](SEO_CAPABILITY_MAP.md) for coverage and external dependencies.

### Report directory

| Report | What to do | How to read the result |
| --- | --- | --- |
| [Performance lab](http://localhost:8000/intelligence#lab) | [Run or import Lighthouse](PERFORMANCE_LAB.md) and analyze a saved public crawl. | Compare like profiles. GA4 is shown by channel, separately from URL-level evidence. |
| [Model comparison](http://localhost:8000/intelligence#model_panel) | Run five questions for each model and locale. | Up to four installed model versions and 16 locales. Simulations measure generated responses only. |
| [Source history](http://localhost:8000/intelligence#portfolio_watch) | Merge saved observations and inspect changed source evidence by channel. | Domain observations and page pairs are separate. No automatic link credit. |
| [Report inbox](http://localhost:8000/intelligence#inbox) | Read, download and optionally deliver new branded reports on the Mac. | Private folder and optional macOS notifications only. No email is sent. |
| [Web graph](http://localhost:8000/intelligence#open_graph) | Compare domains linking to a target and up to five peers in one [Common Crawl graph](https://www.commoncrawl.org/web-graphs). | Edges identify historical referring domains. Source page, editorial choice and current link attributes require separate checks. |
| [Provider indexes](http://localhost:8000/intelligence#provider_index) | Search, filter and compare dated Semrush or Ahrefs observations, Screaming Frog hyperlink exports and Wikipedia matches. | Imports and discoveries remain outside verified publisher totals. Licensed lookups require their own access and an explicit budget. |
| [Domain rankings](http://localhost:8000/intelligence#public_rank) | Compare dated [Majestic Million](https://majestic.com/reports/majestic-million/), Tranco file and experimental Common Crawl graph metrics by source. | Rank, referring IPs, subnets and centrality have distinct meanings. Missing ranks stay blank. |
| [Page archives](http://localhost:8000/intelligence#archive_index) | Inspect a Common Crawl URL or prefix, or a Wayback capture for a selected URL. | Results reflect the selected collection. Missing captures do not establish that a page never existed. |
| [AI markets](http://localhost:8000/intelligence#market_answers) | Schedule by locale, inspect dated changes and review source-specific evidence. | Local simulations, optional API results, reported aggregates and reviewed public responses have separate denominators. |
| [Reference index](http://localhost:8000/intelligence#references) | [Instructions](#data-connections-and-review) · Explore sources from saved exports. | A source may lack a known target. |
| [Link verification](http://localhost:8000/intelligence#verification) | [Instructions](#data-connections-and-review) · Check the selected public URLs. | Review the current source before crediting it. |
| [JavaScript rendering](http://localhost:8000/intelligence#render_delta) | [Instructions](#data-connections-and-review) · Compare HTML and rendered output. | Browser timings measure the local replay. |
| [Google history](http://localhost:8000/intelligence#paired_google) | [Instructions](#data-connections-and-review) · Transfer a Google snapshot from the paired owner tab. | Missing totals remain unmeasured. |
| [Local AI tests](http://localhost:8000/intelligence#local_answers) | [Instructions](#data-connections-and-review) · Run the fixed educational panel locally. | External answers require their own evidence. |
| [Activity history](http://localhost:8000/intelligence#journal) | [Instructions](#data-connections-and-review) · Review request outcomes. | A request can finish before its job. |
| [SEO tasks](http://127.0.0.1:8000/intelligence#tasks) | [Assign a recommendation](#seo-tasks) and record its due date. Review the evidence before closing it. | Changed or absent evidence prompts a review. Decisions stay local. |
| [Web index](http://127.0.0.1:8000/intelligence#web_index) | [Search saved crawls](#web-index) for a destination or possible mention. | Historical links and metadata help prioritize verification. They confer no campaign credit. |
| [Prompt Tracking](http://127.0.0.1:8000/intelligence#prompts) | [Set a review cadence](#prompt-tracking) and compare the latest answers on matching questions. | Only active, current observations contribute to rates. |
| [SEO experiments](http://127.0.0.1:8000/intelligence#experiments) | [Compare two sets of URLs](#seo-experiments) in a saved two-period Pages report. | Inspect control-adjusted differences and sensitivity to individual URLs. |
| [Report schedule](http://127.0.0.1:8000/intelligence#delivery) | [Choose branding and sections](#report-schedule) and generate a private HTML snapshot now or on a schedule. | Download from the local inventory. No messages or uploads occur. |
| [Page priorities](http://127.0.0.1:8000/intelligence#priorities) | Start in **Action Center**. Choose an educational URL and cross-check Signals, Weights, Quick wins and Decay. | Each score orders manual checks. A score is neither a ranking forecast nor a verified link count. |
| [Alerts & history](http://127.0.0.1:8000/intelligence#pulse) | [Capture a baseline](#action-center), then select a metric and capture mode. | Changes compare stored aggregates. New measurements require a new crawl, import or sync. |
| [Backlink Audit](http://127.0.0.1:8000/intelligence#backlink_audit) | Inspect referring domains, flags, reclaim candidates and restrictions. Select a publisher and **Save decision**. | A local label leaves exclusions, credits and search engines unchanged. |
| [Release comparison](http://127.0.0.1:8000/intelligence#release) | [Choose two saved crawls](#release-comparison), map their directories and inspect URL transitions. | Review changes on matched routes. An unobserved page needs more evidence. |
| [Social performance](http://127.0.0.1:8000/intelligence#social) | [Import daily activity](#social-and-map-imports). Select a source, platform, channel and week. | Compare complete weeks and posts measured on the same basis. |
| [Map Rank Tracker](http://127.0.0.1:8000/intelligence#maps) | [Load grid observations](#social-and-map-imports), choose a market, query and site, then select a square. | A dash means outside the measured depth. A dot means unmeasured. |
| [Backlink Gap](http://127.0.0.1:8000/intelligence#links) | Import an authorized UTF-8 CSV with at least `source,target`. Inspect skipped rows and duplicates. | Compare referring publishers across domains. Imported URL pairs are leads. The verified-site goal uses separate evidence. |
| [Invitations](http://127.0.0.1:8000/intelligence#publishers) | Read the invitation, check time, proposed lesson and comparison sites. Open the original source and verify the exact audience and terms. | The list is a queue for manual review. An invitation phrase alone cannot show that a supplier or AI-assisted material is eligible. |
| [Source index](http://127.0.0.1:8000/intelligence#sources) | Inspect the last seven days of successful source parses and other resources these pages cite. | The local index holds up to 1,200 sources and 64 targets per source. A newer successful parse replaces that source's previous sample. Repeated teaching examples can inform a brief. They never establish a citation chain to Pure. |
| [Link changes](http://127.0.0.1:8000/intelligence#history) | Compare the exact URL pair, latest and previous proof, restrictions and first missing date. | One absence is pending. Two successful HTML checks on distinct UTC dates after visible evidence can establish loss. The 30-day movement report covers direct external pairs, excluding known directories and owned sites. A pair can appear in several event categories on one day. |
| [Discovery log](http://127.0.0.1:8000/intelligence#activity) | Review search provider, country, empty results, source attempts, additional targets and invitation checks. The new_publishers field counts leads. | Count observed publisher decisions and verified sites separately from work performed. |
| [Technical quality](http://127.0.0.1:8000/intelligence#quality) | Run a fresh homepage audit. Check issues, language alternates, similarity groups and page records. | Older audits can lack measurements. Missing evidence never certifies an issue-free page. |
| [Position Tracking](http://127.0.0.1:8000/intelligence#rankings) | Combine local trackers with [rank CSVs](#rank-and-answer-imports) to inspect market-specific movement, features and landing-page overlap. | Use the same location, depth, device, source and query for comparisons. Topic groups and brief candidates are hypotheses. |
| [Google performance](http://127.0.0.1:8000/intelligence#analytics) | Configure [optional Google access](#first-party-measurement), sync explicitly and check source dates. | Search Console measures searches. GA4 measures site activity. Referrals from AI domains alone cannot demonstrate which public answer cited a page. |
| [Citation coverage](http://127.0.0.1:8000/intelligence#coverage) | Find educational pages without a verified independent citation, and check previously observed links for changes. | A confirmed loss requires prior evidence and successful absence checks on two UTC dates. A timeout is inconclusive. Check the destination status and attribution before counting a placement. |
| [Crawl changes](http://127.0.0.1:8000/intelligence#comparison) | Compare metadata between completed homepage audits with matching settings. | Separate new, resolved and persistent issues from pages without comparable evidence. Inspect a duplicate group before editing titles. |
| [Search share](http://127.0.0.1:8000/intelligence#share) | Check the position counts for a topic, device, country and engine. | Each complete saved search contributes ten organic positions. A change requires matching searches. The sample cannot measure traffic or AI answers. |
| [Site structure](http://127.0.0.1:8000/intelligence#graph) | Select **Run audit**, wait for completion in [Site Audit](#site-audit) and refresh. | Review broken destinations, redirects, weak internal paths and possible orphans. Check crawl coverage before treating an isolated page as unreachable. |
| [Keyword Overview](http://127.0.0.1:8000/intelligence#keywords) | Collect trackers and reports in [Growth](#growth), then refresh. | Review URL switches and competitors alongside existing titles and headings. Only complete top tens qualify for the gap comparison. |
| [Search Console](http://127.0.0.1:8000/intelligence#console) | Optionally import an authorized getpurelabs.com CSV with `Top pages` or `Top queries` plus `Clicks,Impressions,CTR,Position`. | Import replaces the selected dimension. Compare two periods in one export. Adding page and query totals double counts traffic. |
| [AI citations](http://127.0.0.1:8000/intelligence#ai) | Record a public answer you reviewed, including its complete source list. A name mention and a citation are separate observations within the same answer. | The latest 1,000 distinct answers form the sample. Without observations, visibility is unmeasured. Search results do not establish AI citations. |
| [Content briefs](http://127.0.0.1:8000/intelligence#briefs) | Review exercises, evidence and existing pages related to the other reports. | Check source quality, overlap and internal link suggestions before drafting. Briefs stay local. |
| [Projects](http://127.0.0.1:8000/intelligence#portfolio) | Compare exact homepage hosts from audits, the active plan and trackers. Inspect latest attempt status alongside latest completed audit. | Up to 100 properties, 30 recent attempts per host and a 100,000-page budget across runs. Issue changes require shared pages and identical crawl settings. Tracking a property establishes no ownership. |
| [Keyword Gap & Ads](http://127.0.0.1:8000/intelligence#competitive) | [Load comparison data](#domain-and-traffic-imports), choose a market and date and compare up to five hosts. Review landing pages and paid headlines separately. | Presence counts measured queries with a result. A dated change needs identical domain and keyword coverage. Search spend and visits require independent data. |
| [Traffic & Market](http://127.0.0.1:8000/intelligence#traffic) | Compare monthly visits across imported channels, domain leaders and changes. | Sample share requires a complete domain by channel grid with two or more sites. Use the same source, country and device. |
| [Traffic forecast](http://127.0.0.1:8000/intelligence#forecast) | Review click scenarios using Search Console CSV or cached Google rows. Inspect the comparison group and current impressions. | The calculation changes CTR at fixed impressions. Ranking changes are assumptions. Never sum alternative scenarios, pages, queries or sources. |
| [Keyword Magic](http://127.0.0.1:8000/intelligence#magic) | [Filter local keywords](#keyword-and-writing-workflow) by match type, country, questions, intent and measured demand. Review related groups, overlap and page roles. | An absent heading match warrants checking content. Exported volume, CPC and difficulty retain their source. Unmeasured values stay empty. |
| [Writing Assistant](http://127.0.0.1:8000/intelligence#writing) | Review plain text or Markdown with target phrases and an audience. | Local checks examine wording, structure and related audited pages. The draft remains unsaved. Originality and live link status require other evidence. |
| [Backlink Analytics](http://127.0.0.1:8000/intelligence#explorer) | Inspect referring domains, repeat patterns, anchor labels, destinations, restrictions, changes and WordPress separately. | Fresh unrestricted external pairs are grouped by publisher. Attribution checks look for Pure Labs or getpurelabs.com in the anchor. Verify editorial context and the campaign baseline before claiming a new publisher. |
| [Publisher register](http://127.0.0.1:8000/intelligence#register) | [Log decisions](#publisher-decisions), inspect commitments and check for overdue work. | Every saved event permanently excludes the publisher and recorded parent from suggestions. An acceptance alone earns no backlink credit. |
| [Custom extraction](http://127.0.0.1:8000/intelligence#extraction) | [Save CSS and text checks](#custom-checks-and-crawler-logs), run a new Pure homepage audit and review flagged pages first. | Compare matching rule revisions and scope. Skipped checks stay unknown. The one-time extractors in Site Audit remain separate. |
| [Log file analysis](http://127.0.0.1:8000/intelligence#logs) | Import a single-site combined access log to inspect request counts, HTTP errors, redirects and crawler names. | User-agent strings are self-reported. A request alone cannot show indexing, human readership or an AI citation. |
| [AI Share of Voice](http://127.0.0.1:8000/intelligence#voice) | Examine latest reviewed answers by exact prompt and provider, citation gaps, source changes and provider overlap. | Each sourced answer divides one vote across distinct hosts. Citation rate uses all latest answers. Same-day provider comparisons use Toronto dates. |
| [AI Brand Performance](http://127.0.0.1:8000/intelligence#perception) | [Import reviewed brand panels](#brand-performance-panels), then compare voice, sentiment, topic, intent and unbranded sources. | Voice here uses mentions. Reviewers assign sentiment and drivers. These describe the recorded answers only. |

### Action Center

**Page priorities** joins exact educational URLs from the available local report previews. Begin with the four suggested actions, then use the queue and its supporting tables. The [scoring rules](seo_engine/opportunity_engine.py) allow one contribution per family across availability, click loss, search opportunity, on-page issues, internal paths, crawler errors, reference gaps and exposure. The total is capped at 100. Medium begins at 18 and high at 40. Investigate availability first. The tables cover up to 500 URLs and the counts cover eligible input previews.

For search demand, import a Search Console **Top pages** file or sync Google. The later known period end takes priority, with Google preferred otherwise. Click-loss analysis requires adjacent equal-length periods. Demand and click-through changes explain the arithmetic of the difference. Check query mix and seasonality before attributing a cause. A peer CTR scenario can overlap a decline. Verify the referring page and attribution before crediting any link.

**Alerts & history** stores selected numeric aggregates and period end dates from saved reports. Choose **Save snapshot** to establish a manual baseline. For daily captures, enable **Capture once a day while PureStudio is running** and choose **Save settings**. Daily capture starts disabled. It uses Toronto dates, skips missed days and keeps up to 366 daily and 120 manual snapshots. The chart considers the latest 60 captures in one mode and withholds the line across gaps. Each capture compares with its own mode. The API also returns daily comparisons for exact dates 7 and 28 days earlier when present.

The default count thresholds require both a 20% change and at least one unit. Only the absolute threshold applies from zero. Rates use a five-percentage-point cutoff. Changes to settings apply to future captures. The [history reader](seo_engine/pulse.py) withholds unsupported comparisons and keeps up to 500 alert rows from retained snapshots. Review the underlying sample even when counts match. Captures make no provider requests and send no notifications.

### SEO tasks

1. Pick a suggestion based on page priorities, crawl diagnostics, internal links, confirmed missing citations or a measured regression. Select **Open evidence** to review the source report. Assign a local owner label (1–60 characters), optionally choose a Toronto due date and use **Save task** with planned or active status. Assignments stay on this installation.
2. Compare saved and current evidence, then select **Show history** to review earlier decisions. If another tab changed the task, refresh and inspect the new version before retrying. A missing observation can mean the source report was partial. The queue holds 2,000 saved tasks and previews 500 suggestions and 500 recent events.
3. Move active work through **Review** before **Done**. Enter a short verification note to finish or a reason to dismiss. Keep notes within 240 characters and omit credentials, addresses and links. Reopen completed or dismissed tasks as planned or active. Closing a task leaves the source measurements and publisher credit unchanged.

### Web index

Open [Site Audit](#site-audit) for crawl coverage. The [local search](seo_engine/web_index.py) reads completed audits already on disk. A property audit can reveal outbound references. For incoming references you need saved crawls of the referring sites. Use only authorized sources.

- Start with the last 30 days. Set a UTC end date through today, a 1–3,650 day window and an optional source hostname. **Domain + subdomains** includes subdomains. **Exact host** limits matches to one host. **Exact page** takes a public HTTPS URL. **URL prefix** includes the path and its descendants. Select **Search web index** to apply the filters or **Restore default** to reset them.
- Inspect backlinks and possible mentions separately. A phrase up to 100 characters searches titles, descriptions, H1s and H2s independently of the destination match. The default looks for the target hostname and, for Pure, “Pure Labs”. Open the source to verify identity, attribution, final destination and restrictions.
- Link changes compare eligible pages in two successive completed crawls with matching seeds and rendering modes. An absent href alone cannot establish loss. Check exclusions and partial results. The scan covers up to 8,192 recent audits, 512 hosts, 60,000 pages, one million hrefs and 60,000 matching pairs. Each table previews 500 rows.

### Prompt Tracking

Choose a provider and cohort. Add an exact public question (5–400 characters) or the starter set. Set the interval to 1–90 Toronto calendar days. Up to 1,000 trackers share this installation. Re-saving an individual question updates its cohort and interval while preserving its pause state. Replaying the starter set leaves existing series alone. Use **Record evidence** to open the appropriate input panel.

- With both locale fields empty, record reviewed answers under [AI citations](#rank-and-answer-imports). With a location and language code, use [AI Brand Performance](#brand-performance-panels). Google AI Mode requires both. Keep provider, question and locale consistent. A due item prompts a manual review. No model request or automated search runs.
- Check the latest evidence even on paused or overdue rows. Rates include only current active readings. The reader considers up to 1,000 recent plain answers and 2,000 panels or 16 MiB. Compare matched observations across cadence windows or at 7- and 28-day offsets. Ties and changed segments are omitted. A changed answer source says nothing about whether a publisher changed its page.

### SEO experiments

Choose test and unchanged control pages before making a change. Preserve both URL lists separately. Use a change date at the boundary between adjacent equal windows. Import one [Search Console Pages comparison](#rank-and-answer-imports) or select the [cached Google sample](#first-party-measurement). Both groups use the same source and filters.

1. Supply 1–500 distinct exact public HTTPS page URLs per group. Use **Add to test** or **Add to control**, or paste one URL per line in each group. Keep aliases out of both groups. Select **Compare groups**. Check **Exclusions** and restore any missing evidence. A missing period for any assigned page withholds the result. The Google cache samples up to 500 current pages by impressions and may omit pages that disappeared.
2. Read each group's current value minus its previous value. Subtract the control change from the test change. For example, +3 and +1 clicks per page give +2 adjusted clicks per page. CTR pools clicks and impressions. Position weights pages by impressions. Zero impressions leave these two measures unknown.
3. With two or more pages per group, inspect the range after excluding each URL in turn. If it crosses zero, one page can change the direction of the result. This comparison cannot establish causation or statistical significance. It never deploys changes or saves the selected cohorts.

### Report schedule

The [local scheduler](seo_engine/report_schedule.py) has one plan for getpurelabs.com, initially off. It operates independently of [browser layouts](#report-builder) and daily history capture.

1. Set a plain brand name (up to 60 characters), title (up to 90), six-digit hex accent and 1–16 distinct sections. Omit links, addresses and markup. Use **Add section**, ↑ to move a section earlier, and × to remove it. Choose **Save and generate** to store the plan and create a manual copy, even with scheduling disabled.
2. For automatic copies, choose a Toronto time and daily, weekly or monthly frequency, then **Save settings**. Short months use the last day if needed. The spring clock gap shifts a skipped time forward one hour. The first occurrence wins when the clock repeats. The running dashboard checks roughly every minute and can catch up later the same day. Earlier dates are skipped.
3. Check the next due time and choose a copy from **Saved reports**. Select **Download HTML** and inspect the figures before sharing. Each self-contained snapshot contains display text and selected local aggregates, up to 512 KiB. Generation performs no live measurement or external delivery. The latest 60 scheduled and 30 manual reports are retained independently. A manual copy never consumes the scheduled slot. Choose **Off** and save to pause future runs.

### Release comparison

Use [Site Audit](#site-audit) to save two completed HTTPS crawls with the same JavaScript mode. The [comparison reader](site_auditor/release_review.py) accepts the apex, www, stage, staging, preview and test hosts under getpurelabs.com. It reads saved rows locally. The automatic comparison uses production homepage crawls and samples up to 250 rows per results table. For a full comparison, choose distinct baseline and candidate IDs, enter equivalent directories such as `/docs/` and `/guides/`, and choose **Compare pages**. Prefixes are literal public paths with a 240-character effective limit. Refresh restores the default.

Inspect redirect chains, preferred URLs, indexability and transitions for matched paths. A change to staging can require deliberate differences in indexing. Inconsistent settings or limited coverage suppress navigation and sitemap changes. A timing regression needs at least twice the prior response time and 500 ms of extra latency. Retest before attributing it to a release.

#### Check saved releases in a build

[Release check](site_auditor/release_check.py) reads two local completed crawls and emits one JSON decision. Run it against saved evidence in the same checkout as the dashboard. The example IDs below stand for the baseline and candidate IDs from **Release comparison**. The candidate's `/v2/` directory maps to the root of crawl 12.

```bash
./venv/bin/python -m site_auditor.release_check --baseline-id 12 --candidate-id 13 --candidate-prefix /v2/
```

Exit status 0 passes. Status 1 flags a policy failure. Status 2 means the arguments or the evidence were insufficient. Inspect `failures`, `coverage_warnings` and `metrics` before approving the candidate. By default any regression, high-priority candidate page or unmatched route fails the check. Set absolute page budgets with `--max-regressions`, `--max-high-pages` and `--max-unmatched`. Use `--baseline-prefix` to select a different baseline directory. Only use `--allow-incomplete` after inspecting scope differences, omitted rows and unmatched noindex results. Budgets still apply and a comparison without matched routes always fails.

### Social and map imports

Both reports accept authorized UTF-8 CSVs up to 2 MiB and 10,000 rows per import, with up to 50,000 observations per store. Use the exact fields below, completed UTC dates in YYYY-MM-DD format, bare public domains and non-sensitive labels. Identical rows are skipped. Conflicting observations cancel the batch. Neither report uses social credentials, sends messages or queries a map service.

**Social performance**

```csv
date,source,platform,domain,post_id,channel,impressions,engagements
```

Supply daily increments including zero-activity dates for each tracked post. Use an opaque, case-sensitive post ID and `organic` or `paid`. Blank impressions withhold rates. Compare one engagement definition per source. Each source and platform uses its latest date and preceding 13 days. Weekly totals need seven complete days per tracked post and changes require both weeks. The chart shows up to 15 profiles. Read Channels for additional rows.

**Map Rank Tracker**

```csv
date,source,market,query,domain,size,row,col,depth,position
```

Use square grids of size 1–15 with one-based row and column numbers and a search depth of 3–100. Enter a position within depth or `absent` for an observed result outside depth. Omit unmeasured cells. Start a new market label if the origin, spacing, size, device or language changes. Visibility is the fraction of all cells ranking in the top three, withheld on incomplete grids. Mean rank uses ranked cells. Changes require the latest two complete grids with equal size and depth. Positive movement means improvement. The [channel reports](seo_engine/channel_intel.py) preview up to 1,000 rows per table and 5,000 map cells without splitting a grid.

### Comparing provider reports

Open **Domain Overview → Provider reports**. Load a local, normalized CSV using the following header. Each row records one displayed metric. Use the date observed in Toronto and preserve the platform, project and sample scope. Include only public report links or links to reports in your own Semrush account. Never include credentials or sharing tokens.

```csv
observed,provider,project,scope,report,metric,value,unit,url
```

Use ISO dates, plain nonnegative decimal numbers, and one unit per metric from `count`, `%`, `position` and `score`. The optional URL cell may be blank. A provider's aggregate is a separate baseline. It cannot establish editorial attribution, verify a backlink or constitute a public answer observation. Avoid comparing measurements across changes to the crawler configuration, date window or keyword set. For repeat comparisons, keep the original rows and append new observations dated separately. Reloading the page clears this browser-only comparison. Save your CSV outside the repository.

### Offline report

Open the [portable dashboard](http://127.0.0.1:8000/intelligence/portable) or copy [portable.html](dashboard/portable.html) to a device with a JavaScript-capable browser. Open the HTML file directly and use **Add CSV** with the [provider report format](#comparing-provider-reports). The template ships empty. It needs no server once copied. A file viewer that blocks JavaScript cannot run the interactive charts.

- Add up to 40 files together, 4 MiB combined and 20,000 unique observations in the tab. Conflicting values or URLs for the same date and series cancel the batch. Reload restores the original embedded data.
- Use the latest date or choose another date. Filter by provider, project, scope and report. The cards recognize **Backlink Audit**, **Narrative Drivers**, **Perception**, **Site Audit**, **Audit errors**, **Position Tracking** and **Cannibalization** with matching metric names. Other readings remain available in **Data**.
- Select a metric for up to 100 readings with identical series dimensions. Search narrows the observation list and **Export view** across all its pages. Keep the original multi-date files. An export covers only the selected date. Report URLs and project identifiers can be private.
- To build a private prefilled copy outside Git, replace only the empty `seed` JSON array with a JSON list of CSV row objects whose nine values are strings. Escape every literal `<` in the serialized JSON as `\u003c` before embedding it. Never commit a populated template. The offline file has no synchronization or account access.

### Report builder

Open [Report builder](http://127.0.0.1:8000/intelligence#reports), choose **Executive overview**, **Backlink review**, **Search performance**, **Market visibility**, **Technical review** or **AI visibility**, then select **Apply preset**. Check or uncheck sections and click a numbered section to move it up one position. Writing Assistant stays outside this export.

Choose summaries, the first four available metrics or all numeric and Boolean metrics. Include 3, 5 or 10 example rows on supported reports if needed. Review the source dates and sample coverage. **Save** stores a layout in one of three browser slots. **Load** reapplies it to current results. **Clear** removes the selected layout. The report title and observations stay out of those slots.

Select **Print / PDF** for the browser print dialog or **Download HTML** for a standalone `purestudio-report.html` snapshot. Both use the current preview. Check publisher names, links and measurements before sharing a file.

#### Local batch exports

The [batch exporter](seo_engine/export_reports.py) works in a terminal without opening the dashboard. Choose report IDs with `--list`. Store the archive in a private directory outside the repo. The examples below create the folder for this user and write a new archive.

```bash
./venv/bin/python -m seo_engine.export_reports --list
mkdir -p -m 700 "$HOME/PureStudio-Reports"
./venv/bin/python -m seo_engine.export_reports --reports priorities,coverage,graph,analytics --limit 500 --output "$HOME/PureStudio-Reports/review-$(date +%Y%m%d-%H%M%S).zip"
```

Open `manifest.json` first. Check the creation time, measurement status, omissions and per-table limits before using the JSON and spreadsheet-safe CSVs. The supported range is 1–1,000 rows per preview table. The default is 500 and the uncompressed archive limit is 32 MiB. The exporter uses saved reports, including any limits already applied to their previews. Writing drafts stay out. Register, extraction, invitations, briefs, tasks, prompts, schedule and experiment readiness export aggregates only. Web index exports publisher and destination previews. The archive has private permissions and is unencrypted. Use a filesystem supporting hard links. Existing outputs are preserved. The command returns 0 for success, 1 for an export error and 2 for invalid arguments.

Neither terminal command starts a network job or installs a scheduler. Loading the suite can initialize its standard local stores on first use.

### Domain and traffic imports

The following UTF-8 CSV imports accept up to 10,000 rows and 2 MiB each. Save a private copy of each source file and check the receipt. Identical rows are idempotent. A conflict with existing evidence rejects the import. Each store allows 100,000 observations. The first 1,000 rows per table are available for review. Use consistent source labels and comparable measurement methods.

**Keyword Gap & Ads** accepts one best result for each domain, keyword and dated search. The last seven fields are optional.

```csv
date,keyword,engine,country,location,device,depth,channel,domain,position,url,source,volume,difficulty,cpc,currency,intent,headline
```

- Supply a date through today in UTC, the same query and search settings for every compared site, a two-letter country, a city or `National`, `desktop` or `mobile`, depth 1–100, `organic` or `paid` and a bare domain. Engines are `google`, `bing` and `duckduckgo`. Give the rank and matching public HTTPS URL, or `absent` and a blank URL for an observed absence. Omit failed observations. Two domains cannot occupy one measured rank in the same search.
- Supply nonnegative whole volume, difficulty from 0 to 100, a nonnegative CPC paired with a three-letter currency, and one of `informational`, `navigational`, `commercial` or `transactional` when known. The initial of each intent is also accepted. Only ranked paid rows can include ad headlines, up to 150 characters.
- The latest date per market drives the comparison. **Missing** means the focus site was absent and all observed rivals ranked. **Untapped** means only some ranked while the focus site was absent. **Weak** means all checked rivals outranked the focus site. **Unique** means all checked rivals were absent. An unpaired observation lacks a comparable focus or rival row. Series stop at a changed comparison group or 90 observed dates. Complete local top tens can provide additional organic positions without ad text or page URLs.

**Traffic & Market** accepts visits for completed UTC months. The last field is optional.

```csv
month,domain,country,device,channel,visits,source
```

Use `YYYY-MM`, a bare domain, two-letter country, `desktop`, `mobile` or `tablet`, a channel and a nonnegative whole visit count. Supported channels are `organic`, `paid`, `direct`, `referral`, `social`, `email`, `display` and `other`. Organic and paid mean search. Use mutually exclusive channels. Supply explicit zeros where measured. Missing cells withhold totals and shares. Growth requires consecutive months with identical coverage. A zero denominator leaves percentage growth unknown.

**Traffic forecast** needs at least 50 impressions and average position 1–20. Peer comparisons use at least three other qualifying rows with 300 impressions and 10 clicks combined in the same segment and position band. The higher-band scenario uses the next stronger band. Prior CTR requires an equal adjacent period, 50 impressions, five clicks, the same band and at most one position of movement. Positive whole-click differences are examples to review. The click change table separates the arithmetic effects of impressions and CTR.

### Vendor position files

In [Keyword Gap & Ads](http://127.0.0.1:8000/intelligence#competitive), open [Import a Semrush or Ahrefs organic export](dashboard/positions.js) for authorized single-domain files. Select the provider explicitly. Semrush requires `Keyword,Position,URL`. Ahrefs requires `Keyword,Current position,Current URL`. Headers are case-insensitive. Use UTF-8 with comma, tab or semicolon delimiters, up to 2 MiB and 10,000 rows. Remove sensitive columns first.

1. Set the actual domain, measurement date, two-letter country, location, device and search depth. The default engine is Google. Keep channels and markets separate. Check the export’s volume and difficulty definitions before mapping either field.
2. Choose **Preview positions** to inspect up to 20 normalized rows. If optional columns appear, select any desired mappings and preview again. Check the source, scope, kept positions and skipped counts. The [adapter](seo_engine/positions_adapter.py) keeps the best measured organic position per keyword. A missing or lost rank is skipped. Use the standard comparison CSV for explicit observed absences or paid positions.
3. Choose **Import reviewed positions** only after checking the preview. Confirmation validates the file again and applies the [competitive store](seo_engine/competitive.py) conflict checks. A successful preview alone saves nothing. Retain the source file for recovery. No vendor session or API is involved.

### Keyword and writing workflow

1. Enter up to five comma-separated seeds and choose **Explore**. Exact keeps seed words together in order, phrase allows reordered words, broad adds simple plural variants and related uses suggestion origins, shared words and a small English glossary. Include requires every listed phrase. Exclude removes matches to any listed phrase. Market and metric filters omit records without those measurements.
2. Review the intent source, market, date and coverage. **Use as seeds** moves selected saved words into the form. Lists are origin-specific browser data. Keep up to 50 lists with 10,000 terms total. Use **Export list CSV** before switching browser or clearing storage.
3. In **Writing Assistant**, provide an optional title of up to 200 characters, an optional description of up to 400 and up to 15 phrases of 80 characters each, separated by commas or lines. The first is primary. Select general readers, students or technical readers. Paste up to 50,000 characters and 2,500 lines with body prose. Use `#` for H1, `##` for H2 and `[source](https://example.org/report)` for an inline link.
4. Select **Analyze draft** or press **⌘/Ctrl + Return**. Review flagged lines and the first 100 body words for query coverage. English reading ease estimates need at least 50 words and three sentences. The live counter is approximate. Body analytics omit headings and code. The related-page list uses terms shared with audited teaching titles and headings. Check intent before adding a link. **Clear draft** removes current inputs and results. Keep your own copy before leaving the page. Draft text goes to the local process for analysis only.

### Publisher decisions

Check the independently connected Gmail account first, including Sent, replies and delivery failures. In **Log a publisher decision**, enter the public publisher domain, its parent domain if different and the outcome. Use `author due` for a commitment with an optional `YYYY-MM-DD` deadline. The report compares dates in Toronto and records event times in UTC. Confirm permanent exclusion only after verifying the parent.

- A publisher keeps its original parent. An identical latest event has no effect. Failed delivery, a reply, submission or acceptance keeps the group closed. A decline can only stay declined or become an opt-out. An opt-out is final. The report shows the latest status per parent, up to 2,000 rows, and the latest 500 events. Check the underlying commitment history before changing a status.
- [Parent aliases](autopilot/referral_search.py) cover known alternate brands such as Baruch and CUNY, Chemistry World and RSC, and Pharmacology Education and IUPHAR. The [campaign exclusions](autopilot/campaigns.py) also include Stanford, Leeds and CASP. Institutional guide tenants are screened conservatively. Verify uncatalogued relationships manually. Exclusion applies to new lead suggestions across search, saved leads, Invitations and Backlink Gap. It preserves public link evidence.
- The register sends no mail and does not import Gmail history or stop a separate SMTP sequence. Check the [mail rules](#mail-consent-and-replies) and independently manage any existing CRM suppression. Never infer delivery, acceptance or a new link from a manual status alone.

### Custom checks and crawler logs

Select **Configure custom checks** → **Add rule**. Choose up to 12 uniquely named checks. Names allow 50 characters and expressions allow 160. **Must include** flags missing text. **Must exclude** flags present text. Text matching ignores case and normalizes spaces. A CSS selector such as `main h1`, `.summary` or `img[alt]` accepts up to two simple components. Choose text or one allowed attribute from `alt`, `title`, `lang`, `role`, `aria-label`, `datetime`, `itemprop` and `rel`.

Select **Save checks** and run a new HTTPS homepage audit of getpurelabs.com. An interrupted audit resumes with its original rules. Removing every rule and saving disables future captures. A CSS check counts nonempty values, showing up to three samples and 180 combined characters. Scripts, forms and explicitly hidden markup are excluded. CSS visibility from external stylesheets remains unknown. Oversized pages, more than 100 selected elements and missing evidence can skip checks. Changes compare matching completed runs on shared URLs, using state, count and preview. Both result tables show up to 500 rows.

For **Log file analysis**, use a private, authorized combined-format log for getpurelabs.com alone. Confirm replacement before importing up to 10,000 lines and 2 MiB. The parser accepts GET and HEAD requests on known public pages, site files and qualifying paths from a recent sitemap audit. Hostless lines assume this site. Query parameters, client addresses, referrers and raw lines are omitted from the stored aggregates. Review the skipped count. Successful imports replace the previous sample. Reports count requests by UTC day, public path, status and claimed agent. Use a separate source to verify agent identity.

### Brand performance panels

Import up to 10,000 rows in a 2 MiB UTF-8 CSV. Each answer needs one row for getpurelabs.com and optionally up to nine distinct rivals. Group evidence by the public answer URL. Repeat all shared answer metadata and the complete cited URL list across its rows. Duplicate panels have no effect. A change to a stored panel rejects the file.

```csv
observed_at,provider,location,language,prompt,segment,topic,intent,answer_url,brand,mentioned,sentiment,position,drivers,cited_urls,confirmed
```

Use an ISO timestamp with offset, the provider matching the public share link, location, a language code such as `en-US`, a public prompt of 5–400 characters, `branded` or `unbranded`, short topic and intent labels, and each brand’s bare domain. The [AI citations](#rank-and-answer-imports) providers are supported here, plus Google AI Mode public share URLs. Set `confirmed` to `true` after review. For `mentioned=false` leave sentiment, position and drivers blank. For `true` use `favorable`, `general`, `negative` or `mixed`. Optional mention order is 1–100 and unique within an answer. Separate up to 12 driver labels or 40 public citation URLs with `|`.

Filter by provider, location, language, Toronto week starting Monday and rivals. A selected competitor group requires every selected brand to have an observation for the answer, including measured absences. Voice divides each brand’s mentions by all tracked mentions. Review the brand sample before comparing weeks. The report reads up to 2,000 latest panels or 16 MiB before filtering and previews 250 rows per table. It has a separate store from AI citations. No model run occurs during import or filtering.

### Rank and answer imports

Use authorized observations only. Import UTF-8 CSV as decoded text, with headers, using the relevant report or a [local JSON endpoint](#http-reference). Keep original exports as private evidence outside the repository. Use the header rows below as templates.

**Rankings** accepts up to 10,000 rows and 2 MiB per file.

```csv
date,keyword,engine,country,location,device,depth,position,url,features,competitor_url,competitor_position
```

- Supply a non-future ISO date (`YYYY-MM-DD`), query, `google`, `bing` or `duckduckgo`, two-letter country, location, `desktop` or `mobile`, and a search depth of 1–100. A rank within depth requires its public HTTPS getpurelabs.com result URL. Use `absent` with an empty URL only for a completed search without that result. Leave out failed observations.
- The last three columns are optional. Separate up to 12 feature labels with `|`. Supply a competitor URL with its own distinct measured position or leave both empty. Keep private paths, query strings and credentials out of URLs.
- One observation is keyed by keyword, engine, country, location, device, depth and day. Exact repeats add no history. A conflicting row rejects the batch. Capacity is 5,000 series and 500,000 observations. Reports keep imported observations and native trackers distinct. Seven-day and thirty-day changes require observations on the exact dates. Volatility uses up to 32 observations with adjacent calendar dates and two visible positions. Search Console average position is a separate metric.

**AI citations** supports single answers and reviewed CSV observations.

```csv
provider,prompt,answer_url,cited_urls,mentioned,confirmed,observed_at
```

Use one public answer per row, up to 1,000 rows and 2 MiB per file. Identical answer URLs retain their original timestamp. Conflicting evidence rejects the batch. Match the provider and answer URL. Supply the complete source list separated by `|`, or an empty field when the answer has no links. Use `true` or `false` for an actual brand mention and `true` for review confirmation. Include a timezone in the ISO 8601 observation timestamp. Quote fields containing commas. Review `prompt_queue` for the five standard prompts still due per provider today in Toronto. The `answer_changes` table compares consecutive answers to the same prompt on the same provider, skipping tied timestamps. Compare brand mentions, direct sources and WordPress sources separately. A search result, a generated prompt and a GA4 session contribute no AI citation evidence. No prompt is automatically sent to a model.

### First-party measurement

The [Analytics report](http://127.0.0.1:8000/intelligence#analytics) is optional. Dashboard reads use cached data. The manual sync contacts only configured Google services and uses their quota. Use the offline Search Console CSV workflow to avoid API calls.

1. Use an existing authorized Google service account with read access to the intended property and the corresponding API enabled. Save its JSON file outside the checkout, owned by the user running PureStudio, with mode `600`. Use a regular file no larger than 64 KiB. Symlinks are refused.
2. Set `PURE_ANALYTICS_CREDENTIALS` to its absolute file path in the local private `.env` or the server environment. For Search Console set `PURE_GSC_PROPERTY` to `sc-domain:getpurelabs.com` or `https://getpurelabs.com/`. For GA4 set `PURE_GA4_PROPERTY_ID` to the numeric property ID. Omit a property to skip that service. This separate configuration uses read-only scopes. Never paste a private key into an import or command.
3. Confirm the network and VPN. Request one sync, then inspect `synced`, `failed` and `message`. A partial success updates only the successful source. Prior data for failed sources remains stored. Check property and observation dates before interpreting the comparison.
4. The report compares two adjacent 28-day windows. The latest ends four days before today in Pacific time. GA4 uses property-local dates. Review the returned coverage notes. Page, query and referral rows can be truncated. A domain referral is evidence of a source session only.

### Data connections and review

#### Google history

Pair [Admin Studio](https://getpurelabs.com/admin-studio.html) with [SEO Intelligence](http://localhost:8000/intelligence). In the paired administrator tab enter `/suite performance`, refresh from Google, then choose **Save to paired Mac**. The local history is separate from CSV imports and the optional service account. A report contains two adjacent 28-day windows through four days before today's Pacific date. The Mac rejects older ranges, other properties, unexpected fields and invalid measurements. Refresh if you cross Pacific midnight. Missing prior observations leave change unmeasured.

The optional daily checkbox refreshes and saves after 24 hours while the private report remains open. Save once for an immediate baseline. Closing the report or breaking the pairing ends automatic transfers. Browser suspension can delay a timer. The signed-in administrator and Mac exchange limited page, query and channel samples plus totals through the session's private port. The response is a receipt. Credentials remain on the server. A repeated identical payload adds no row. Google limits each detail query to a sample here and the connector removes sensitive or unrecognized rows, so the property total can be larger. GA4 covers consenting visits on this site.

#### External references and one-time checks

1. In [Reference index](http://localhost:8000/intelligence#references) set the property. Choose a file from a source you can use or paste its header and data rows. For [Search Console Links](https://support.google.com/webmasters/answer/9049606) select **Search Console**. A source-only export can use `Latest links,Discovered` or `More sample links`. Leave the destination unknown until observed. For a [Bing Backlinks](https://www.bing.com/webmasters/backlinks?siteUrl=https://getpurelabs.com) Pages export use `Source URL,Anchor text,Target URL`. The generic format uses `source,target` plus optional `anchor,rel,observed`. Use HTTPS and public URLs.
2. Import up to 256 MiB and one million data rows per file, UTF-8 or UTF-16 with BOM. Review skipped rows, the provider and dates. Repeated source and destination pairs are merged. Hosts and publisher families are estimates. Search the stored corpus by exact target, host, property, URL prefix, words, provider or observation dates. Dates refer to reported observations. Browse in groups of 100. Full-text search uses SQLite FTS5 when available.
3. To check selected independent references for getpurelabs.com, enable the placement plan and confirm Proton VPN on the Mac. Expand **Verify selected public sources**, inspect the public addresses and select up to 50. Choose **Queue selected sources**. Filters in the table below do not select rows in this separate checklist. Imported links, historical losses, owned resources, directory listings and source-only entries carry no editorial credit.
4. The worker checks at most one approved source per pass inside its existing budget. Pending selections expire after seven days. History lasts up to 90 days. Results distinguish an observed target that needs review, a restricted link, unavailable evidence and a page with no matching evidence. The renderer blocks scripts and external assets. HTML fallback has weaker evidence. Check the current public page and attribution independently before treating a mention as editorial. If the source is down, its link status remains uncertain.

#### Measuring AI answers

In [AI citations](http://localhost:8000/intelligence#ai), open **Import Bing AI citations**. Select inclusive dates and supply UTF-8 CSV from [Bing AI Performance](https://www.bing.com/webmasters/help/?topicid=9f8e7d6c) with `Date,Citations` or `Page,Citations` and optional `Date`. Use YYYY-MM-DD, complete past days and up to 10,000 rows or 2 MiB. A site series needs one observed count per day. Do not enter zero for an absent day. A repeated window and format replaces that sample. The last 90 uploads are retained. The importer cannot authenticate a pasted export. Compare site totals separately from page samples, reviewed answer URLs and earned links.

[Local AI tests](http://localhost:8000/intelligence#local_answers) offer a separate experiment. Find installed models and select an existing local Ollama GGUF model. Save the selection before running. The model server must support the local-only suffix and be listening on 127.0.0.1 port 11434. The panel pins the installed model digest. A change requires reselecting it. No remote model or automatic download is used. Choose the daily checkbox for one panel per Toronto day while the worker runs. A failed panel permits one manual retry. Results retain literal mention matches and eligible URLs without retaining the full answer. A model can invent a URL. Confirm it independently. The results cannot measure what Copilot, ChatGPT or another external service shows users.

#### Comparing changes

- [JavaScript rendering](http://localhost:8000/intelligence#render_delta) requires a fresh JavaScript-enabled homepage audit. Compare title, canonical and visible document differences. Review added and removed links. Timing marks come from a browser replay, so they cannot establish real visitor performance. The bounded scan counts open shadow roots. Closed roots remain inaccessible. Older runs without stored evidence stay unmeasured.
- [SEO experiments](http://localhost:8000/intelligence#experiments) accepts **Daily observations CSV** with `Date,Page,Clicks,Impressions`. Choose two disjoint groups of URLs before the intervention, its first day and 4–52 whole weeks on either side. Supply an observation for every page and date, including observed zeroes. One valid import replaces the prior daily study. Compare changes per page per day. Review pre-existing trends, the pre-period placebo and sensitivity to individual pages and boundary weeks. When support permits, 12 or more weeks per side enable approximate Newey–West intervals for serial dependence. Confounding and overlapping changes remain possible.
- [Activity history](http://localhost:8000/intelligence#journal) covers local Intelligence POSTs. It stores the registered operation, UTC completion time, HTTP code and elapsed milliseconds. Read-only commands appear because they use POST. A 200 may acknowledge queued work. Check the underlying job for completion. Up to 10,000 requests or 90 days remain, with a 500-row preview. A storage error is logged without blocking the workflow. The local log is editable by the machine owner and does not establish an actor's identity.

### Control from Admin Studio

1. Use the same desktop browser on the Mac for both tabs. In [Admin Studio](https://getpurelabs.com/admin-studio.html), use an authorized administrator account without impersonation. Finish active work, remove attachments and enter `/suite connect`.
2. On the local page select **Connect Admin Studio** and choose **Allow this session** after reviewing the scope. **Cancel** leaves the tabs disconnected. Keep both tabs open. Use `/suite status` for the campaign and `/suite analyze` for a combined summary. Long replies can stop at a report boundary. Use the grouped commands below for more detail.
3. For public network checks, verify Proton VPN and confirm it in the local sidebar. `/suite audit` requests a homepage and sitemap crawl of up to 500 URLs at depth 6. `/suite discover` requests a due check on the enabled plan. `/suite grow` requests both. The existing five-minute interval, daily budgets and search cooldown still apply. Inspect [Autopilot](http://127.0.0.1:8000/autopilot#citations) and [Site Audit](http://127.0.0.1:8000/audit) for results.
4. Enter `/suite disconnect` or select **Disconnect Admin Studio** to end the session. Work already accepted can finish. The [command list](SEO_CAPABILITY_MAP.md#admin-studio-commands) contains all supported actions. The bridge has no command to send mail, publish pages, purchase links or execute arbitrary code.

| Paired command | Summaries included |
| --- | --- |
| `/suite links` | Backlink Gap, Citation coverage, Link changes, Source index, Backlink Analytics, Backlink Audit, Web index, Reference index and Link verification |
| `/suite graph` | Site structure, Crawl changes, Technical quality, Custom extraction, Projects, log analysis, Release comparison and JavaScript rendering |
| `/suite keywords` | Keyword Overview, Search share, Position Tracking, Keyword Gap & Ads, keyword exploration and a blank writing prompt |
| `/suite console` | Search Console, cached Google performance, click scenarios, monthly traffic, social, maps, report history, scheduled report counts, experiment readiness and Google history |
| `/suite ai` | AI citations, AI Share of Voice, brand performance and prompt tracking |
| `/suite briefs` | Content briefs, page priorities and task counts |
| `/suite leads` | Unverified leads, invitations, discovery activity and publisher decisions |

The matching Admin Studio client supports all 54 report keys and report titles. Enter `/suite reports` to list the commands supported by the paired session. For example, `/suite prompts`, `/suite Web index` and `/suite SEO tasks` read local summaries. A previous client or dashboard may need a reload and fresh pairing. Imported rows, contact details, drafts and raw logs stay local. The Writing Assistant summary starts empty for each review.

## Growth

Use **Growth** for search reports, technical crawls, editorial work, publisher records and search notifications. Open `/growth#seo`, `/growth#audit`, `/growth#outreach` or `/growth#indexing`. **Refresh** updates rankings, the selected crawl, publisher records or the notification queue. The dashboard also refreshes while visible, normally every 15 seconds or every 5 seconds on Audit. **Refresh** does not start a new paid search, crawl or publication.

The buttons below the main forms open focused sections of the longer tools. For every control on one page, open [SEO & Traffic](http://127.0.0.1:8000/seo) or [Site Audit](http://127.0.0.1:8000/audit). A link such as `/growth?keyword=recordkeeping&domain=example.org#seo` preselects a term and domain and loads saved keyword results. The search term in Growth, the advanced report keyword and the article topic are separate fields. **Draft & publish** preloads an empty topic from Growth. Check it before generating.

### SEO reports and daily monitoring

1. Enter a **Keyword** of up to 140 characters, choose an engine, US or Canada, and desktop or mobile. **Load saved** uses local results for the selected query. **Find keywords** requests live results. Select **Use** on an idea to replace the search term, then run a new search or track it.
2. For a free search select DuckDuckGo or Bing, connect Proton VPN and confirm it in the sidebar. Both modes include Google Autocomplete and related questions when readable, plus up to ten organic results from the selected engine. Device selection approximates the browser type. Suggestions without readable organic results preserve any older cached report. Check the status note and timestamp.
3. **Google · DataForSEO** uses credits. The live keyword report requests an overview, up to 50 suggestions and ten organic results. It can include volume, difficulty, cost per click and intent. For free-only operation leave DataForSEO unselected and check for active paid trackers before adding any credentials.
4. Enter the target domain under **Domain overview**. **Track keyword** saves a schedule for that domain, term, market, device and engine. Re-adding the same combination reactivates its record. **Stop** deactivates it, clears its stored VPN confirmation and preserves history.

The tracker worker claims one eligible tracker per pass, then waits 30 seconds. Each tracker gets one attempt per UTC day. Free checks require stored VPN confirmation. Paid trackers can begin charging once credentials are present and request the top 100. A match includes subdomains. No position in a complete free report means outside the top ten. Empty results or an incomplete free list with no match give an unknown rank. Check **Last check** for errors even if an older position remains visible.

**Visibility & rank trends** uses up to 1,000 history rows. Its aggregate is the share of recorded checks in positions 1–10 by UTC day over the latest 30 dates, including checks for other domains. Unavailable checks contribute no observation. Choose one tracker to see measured positions. A positive change is a move toward position one.

| Control | Inputs and interpretation |
|---|---|
| **Check authority** / **Saved domain** | Open PageRank uses one live domain lookup or a cached result. Read the 0–10 score, global rank, weighted referring domains, as-of date and estimated versus reported history. A missing domain means no coverage. The lookup cannot enroll a site or identify individual citations. |
| **Check backlinks** | The paid Growth view requests five DataForSEO reports covering summary, referring domains, anchors, top pages and up to 100 individual backlinks. Switch tables to inspect source, target, anchor, follow status, provider ranks and first-seen date. The advanced Domain & Backlink Explorer requests the summary and three aggregate tables by default. |
| **Competitors & optimization** / **Ranking history & paid searches** | Both open `/seo#intel` with Keyword Magic, Domain & Backlink Explorer, Keyword Gap, Link Intersect, Daily Rank Tracker and On-Page Content Optimizer. Select the exact report before running it. |
| **Keyword Gap** / **Link Intersect** | Enter the site and 1–3 distinct competing domains. Live queries use DataForSEO. Gap requests up to 100 keywords per competitor in the selected market. Intersect looks for up to 100 referring domains shared by competitors and missing from the target. A result is a research lead. |
| **On-Page Content Optimizer** | Paste Markdown, HTML or text, or copy the current draft. Choose the matching keyword, engine, market and device. **Measure ranking pages** fetches up to ten pages from saved Keyword Magic URLs or an approved paid search. This requires VPN confirmation even with saved URLs. **Compare offline** uses cached measurements or shows only the draft. Review readable-page count, median word count and H1–H6 counts, H1–H3 examples, up to 30 shared English words or pairs and individual fetch outcomes. Draft comparison runs locally. |

### Topic, domain and bulk research

These live tools make external requests. Use public pages and nonsensitive search terms. The VPN switch records an operator assertion. Public search results can be incomplete or unavailable.

| Location | Procedure and limits |
|---|---|
| **Draft & publish → Topic research** | Enter a topic and optionally a public HTTPS sitemap. Keep the minimum and maximum delay between 3 and 7 seconds. **Run research** saves suggestions, questions and sitemap URLs by keyword. A sitemap index can lead to five further same-host map reads. HTTP 429 ends that research pass. **Load saved results** returns up to 500 rows. Clicking a suggestion or question changes the topic. |
| **Bulk research → Search footprints** | Enter up to ten queries of 1–300 characters, one per line. **Collect URLs** saves distinct HTTPS candidates, by default up to 20 per query. **Saved targets** displays up to 500 records. The optional proxy setting is `HARVEST_PROXY`. Candidates carry no permission to contact or submit. |
| **Bulk research → Run checks** | Supply up to 30 nonempty lines. Keyword expansion uses depth 0–3, 1–100 results and at most 30 queries including seeds. The links tool follows up to five redirects and can check an expected destination and exact anchor on a final 200 response, including link attributes. RDAP checks registrable names with registry information. Verify any availability result with a registrar. |
| **Domains & tiered campaigns → Bulk status check** | **Check URLs** tests up to 30 public HTTPS URLs for status. The optional `CHECK_PROXIES` list tests only the first URL through each of 1–10 configured proxies. Use the separate bulk links tool for redirect chains. |
| **Domains & tiered campaigns → Domain research** | Provide the article topic, up to 120 characters, and result limit of 1–30, default 8. **Find opportunities** searches for guest-post and resource-submission candidates, applying the limit per category. **Check links** inspects outbound HTTPS URLs on a specified public HTTPS page. Supply its final URL. A 404 or 410 is flagged as broken. Unresolved .com and .net names may get a registry check. The saved list shows up to 300 rows. |

### Draft, review, export and publish

1. Open **Draft & publish**. Choose Automatic, an installed Ollama model or Offline template. **Generate draft** inserts a local draft. A topic variant such as `{compare|review}` is chosen at generation. Up to four saved questions for the resulting keyword inform the draft. A model failure can leave a template or partial expansion. Check the **source**, body and Activity log.
2. Select a **Saved draft**. Review the title and meta description, each editable up to 200 characters, and Markdown body up to 100,000. The generator appends a Pure catalog link to ordinary drafts and primary campaign articles. Review every claim, link and disclosure. **Save changes** persists the local copy. Changing drafts, generating another or exporting can also save pending edits.
3. **Export Markdown** downloads front matter with the description, title and body. **Export HTML** renders CommonMark with tables, escaped title and metadata, and raw HTML disabled. Both use `purelabs-<id>` filenames. Exporting leaves the draft unpublished.
4. For an authorized public post only, select one destination and resolve missing settings. An optional anchor requires both text and an HTTPS target. It replaces each `{{anchor}}` marker or appends a link in the outgoing copy. The saved draft remains unchanged by this substitution.
5. Check any optional verification and IndexNow choices. **Publish article** saves first and asks for public publication with VPN confirmation. Inspect the returned URL, open it and verify the rendered content and access. **Activity · UTC** displays the latest 100 SEO events.

| Destination | Connection and result |
|---|---|
| WordPress | Set `WP_URL` to the HTTPS site base. A hosted `*.wordpress.com` blog uses `WP_COM_TOKEN` with the WordPress.com API. Self-hosted REST uses `WP_USER` and `WP_APP_PASSWORD` under `/wp-json/wp/v2`. Sends the meta description as excerpt. |
| WordPress XML-RPC | Separate adapter using the site, username and application password. Calls `wp.newPost` for blog ID 1 at `/xmlrpc.php` and constructs a URL from the numeric post ID. |
| Ghost Admin | `GHOST_URL` and `GHOST_ADMIN_KEY` authorize HTML publishing through the Admin posts endpoint. |
| Blogger / Telegraph | Blogger uses `BLOGGER_ID` and `BLOGGER_TOKEN`. Telegraph uses `TELEGRAPH_TOKEN` and converts HTML to supported content nodes. Review final formatting. |
| Medium | Select an authorized, signed-in desktop browser profile. Playwright checks the story body and expects a link beginning with `https://getpurelabs.com`. A secondary summary containing only an external parent link can fail this check. Inspect the open editor and account before retrying. |
| Webhook | Use a trusted HTTPS `WEBHOOK_URL`, optionally with bearer `WEBHOOK_TOKEN`. It receives JSON fields `title`, `html`, `markdown` and `status` set to `published`. The receiver must return the publication URL in `url` or `link`. |

**Recovery.** A saved receipt prevents another publication of the same draft to the same adapter, even if the configured site changes. Local edits do not update an existing remote article. A timeout or invalid return URL can leave a public post without a local receipt. Check the destination first. Mailbox or indexing failures after success leave the publication intact.

**Verification inbox** opens the catch-all controls. **Check inbox** reads up to the latest 30 unread messages under 1 MB in read-only IMAP mode, matching the exact recipient and configured `IMAP_TARGET_DOMAIN`. Only open links for an expected action. **Verify matching confirmation** makes a real external request when a single eligible link is found. The optional after-publish check also requests a matching link. Ambiguous matches require review.

### Publishing campaigns

The **Two-tier campaigns** panel manages publisher actions on authorized destinations. Autopilot’s three-tier link evidence is a separate measurement system. Publishing to two accounts you control does not earn a third-party endorsement.

- **Manual plan.** Enter the topic and model above the panel, then select 1–4 primary and 1–4 supporting destinations. The manual picker offers Medium, Blogger, Telegraph and WordPress. **Create plan** assigns supporting entries to primary entries in rotation. **Generate ready drafts** creates eligible articles. **Review** opens each draft in the editor. **Publish ready drafts** applies to every ready, unpublished entry. Verify the receipts before generating and reviewing the summaries, which depend on live parent URLs. Each primary draft must retain `content_generator.HOME` (hard-coded to `https://getpurelabs.com`). Each summary needs its parent URL. **Submit for discovery** requires both tiers published, submits matching-host URLs to IndexNow and can notify configured XML-RPC and RSS services.
- **Publishing schedules.** Select an existing campaign or **Create chain** with one destination per tier from the full publisher list. Inspect the graph and choose the indexing provider, any required Medium profile and applicable Google eligibility. Delay is 0–43,200 minutes and interval 1–43,200 minutes. **Schedule publishing** authorizes automatic generation and public posting, including fallback templates. Choose the manual workflow if each article needs review.
- The worker checks roughly every 15 seconds. Each due step publishes at most one item. A subsequent step queues eligible URLs and marks the schedule complete. Inspect delivery separately. **Refresh** reloads the graph. **Cancel schedule** stops future work and cannot retract completed requests or cancel separate notifications. Interrupted or failed publication can leave **Review**. Inspect the destination and receipts before rescheduling.

### Access and data sources

- [Team access](http://localhost:8000/governance) enforces dashboard roles after the Mac owner runs `./venv/bin/python -m dashboard.governance setup owner` from the project folder. Enter the private passphrase twice at the hidden prompts. A short or mismatched entry offers another try without displaying the input. External links to the dashboard open the access page first. Existing installations retain local single-user mode until setup. Use `./venv/bin/python -m dashboard.governance add alex analyst` to provision a teammate. Analysts read reports, reviewers also update decisions and admins also manage reports and lower roles. The owner controls protected audits, external connections and automation. Enabling or resetting credentials invalidates prior sessions for that user. Sign-in expires after 30 idle minutes or 12 hours. At most five sessions per user and 20,000 local audit events are retained. Access to the underlying operating system remains trusted. Keep the service bound to loopback.
- [Google URL Inspection](https://getpurelabs.com/admin-studio.html#suite-inspection) reads Google's recorded index status through the existing owner connection. To retain results, pair the Mac, enter `/suite inspection` in that Admin Studio tab, check individual pages, the five core URLs or **Inspect a list of research pages**, then choose **Save inspections to paired Mac**. **Load research sitemap** previews eligible URLs. **Check list** runs up to 500 distinct public pages and skips results already in this tab. Use it again to resume after stopping. Alternatively, import **Export inspection JSON** in [Google history](http://localhost:8000/intelligence#paired_google). The Mac account that owns the project can also run `./venv/bin/python -m seo_engine.google_inspections --import-file "$HOME/Downloads/pure-url-inspection.json"`. Use the exact export path. Add `--expect-pages 29` for a 29-page export to reject a different count before saving. The local importer validates the original file and never calls Google. One check per URL and Toronto day is retained, up to 5,000 page-days. Comparisons require adjacent dates and the same property. Daily performance refreshes exclude these checks. No indexing submissions occur.
- **AI markets** supports up to eight of 16 locales at once. On upgrade, `--boost` enables daily US and Canada checks at 06:30 Toronto only for a previously enabled, pinned local model and an untouched market configuration. No model downloads occur. Set the markets and schedule in the report. The optional reviewed-file watcher accepts `data/ai-markets-reviewed.csv` and `data/bing-ai-performance.csv` with complete dated Bing observations. Semrush Perception aggregate imports preserve blank cells. The optional external panel requires `PURE_MARKET_OPENROUTER_KEY` in the Mac .env and an explicit zero-price route budget of 1–40 requests per day. The default is zero. Locale prompts do not measure what a consumer in a physical market saw.
- **Provider indexes** supports local exports without API access. For a separately licensed remote request, the Mac reads `AHREFS_API_KEY` or `SEMRUSH_API_KEY` with the corresponding positive `PURESTUDIO_AHREFS_UNIT_LIMIT` or `PURESTUDIO_SEMRUSH_UNIT_LIMIT`. Missing limits keep requests off. The local daily limit applies only to this tool. Check the quoted unit estimate and account terms before confirming. The Screaming Frog importer accepts public scans with explicit Hyperlink rows from All Inlinks or All Outlinks. The Wikipedia option reads one public edition. Opening a report never consumes provider units.
- **Web graph** reads a matching pair of compressed domain vertices and edges under `data/common-crawl/`. Keep the original filenames. A large release needs several GiB and can take hours to process. Select one completed release and compare against peer domains. Scan results include a source, release, observation time and file hashes. The scan can be cancelled. [Common Crawl](https://www.commoncrawl.org/web-graphs) is sampled and omits some links. Verify source URL, destination and restrictions separately.
- **Domain rankings** uses [Majestic Million](https://majestic.com/reports/majestic-million/) data credited to Majestic under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Other observations come from authorized Tranco files or the experimental [CustomDatasets graph API](https://customdatasets.com/webgraph/api/). Results remain distinct from vendor authority scores. **Page archives** reads [Common Crawl](https://index.commoncrawl.org/) and [Wayback](https://archive.org/help/wayback_api.php) metadata. A missing or blocked result stays unverified.

### Site Audit

**Check JavaScript on one page** compares static and browser-rendered output for a public HTTPS subpage. It leaves the latest full audit available. Compare release details in 5,000-row pages.

**Incremental HTML** is optional on `https://getpurelabs.com/` with JavaScript off. The crawler requests every selected URL again, checks robots and privacy rules, and measures current response times. It can reuse an earlier analysis for an identical public HTML response with matching extraction rules and relevant headers. A first run or a missing fingerprint triggers fresh extraction. Saved counts show reuse, and the page inspector identifies its source audit. This saves parsing time. Network-bound crawls may see little difference.

**Protected document audit** checks only listed content paths within one approved Pure folder. Select a UTF-8 file of up to 64 MiB or paste a list. Large lists split locally into ordered batches of up to 50,000 paths or 15 MiB each. Start each batch separately. Each has its own counts and checkpoint. Resume with the same folder, ordered list, batch and fresh reader access.

- **Read-only bearer** requires a dedicated document token. Only a 401 or 403 Bearer challenge on the exact listed URL triggers its use.
- **Sign in on this Mac** requires an existing, dedicated document reader login under that folder. Select `login`, `signin` or `sign-in`, with the correct trailing slash. When an anonymous probe returns a 401 or 403 without an HTTP authentication scheme, or a 302, 303 or 307 pointing directly to the selected login, sign in within three minutes in the temporary Chromium window. The form must submit once by POST to its own address and establish a session cookie. JavaScript-dependent logins, external identity providers, multistep flows and administrator accounts are unsupported. The window closes after submission. The isolated session ends on pause, stop or completion.

Both protected modes check robots, probe each URL anonymously, and skip redirect destinations. Only protected HTML contributes checks for cache policy, indexability, titles, headings, canonicals and image alternatives. The dashboard stores aggregate counts and a salted list fingerprint. Protected content stays out of public reports.

1. Use **Start crawl** in Growth for up to 25 URLs at depth 3. **Custom crawl & extractors** offers 1–100,000 URLs for the VPN-confirmed Pure HTTPS homepage and 1–50,000 elsewhere (default 100), depth 0–30 (default 3), optional same-host sitemap and JavaScript rendering. Confirm VPN and supply a public HTTP or HTTPS start URL on a standard port. The manual audit API accepts one active crawl at a time.
2. The crawler follows robots rules and same-host redirects, scans links breadth-first, then spends remaining capacity on sitemap URLs. Depth zero can still visit sitemap pages. Auto-discovery uses robots declarations or `/sitemap.xml`, with up to 100 maps and 50,000 entries per map. Pure runs configured above 50,000 URLs can combine up to 100,000 sitemap entries. All other runs retain the 50,000-entry combined limit. The Pure HTTPS homepage uses bounded concurrency and adaptive pacing after VPN confirmation. Other sites and protected audits retain 3–7 second delays. **Render JavaScript** needs Playwright with Chromium or Chrome. The renderer allows up to 48 additional same-host requests on each accelerated Pure page and 20 elsewhere, including redirects and revalidation. The crawl can reuse fresh, eligible public scripts within a 32 MiB, 128-item memory limit. Cross-origin or interactive content may differ from an ordinary browser.
3. **Add extractor** or **Load from selected audit** to reuse rules. Up to ten uniquely named fields each return up to 25 results of 1,000 characters. Try CSS `meta[name="description"]` with attribute `content`, XPath `//main//h2/text()`, or regex `data-category="([^"]+)"`. Regex uses the first capture or the whole match. Remove unused rules before starting.
4. **Stop crawl** keeps completed page writes. Use **Reports & issues** to pick a saved run, filter by issue and URL substring, page through 50 results at a time, click a URL to inspect it or **Export filtered CSV**. Growth also exports the entire run and per-issue CSVs. Use `/growth?audit=9#audit` with an actual ID to pin a run, and **Show latest** to release it.
5. For a **Stopped** or **Interrupted** run, select the audit in [Site Audit](http://127.0.0.1:8000/audit), verify Proton VPN and choose **Resume crawl**. This keeps the existing ID, URL budget and settings. The crawler rebuilds the pending queue from committed visits, including failed requests. It rereads robots.txt, restores the sitemap checkpoint when available and recomputes derived totals at completion. An older interrupted audit without a recoverable sitemap refreshes the map. Replaying a mixed-date crawl is useful for finishing coverage. Start a new run to refresh all pages. A concurrent change or invalid saved state can produce HTTP 409.
6. After reaching a URL limit, choose **Check remaining sitemap URLs** on the latest completed audit. The new report retains the original date and prior results. It visits only the missed entries in the saved sitemap, after fresh robots and VPN checks. The total must fit within 100,000 URLs on the VPN-confirmed Pure homepage or 50,000 elsewhere. The pass can resume after a stop. A fresh crawl is needed to discover newer entries, measure changes or refresh earlier observations.
7. During a JavaScript crawl, check measured, changed, incomplete and failed page counts alongside the remaining sitemap entries. Issue filters include all matching pages. Measurement counts exclude redirects, private pages, blocked responses and other ineligible URLs.
8. **Retry unfinished renders** creates a separate report from a completed homepage JavaScript crawl. It rechecks eligible failed or incomplete public URLs after a new VPN confirmation and robots check. On getpurelabs.com only, each retried page can load up to 48 paced same-host subrequests. If sitemap entries remain, finish them first for complete coverage. The original report stays available. Compare attempted and recovered counts to see any unavailable results. Use **Resume crawl** after an interruption. Combined reports retain the original date and cannot establish a new time comparison.

Inspect status, redirects and timing, title and description, H1/H2, canonical, robots, private/noindex signals, image alt omissions, JSON-LD, extractions, inbound sources, internal/external links and duplicate groups. Long-title and long-description thresholds are 60 and 160 characters. Severity totals count issues per URL. Inlinks and duplicate groups settle at finish. An orphan candidate has no observed incoming links in this sample. **Uncrawled** records are sitemap entries left unvisited.

**Technical quality** measures eligible direct HTTPS pages in the latest completed homepage crawl. It filters private paths, queries, redirects, private and noindex signals and failed renders. Private pages skip content extraction. A new crawl is required to populate diagnostics for older records. The report checks a maximum of 100,000 pages and shows up to 250 examples per table.

- Review viewport width and zoom, image alternatives, document language, label references, repeated IDs, heading transitions and control names. Inspect a sample in an actual mobile browser and assistive technology before closing an issue.
- JSON-LD checks include context, entity types, names, article headlines, FAQ answers and breadcrumb structure. These checks cover up to 32 scripts, 65,536 characters and 128 nodes. They cannot certify rich result eligibility.
- Check up to 32 hreflang declarations per page for locale syntax, conflicts, self references and return links. The report resolves hashed targets only against measured pages. External and incomplete sets can remain unverified.
- Similarity groups use a sample of 64 hashed five-word sequences from up to 4,096 words. A bounded candidate search compares each match with a representative at estimated resemblance of at least 80%. Short pages can lack a sample. Matches can include exact copies, and approximate detection can miss pairs. Keep the independent exact duplicate report for full-body hashes.

**Compare saved crawls** uses the preceding completed audit of the same normalized start URL. It shows new 404s and title or canonical changes between two 200 responses. Compare equivalent scopes and rendering options. There is no full content diff. A running report can be partial, and a server restart marks abandoned running audits interrupted.

### Indexing and feed notifications

- Enter public, changed HTTPS URLs on the exact `SITE_HOST`, one per line, without credentials, custom ports or fragments. **Add latest publication** selects the latest matching saved URL. **Queue URLs** approves IndexNow and automatic retries. Each enqueue request accepts 1–1,000 URLs. Duplicate provider/URL pairs already in progress stay in place. Re-adding a submitted, failed or cancelled URL restarts it.
- Publish the 8–128 character alphanumeric or hyphenated `INDEXNOW_KEY` as plain text at `https://<host>/<key>.txt` and verify it in Settings. The after-publish option verifies the root file and uses the returned article URL. Direct submission and queued delivery check key syntax, so verify hosting separately.
- **Google Indexing API** opens the advanced queue. PureStudio requires explicit eligibility for JobPosting or BroadcastEvent within VideoObject, a service account with the required Search Console access and `GOOGLE_INDEXING_JSON_PATH`. Keep ordinary articles out of this queue.
- **Review all notifications** shows provider, state, attempts, next retry and response. The worker checks every ten seconds and sends up to 1,000 IndexNow URLs or one Google URL at a time. A transient failure can retry after 1, 5 and 30 minutes. **Retry** works on Retry or Failed. **Cancel** works on Queued or Retry. A 409 means the row changed. Refresh first. Startup changes interrupted Sending rows to Failed. **Submitted** records provider acceptance only.
- **RSS & XML-RPC** opens Search discovery. **Submit to IndexNow** sends a single URL immediately. **Ping RSS hubs** uses `RSS_FEED` with `RSS_HUBS` or `RSS_HUB`. **Ping XML-RPC services** sends the site root to `XMLRPC_ENDPOINTS`. Use JSON arrays of 1–10 trusted HTTPS endpoints in `data/seo-config.json` for lists. Inspect each result because one success can coexist with failed endpoints.

### Where to change Growth

| Change | Code and focused tests |
|---|---|
| Tabs, buttons, embedded controls | `dashboard/growth.html`, `dashboard/seo.html`, `dashboard/audit.html`, `dashboard/studio.js` function `seo()`, `dashboard/shell.js` section filters. Run `test_growth_visuals.py` for report data and check both full and embedded views manually. |
| Providers and ranking | `seo_engine/intel.py` report, optimizer and tracker worker, `authority.py`, `domain_research.py`, `keyword_research.py`. Preserve cache separation and incomplete-result handling. See `test_free_search.py`, `test_optimizer.py`, `test_opr_account.py`, `test_opr_route.py` and `test_growth.py`. |
| Publishing | Update `seo_engine/api.py` destination validation, `syndicator.py` requirements and adapter, `tiered_campaign.py` platform choices, Settings and the relevant selectors. Test with mocked receipts in `test_seo.py`, `test_syndication.py`, `test_wordpress.py` and `test_publish_indexing.py`. |
| Delivery | `seo_engine/tiered_campaign.py` owns both workers. Keep publishing and notification retries independent. Exercise `test_indexing.py` and `test_delivery_status.py`. |
| Crawl and reports | `site_auditor/api.py` validates options, `crawler.py` fetches and extracts, `robots.py` interprets access rules, `extractors.py` runs custom fields, `report.py` stores pages and builds differences. Keep the Page model, schema migration, CSV, inspector and severity mapping in sync. Run `test_audit.py` and `test_crawler_privacy.py`. |

## Outreach

Open **Growth → Outreach** (`/growth#outreach`) for the campaign overview. **Manage contacts & follow-ups** opens the detailed workspace. Open `/outreach` directly for all sections together. Both views use `data/outreach.sqlite`. The Growth campaign filter and the detailed editor’s filter have separate state. Check the selected campaign again before verifying or exporting.

### Find and review publishers

| Control | Behavior |
| --- | --- |
| **Find prospects** | Accepts a campaign or niche up to 200 characters. Growth checks up to five pages. The detailed form defaults to five and accepts 1–20. The feature writes local records and sends no email. |
| **Specific pages** | Accepts up to 20 public HTTPS URLs, one per line. Removes fragments and repeated URLs before applying the page limit. Leaving the box empty triggers a Google web search for the niche. |
| **Campaign pipeline** | Filter by campaign and inspect counts for publishers, saved addresses and Live records. Funnel width represents records at or beyond a stage. The number beside each band counts only that stage. The detailed workspace adds clickable stage filters. |
| **Publishers** | Search and sort by publisher, contact or stage. The source link opens the original page. In the detailed workspace select a row to edit it. **Refresh** reloads records and delivery history. |

Discovery and public checks require the Proton VPN confirmation. The shared research fetcher checks for public HTTPS hosts on the default port, waits 3–7 seconds per request and caps responses at 8 MB. Search failure can return HTTP 502. Individual inaccessible pages count as skipped. The discovery feature can store up to ten distinct addresses visible in text or mail links and may inspect one same-host contact page. The first address can populate a new record automatically. Discovery also saves accessible sources with no address. A repeat lookup updates the discovered contacts while retaining the chosen address, notes, draft and stage. The database key is the exact campaign and source URL. Two URLs at the same institution can create two records.

**For Pure editorial work**, skip contact harvesting. Use the publication’s current invitation and submission rules to identify one eligible editor. A visible email gives no evidence of consent. For an existing record, use conversation notes to track the invitation URL, date checked, parent institution, topic, AI and supplier restrictions, and any reply or author commitment. The editor has no blank-record creation or Gmail import control. Keep Gmail as the source of truth for external conversations. Keep credentials and unrelated mail out of notes.

### Edit a record and save a draft

1. Select **Prospect**, **Contacted**, **Negotiating**, **Content Drafted** or **Live**. A stage describes workflow progress. Marking **Live** does not publish anything or verify a link.
2. Check the source and save one contact email if appropriate. The API trims the input, validates the address and stores it in lowercase. **Save prospect** replaces the editable fields together. Notes allow 4,000 characters. The draft allows 100,000. API clients must preserve fields they intend to keep because omitted optional edit fields default to empty strings.
3. For private writing assistance, expand **Write with local Ollama**. **Guest post** requests an original Markdown article. **Niche edit** requests a replacement paragraph for an excerpt. **Save details & generate draft** saves current fields first, then passes the brief, campaign, source URL and saved anchor and target to Ollama. It uses `OLLAMA_MODEL` or the first available model. The brief accepts 1–8,000 characters. The request has a 160-second timeout and a 2,500-token generation budget.
4. Review the generated text for accuracy, permissions and scope. **Save draft** persists the result. Generation alone leaves the new text in the editor. Save before closing with **Done**. Changing records clears the brief and message composer. A model error may occur after the prior edits have saved. For HTTP 503 check local model availability. For 502 check the Ollama endpoint and model response.

### Mail, consent and replies

**Pure’s editorial campaign uses the connected personal Gmail account. Keep the local SMTP sequence feature off for that campaign.** Check Gmail threads, Sent, recent delivery failures and parent-institution aliases before any proposal. Count manual sends toward the Toronto calendar-day ceiling of twelve. Allow at most one individually written, expressly invited submission per run and one per new institution, with truthful affiliation and AI disclosure. Skip uncertain cases. Never resend, follow up, or contact a previously approached publisher. Treat declines and opt-outs as permanent. Verify the specific message in Sent. A Sent record leaves recipient delivery and publication unconfirmed.

The general-purpose **SMTP outreach & follow-ups** panel is separate from Gmail. Its controls are intended only for contacts who opted in to the proposed messages. Gmail Sent checks, parent deduplication, daily counts, reply monitoring, opt-outs and bounce suppression require separate handling. **Verification inbox** opens the SEO catch-all confirmation tool. It looks for confirmation links for one recipient and configured domain. Opening a confirmation can change external account state. It cannot reconcile editorial conversations.

| State or control | Operator implications |
| --- | --- |
| **Schedule sequence** | Saves the record and queues real email after opt-in and review confirmation. The subject is a single line up to 180 characters. The form supports one initial message and up to two follow-ups, each up to 8,000 characters, with 1–60 days between messages, default four. Editing the address, subject or body clears the review checkbox. |
| **Queued** | The first message is due immediately. A dashboard worker checks about every 30 seconds and claims one eligible due row per pass. It needs a matching saved address, a Prospect or Contacted stage and no suppression. Only one active sequence can exist per case-insensitive address across campaigns. A completed sequence offers no permanent duplicate protection. |
| **Sending** | SMTP uses TLS from connection on port 465 and STARTTLS otherwise. The sender comes from current SMTP settings. Each message includes an opt-out line. Subsequent subjects get a `Re:` prefix. The worker runs independently of the Autopilot switch while the dashboard server is running. |
| **Complete** | The SMTP operation returned successfully for the final message. The first success can move Prospect to Contacted. History shows address, subject, state, sent count and next local due time or diagnostic. Confirm delivery separately. |
| **Review** | Delivery errors can leave acceptance uncertain. Startup moves interrupted Sending rows to Review. Investigate provider records before acting. The worker does not automatically retry Review rows. |
| **Stop sequence** | Stops active rows for the selected prospect. Saving a different address or moving beyond Contacted also stops pending work. An in-flight send cannot be recalled. |
| **Suppress saved address** | Adds the currently saved address to the local suppression list and stops matching active sequences across campaigns. Verify the saved value first. Record the institution-wide exclusion separately. Suppression applies only to that address in this CRM. |

### Verify placements and local citations

Save the **Published URL** where a citation appears, the **Target URL** readers should reach and the **Exact anchor** shown on the page, up to 250 characters. Editing any of these clears the prior report. **Save & verify link** saves before checking. Growth offers **Verify** for complete Live rows. **Verify links → Check live links** asks for confirmation, then checks complete Live rows sequentially within the selected campaign and reports skipped incomplete rows.

The manual check requires HTTP 200 on the supplied source, resolves relative links and compares the target and case-sensitive anchor text. It distinguishes a missing target, mismatched text, a restricted link (`nofollow`, `sponsored` or `ugc`), explicit `dofollow` and follow by default. The timestamp uses UTC. Check redirects, destination accessibility, visible attribution and page-level restrictions separately. Autopilot applies additional visibility, freshness and ownership checks. Its evidence can differ from the manual report. Neither a saved stage nor an anchor proves independent editorial endorsement.

**Local citations** checks an existing listing against the business name, address and phone. It compares case-insensitive text and digit strings, requiring at least seven phone digits. A recheck replaces the report for that listing URL. Select a saved listing to refill the form. This check neither submits a listing nor establishes a backlink.

### Anchor analysis, exports and maintenance

**Anchor diversity guard** measures exact phrase shares among Live rows with a published URL and nonempty anchor in the selected campaign. It normalizes case and whitespace. The global threshold defaults to 30% and accepts 0–100%. Warnings apply strictly above that percentage. Set one exact phrase to monitor it or leave it empty to inspect all phrases.

**Export live placements** downloads CSV. The detailed workspace adds printable HTML. Both include Live records with a published URL even when unchecked. Reports include campaign, source, target, anchor, exact share, warning and latest verification. They omit contacts, notes and drafts. Inspect URLs before sharing.

Change filters and editor behavior in `dashboard/growth.html` and `dashboard/outreach.html`. Keep `dashboard/shell.js` section mappings aligned. Update validation and save logic in `outreach_crm/api.py`, storage in `db.py`, source matching in `research.py`, delivery in `mailer.py` and export calculations in `placements.py` within that package. Exercise `test_outreach.py`, `test_link_watch.py` and `test_earned.py` with isolated data and mocked providers before changing delivery or evidence rules.

## Studio

[Studio](http://127.0.0.1:8000/studio) has two tabs. **Ads** stores research references and briefs. **Video** starts an editable cut and tracks renders. **Capture options**, **Open Swipe File**, **Timeline**, **URL variants**, **Voice clone & lip sync** and **All jobs** open focused parts of [Swipe File](http://127.0.0.1:8000/ads) or [Video Factory](http://127.0.0.1:8000/video). Use **Done** to return. These tools create local assets. Publishing or sending a video to a device is a separate action.

### First local render

1. Place a short video you own in `data/raw_videos/`. Choose a spoken clip for automatic transcription. For a silent source, prepare a narration script or put a recording in `data/audio/`.
2. In **Studio → Video**, press **Refresh**, choose the local video and check the source preview. Leave the video URL empty. Press **Transcribe video**. The first transcription can take longer while model weights load.
3. In **Stitch & caption**, check **Body** and the script. The preview shows the source until a rendered variant is ready. For the original speech with Whisper word timings, choose **Original audio** and clear **Script**. For a silent clip, choose **Mac voice** and enter the words to speak.
4. Start with **Variants** set to 1, **Avatar lip sync** off and **Highlight each word** on. Select **Render & caption**. Monitor the progress bar, then play the output and check framing, sound, spelling, timing and the final frame.
5. Download the MP4 and any matching SRT or ASS files. Use **New video** to clear the current draft. Keep a separate copy of edited scripts and cut times before refreshing the page.

| Location | What belongs here |
| --- | --- |
| `data/raw_videos/` | Video sources in MP4, MOV, WebM, MKV, M4V or AVI. The single-source composer also accepts JPG, JPEG, PNG and WebP stills. |
| `data/audio/` | MP3, WAV, AAC, M4A and AIFF tracks, including generated voices. Voice references must be WAV or MP3. |
| `data/ad_vault/` and `data/ads.sqlite` | Captured media, optional landing screenshots, creatives, briefs and watch records. Back these up together. |
| `data/processed_videos/` and `data/jobs.sqlite` | Finished videos and subtitle files, plus job status, logs and output filenames. Keep matching stems together. |

File selectors scan only the top level of their media directories. They ignore hidden files, symbolic links and unsupported extensions. Use **Refresh files** after copying assets. A recognized extension alone does not guarantee that the installed decoder can read the file.

### Ads and the Swipe File

Use public library material for reference. Only edit, reuse or publish media, voices and likenesses you have permission to use. The capture result provides no evidence of usage rights.

- **Meta** accepts a brand search or an HTTPS Facebook Ad Library URL. Connect the Mac to Proton VPN and confirm it in the sidebar. Capture uses Playwright Chromium with a Chrome fallback. Check **Settings → Playwright** if the browser cannot launch.
- **TikTok** accepts a brand or an HTTPS TikTok Creative Center link. Select an authorized, unlocked physical USB Android phone with Chrome in front, cellular data on, Wi-Fi and VPN off. **Rescan** refreshes the device list. This capture path rejects Simulator and emulator devices. Chrome loads the pages and media on the phone. Saved assets return to the Mac. Keep the device free until the job finishes.
- In **Ads**, enter a library link or brand, choose a library, set an optional board and comma-separated tags, then select **Save & transcribe**. The quick action requests one result for a library URL or three for a brand. It opens a captured video for transcription when possible. Still captures stay in the library. An ordinary public video URL goes through Video import instead.
- For capture without transcription, use **Capture options → Save ads**. Set **Limit** from 1 to 12. The server allows up to ten minutes per capture. It searches rendered cards for public images or videos, copy, calls to action, source, advertiser and status. Status may be unknown. Check the source manually before relying on extracted text or labels.
- The capture reader accepts MP4, WebM, JPEG, PNG and WebP up to 100 MiB per media asset. If the original is unavailable it attempts a PNG of the creative. A still cannot be transcribed. The optional landing-page screenshot is a separate file. Failures can leave partial results, so check the vault and capture warnings before retrying.
- **Saved ads** displays 12 cards at a time. Preview a thumbnail, search brand, copy, CTA or tags, combine board, tag and library filters, then use **Show more** or **Clear filters**. **Open Swipe File** adds the Active, Inactive or Unknown status filter and last-seen dates. Use **Organize** or **Board and tags** to update labels. Boards default to Inbox and accept 80 characters. Tags accept 300 characters total and are trimmed, lowercased and deduplicated.
- The creative drawer links to the media file, source ad and landing screenshot when available. The preview’s **Landing page** shows the saved screenshot. A source link opens the external site. Captures with identical media bytes, platform, copy and CTA reuse a SHA-256 ID. A repeat updates status and last seen, retains saved labels and brief, and refreshes available landing information. Different copy can create another card for the same video.
- **Creative brief** opens saved notes. On a card with no brief, the Studio drawer immediately requests a new one. **Regenerate** and the detailed Swipe File’s **Creative brief** action generate and save a replacement. Copy important edits first. The generator sends brand, platform, ad copy, CTA and tags to the configured Ollama service and requests an audience, angle, three hooks, shots, supporting evidence and CTA. It uses `OLLAMA_MODEL` or the first installed model. If generation fails, the Studio drawer can show a starter outline. Edit and explicitly **Save edits** to keep it. Manual briefs accept up to 24,000 characters. **Copy** uses the clipboard.
- **Spyder** saves a watch per library and brand, ignoring case. Enter a brand of up to 120 characters without a URL, slash or colon. Use **Watch brand**, **Check** or **Check now**, and **Remove** or **Unwatch**. Removing a watch leaves captured ads intact. The watch shows last check in UTC and results found. The capture message counts new creatives separately. Hourly checks are optional, Meta-only browser timers. Keep one enabled Studio or Swipe File view open with VPN confirmed. Closing or reloading that view stops its timer until re-enabled. TikTok checks require a selected phone.

### Import, edit and sequence

**Video** accepts one local video, saved video ad or authorized public URL per import. For a public URL, confirm Proton VPN. The downloader requests a single item through yt-dlp and stores the source in `data/raw_videos/`. Use public URLs without credentials. The main ingest route excludes Instagram and TikTok desktop imports. For a failed download, check access and format or supply a permitted local file.

A direct import normally starts with one full-length body clip. **Use video**, **Remix** or **Transcribe ad** copies a saved video into the raw folder. With enough speech, the ad parser estimates an opening hook, body and final call to action (CTA) using pauses and punctuation. Otherwise it returns a body alone. If speech recognition fails, the main import can keep the video and offer the saved copy or an empty script with a warning. Review or replace that text and select the intended voice. The detailed Swipe File’s **Transcribe & remix** calls the stricter transcription route and can stop with an error.

In the quick editor, choose an optional hook, one body and an optional CTA. Pick original sound, a recording, Mac voice or an authorized Qwen3-TTS voice. Add music, choose word highlighting, then render. A new source selection for a role uses the full clip. **Trim & sequence** passes the selected cuts and body script into the timeline. Recheck narration, music, consent and variant settings there. The transfer uses a one-use `sessionStorage` entry named `pure.remix`. Timeline edits do not round-trip to the quick form. Render in the editor where you made the changes.

| Video Factory control | Behavior |
| --- | --- |
| **Timeline → Alternative hook** | Up to 24 opening choices. Each output uses at most one hook. |
| **Body clip**, **Final clip** | Sequence 1–30 body clips and up to one CTA. Use the arrows to reorder within a lane. Remove unwanted rows. |
| **In**, **Out** | Enter seconds. Start at zero or later. Leave Out empty for the end. Out must exceed In. The renderer caps Out at source duration and needs at least one 30 fps frame per cut. Preview each cut with its muted player. The strip estimates the first variant before speed changes. |
| **Hook script**, **Body script**, **CTA script** | Nonempty entries join into one script used across the whole batch. Enter at most 8,000 characters total including joining spaces. Split batches if openings require different words. |
| **Narration**, **Background music**, **Lip sync** | Select original audio, up to 24 alternative recordings, or one generated narration. A successful generated track is reused within the batch. Choose one optional music bed and processor. |
| **Variants**, **Render timeline** | Empty uses the full hook × recording matrix, counting an omitted dimension as one. Two hooks and three recordings yield six jobs. A smaller count takes the first combinations, varying recording first. A larger one cycles through them with fresh adjustments. Limit each batch to 100 outputs, including the default matrix. |

Timeline renders scale and crop to 1080 × 1920 at 30 fps, join the cuts, supply silence where individual clips lack audio and adjust all scenes to fit replacement speech. Music loops and drops under speech. Speed, crop and color vary slightly between renders. Check any text near the edges. Output uses H.264 video, AAC audio and burned-in captions. Each timeline render saves an SRT sidecar and, with karaoke enabled, an ASS file with word highlighting. A sidecar edit leaves the MP4 unchanged.

### Other rendering modes

- **Voice clone & lip sync → Vertical video** exposes the single-source composer. Select a video or still, optional soundtrack, music and transcript. A still requires a recording or generated narration. A nonempty voiceover script overrides the soundtrack. Review the narration mode first because this composer defaults to Edge TTS. A separate transcript takes priority for captions. Press **Compose and caption** for MP4 and SRT.
- **Batch all videos** processes every eligible raw video using its own sound, video adjustments, Whisper and the chosen background music. It skips still images and ignores per-item script, replacement soundtrack, transcript and avatar choices. Inspect the raw folder before starting a large batch.
- **URL variants → Process video** downloads once and creates 1–5 vertical versions with selectable speed, pitch, brightness/color and grain. For multiple outputs, enable speed, color or grain. These renders omit captions. Use the downloaded raw source in a captioning workflow if needed. Autopilot’s **Link → 5 Videos** uses this same queue.

### Speech and processing boundaries

| Option | Input, destination and failure behavior |
| --- | --- |
| Whisper | With blank caption text and no narration script, the worker transcribes local audio for word timing. Supplied text is spread across the audio duration. Set `WHISPER_MODEL` (default `base`) or `WHISPER_ENGINE` (default `openai-whisper`) in local configuration. Optional `faster-whisper` tries a cached CPU model and falls back to OpenAI Whisper running locally. |
| Mac voice | Uses `/usr/bin/say` on macOS, saving an AIFF file. A useful fallback when the source has no speech. |
| Qwen3-TTS | Requires explicit permission, a WAV or MP3 reference and narration. Optional sample transcript limit is 1,500 characters. Install `mlx-audio` on supported hardware. The first run may download weights. Override `QWEN_TTS_MODEL` in local configuration. If the MLX worker fails or times out, check the log for a switch to the Mac voice. |
| Edge TTS | Sends the script to Microsoft and saves an MP3. Default voice is `en-US-AriaNeural`. A missing module triggers the Mac fallback. A service error can fail the job. |
| Local avatar | Requires consent. Configure a trusted `LIPSYNC_COMMAND` wrapper with `{video}`, `{audio}` and `{output}` placeholders. It must write a nonempty MP4 within one hour. |
| Remote avatar | Requires consent. **Settings → Lip sync** supplies HTTPS `LIPSYNC_ENDPOINT` and optional bearer `LIPSYNC_API_KEY`. Uploads video and audio as multipart fields `video` and `audio`. Expect HTTP 200 with MP4 or binary stream, at most 1,000,000,000 bytes. Check provider costs and data handling before enabling it. |

### Job recovery and implementation

**Render history** shows status, last update, preview or log, and available downloads. Filter by job, file or status. Use **Refresh** or **All jobs** to inspect logs after leaving the editor. Video polls active jobs about every three seconds. Video Factory refreshes **Recent jobs** every two seconds. Both read the newest 500 jobs.

The dashboard serializes these render batches with one process lock. A job goes from `Queued` through optional `Downloading` and `Processing` to `Ready` or `Failed`. A failed variant can leave others ready. A failed shared URL download fails its whole batch. Restarting the server marks unfinished jobs failed with `Server restarted`. Check existing files and requeue only missing work. A ready job with a missing file returns 404. Restore the original matching file or render again. No saved timeline project is reconstructed from the job log.

For changes, start with `dashboard/studio.html` for the workbench, `dashboard/ads.html` for the library, `dashboard/video.html` for the timeline and `dashboard/studio.js` for the single composer. Update `ad_swipe/extract.js` when card markup changes and `ad_swipe/capture.py` for media retrieval. Persistence and cut estimation live in `ad_swipe/api.py`. Inspect `dashboard/app.py` for shared jobs and single composition, `video_factory/api.py` for ingest and matrix planning, `timeline.py` for assembly, `caption_and_compose.py` for mixing and subtitles, and `whisper_worker.py` and `tts_captions.py` for isolated speech processing.

Run the focused checks from the repository root. The timeline test renders tiny synthetic clips with FFmpeg. External services are simulated.

```bash
./venv/bin/python -m pytest -q test_ads.py test_ingest.py test_studio_visuals.py test_timeline.py
```

## Fleet

[Fleet](http://127.0.0.1:8000/fleet) manages two different kinds of state. A **browser profile** is a persistent directory on the Mac. An **Android profile** is an operating system user on one device. Selecting either says nothing about which person is signed in to a website or app. Always inspect the account before any external action.

| View | Main controls | Where to look for results |
| --- | --- | --- |
| [Browsers](http://127.0.0.1:8000/fleet#browsers) | Refresh, New profile, Custom setup, connection, Check IP, Launch or Close, Session settings | Roster, connection badges, last three sessions, Full log |
| [Browser Profiles](http://127.0.0.1:8000/antidetect) | Detailed setup, connection, launch options, deletion, storefront preferences, image reader, workflow builder, CSV and batch runs | UTC session log, screenshot buttons, image readings, per-profile batch results |
| [Devices](http://127.0.0.1:8000/fleet#devices) | Refresh, device and user selection, network status, app installation, simulation, video preview, supported posting controls | Queue cards, 14-day progress, Main handoff status |
| [Mobile Bot](http://127.0.0.1:8000/mobile) | Device diagnostics, feed and interaction controls, scheduled posts, multi-profile tasks, queue management | Scheduled profile queue and UTC activity log |

The detailed tools open inside Fleet. Check the selected profile and device again when entering a tool, especially after reconnecting hardware. Fleet refreshes activity roughly every five seconds while visible and idle. Use **Refresh** for new devices and finished clips.

### Browser profiles and session data

1. In **Browsers → New profile**, give the session a unique name of 1–80 characters. Names compare case-insensitively. Choose Camoufox (default) or Chromium. Quick creation uses a 1280 × 800 viewport, `America/Toronto` and `en-CA`.
2. **Custom setup** adds viewport presets or a custom size, time zone, locale, optional connection settings, sticky-session preference, Chromium user agent and notes. The server validates the time zone with `ZoneInfo`. A sticky badge records the preference only. The provider determines address assignment.
3. Select the profile and check its route while closed. **Apply** saves the change. **Profile default** uses the profile's own configuration. **Saved proxy** reads `PROXY_URL` from Settings. **USB phone** is for manual website checks on macOS. The local bridge needs a recognized physical tether, uses loopback port 8888 and stops on loss of the interface. Reconnect after restart. Workflows and Medium publishing reject a phone route.
4. **Check IP** makes an external HTTP request to `ipapi.co` using the selected configuration. IP, city, country, latency and proxy status are shown for the current page session. This measures the check request. It cannot verify the browser's VPN. Confirm the actual desktop VPN before entering a start URL, enabling Camoufox's external location lookup or running workflows.
5. **Launch browser** opens a persistent window. An empty URL permits a blank start. URLs must use HTTP(S) without embedded credentials. Sign in manually inside that window. **Close browser** releases the running context and leaves the profile available. A failed navigation can leave a running window, so check the roster before relaunching.

**Delete profile** in Session settings permanently removes the closed profile's local directory, including sign-ins and screenshots, and deletes its database row. Session logs and named workflow definitions live separately. Profiles use `data/browser/profiles.sqlite` and `data/browser/<profile-id>/`. The database records the storage path. Moving the checkout or substituting a symlink can trigger **Unexpected storage path**. Restore a matching backup before attempting maintenance. Protect this entire directory. The profile API hides proxy credentials, which can still exist in the local database.

**Site preferences** transfers only `theme`, `locale`, `currency` and `language` for `https://getpurelabs.com`. Use a running profile. JSON includes eligible cookies and, with a storefront tab open, local storage. Netscape text carries eligible cookies only. Sign-in cookies and HTTP-only values are excluded. The import picker limits files to 4,096 bytes. Local storage import requires an open storefront tab. Use the refresh or reload control on the storefront to observe changes.

### Browser workflow builder

For a first check, use a separate QA profile and inspect **Website review**. It opens the storefront, waits, scrolls and takes a screenshot. **Medium article draft** can change an online draft in a signed-in account. Neither starter is an isolated simulation. Review every destination and selector before running saved steps.

- **Edit** a saved sequence or select a starter. Add, remove, drag or move steps with the arrows. Select a graph node to jump to its fields. Recheck numbered branches after moving steps. A workflow has a name up to 80 characters and 1–80 steps.
- **Save workflow** replaces the definition with the same name. **Export JSON** downloads the current form as `workflow.json`. Workflow text is stored in plain text. Keep credentials, verification codes and private data out of steps, screenshots and CSV input.
- **Save and run** requires a selected desktop profile, reviewed steps and VPN confirmation. The runner opens a new tab in the profile, launching the browser if needed. One workflow can run per profile at a time. The default action timeout is 12 seconds and navigation allows 30 seconds. Review HTTP status in the log because a completed navigation can still load an error page.
- **CSV & batch runs** substitutes `{{column_name}}` in selectors and values. Use distinct nonempty headers, 1–100 complete rows and at most 500,000 characters. The server validates substitutions before execution. The CSV belongs to this run. Each selected profile processes **every** row in sequence in the same tab. Up to 20 distinct profiles can participate, with 1–6 concurrent workers, default 3. Review per-profile failures individually before considering a retry.

| Step type | Behavior and limits |
| --- | --- |
| Open URL, wait, scroll | HTTP(S) navigation, seconds or an ordered range within 0–300, and signed scroll distance up to 50,000 pixels |
| Click selector, type text | Clicks a located element or fills a field. A brace group such as `{Blue\|Green}` selects one alternative. These actions can change a live site. |
| If selector exists | Tests for a matching element. Absence jumps forward to a numbered step. The last step plus one exits the row. |
| Retry next step | 1–5 retries and 0–60 seconds of backoff. A following action is required. Avoid retries for submissions and other actions that could run twice. |
| Save screenshot, read test image | PNGs stay in the profile directory. In-page OCR is limited to local or Pure Labs test pages and returns a reading for review. |
| Manual challenge or SMS | Waits for a visible control for up to 15 seconds, then up to three minutes for the operator to complete verification and close it. |

The separate **Image reader** uses Pillow and local `ddddocr` for PNG, JPEG or WebP files up to 4 MiB and four million pixels. `antidetect/captcha_adapter.py` and `mobile_bot/sms_otp_adapter.py` contain separate provider integrations with possible charges. The Fleet workflow runner uses manual verification and local image tests. Saving a provider key does not connect those adapters to the runner.

### Android devices and actions

| Mode | Supported scope |
| --- | --- |
| Simulator (`SIM`) | Accelerated local previews with synthetic users Main 0, Shelter 10 and Island 12. Queue and log entries persist locally. |
| Physical USB phone | Authorized, unlocked Android device with the installed app and selected profile. Live social sessions check for cellular service, Wi-Fi disabled and no phone VPN. |
| Android emulator | Connection and profile checks, installation of an existing app in a work profile and the dedicated TikTok Main panel below. The standard live social sequence rejects emulators. |

**Refresh devices** reads ADB status. Real profile IDs come from the device. The work-profile badges show which managed users are running. **Clone app** enables an already installed Instagram or TikTok package for the selected work profile. This changes the device and does not transfer sign-ins. **Cycle Airplane Mode** interrupts phone connectivity for five seconds. If cleanup reports an error, check the phone immediately. No change in public IP is guaranteed.

**Practice safely.** Select Simulator, Main and the intended app. Use the ten-second watch-only test. Inspect the simulation log and queue state. The detailed Mobile Bot form also has a separate immediate test. The detailed form defaults to populated niche keywords, so review every field when switching modes.

| Control | Actual effects |
| --- | --- |
| Warm-up | Feed viewing for 10 seconds to 60 minutes. Keywords can enable real likes. The short probe clears keywords. |
| 14-day plan | A single-profile recurring task. Later sessions can like content, follow and message listed accounts. Up to 28 distinct opted-in handles. Empty live contacts skip follows and messages. Progress counts finished days. |
| Outreach | Can view stories and send direct messages to accounts from a visible followers or commenters list. The recipient limit is 1–20. The template expander appends the storefront URL when absent. The software cannot establish recipient consent. Keep unsolicited activity off. |
| Multi-profile tasks | Schedules warm-up, outreach or a latest-unpinned-post action, which can like and optionally comment. The optional network cycle can interrupt service between profiles. |
| Publish | Queues one finished Studio MP4 for one profile. The detailed form adds hashtags and local scheduling. The live path can tap **Share** or **Post** using the current native account. Verify the account, audience and required disclosures on the phone before queueing. |

The video picker lists Ready MP4 jobs. The backend rejects missing files, symlinks and paths outside the expected filename format. Captions allow 1,800 characters and the separate hashtags field allows 300. The USB path stages a file under `DCIM/PureStudio`, waits for its media entry and checks entered caption text. **Publish tapped** records a device action. Confirm the upload and public URL separately before recording success.

### TikTok on Main

This is a single-use, account-specific path. The panel appears with one connected Android emulator, **Main** (user 0) and **TikTok** selected. It requires one supported enabled TikTok package, an unambiguous foreground window, the exact `@getpurelabs` profile and **Edit profile**. The verified process must remain stable within a three-minute session.

The picker checks four educational renders against `data/processed_videos/.renders.json`. The fifth item checks the exact size and digest of `~/Downloads/PURE-Record-ID.mp4` and has no dashboard preview. The selected clip determines the caption. Check native posts and drafts first.

- **Open for review** hands off the video and stops before submission. **Post to @getpurelabs** is a separate choice that can submit once after checking the caption, public visibility and own-brand disclosure. Either choice consumes the handoff when dispatched. Review cannot be followed by a second automated handoff.
- The server locks distribution, checks the selected emulator, verifies the staged file in `DCIM/PureLabsResearch` and records the clip slug before dispatch. Re-rendering or reconnecting does not reset this record.
- **The active Android window is unclear** means the reader could not identify one current focus entry. Check Main, foreground app, dialogs and the native screen. A different Android build or UI language can prevent recognition. Treat an ambiguous result as potentially submitted. Never clear receipts to force another attempt.
- Running `./venv/bin/python -m autopilot.tiktok` without action flags lists local handoff states. **Opened on Main** records handoff. **Published** means TikTok showed a recognized success message. **Unconfirmed** requires native inspection. None supplies a verified public URL.

### Queue, recovery and maintenance

**Manage queue** shows the latest 100 entries by scheduled time. Blank time means now. Local date/time input becomes a Unix timestamp. UTC activity logs retain a separate event history. The worker polls about every two seconds and claims one due task per device. Different devices can run in parallel. A per-serial lock is shared with immediate actions and USB creative capture.

- **Queued → Running → Completed** is the ordinary path. A progressive plan requeues the next day through day 14 and skips catch-up bursts. Immediate Mobile Bot actions run as background tasks outside this durable queue.
- **Cancel** marks work cancelled. The current operation can finish before the next cancellation check. **Failed** and **Interrupted** need manual review. Startup marks leftover running queue entries interrupted. Check the app before rescheduling. The legacy **Awaiting VPN** state has a resume control but does not enable general emulator automation.
- If ADB is missing, check USB authorization and the project environment. `mobile_bot/setup_adb.py` provisions the bundled executable during installation. For a launch failure, inspect the UTC session log and check the engine installation. Chromium can use installed Chrome if the Playwright binary is missing. Camoufox attempts the `camoucat` import first.
- Maintain the views in `dashboard/fleet.html`, `dashboard/antidetect.html`, `dashboard/mobile.html` and `dashboard/studio.js`. Browser persistence and execution live in `antidetect/profile_manager.py`, `session_helpers.py` and `workflow_builder.py`. Device discovery, routes and execution live in `mobile_bot/device_manager.py`, `api.py`, `scheduler.py` and `social_actions.py`. Keep `autopilot/tiktok.py`, `mobile_bot/brand_share.py` and `mobile_bot/main_controls.py` in sync when changing the fixed catalog or screen checks.
- Regression coverage includes `test_antidetect.py`, `test_private_qa.py`, `test_mobile.py`, `test_turnkey.py`, `test_hardening.py`, `test_brand_share.py`, `test_main_controls.py` and `test_tiktok.py`. Browser-isolation tests need the browser engine. The real OCR fixture uses a macOS font. Keep posting and messaging tests on simulated screens and mocked transports.

## Settings and integrations

Open **Settings** at [127.0.0.1:8000/settings](http://127.0.0.1:8000/settings). Select a service in the left column or use the **Service** menu on a narrow screen. A deep link such as `/settings#key-SITE_HOST` opens the relevant panel. There are **15 panels, 38 editable fields and 13 connection checks**. Most workflows need only a subset. Leave unused integrations blank.

### Save, test and interpret a result

1. Enter the destination and its credentials together. **Show** reveals only the text currently being typed. Saved secrets appear as empty fields with a placeholder. Leave them untouched to keep them. Use **Clear**, then save, to remove a secret. **Undo** cancels a pending clear.
2. **Save all keys** writes all changed panels together. **Save & test** in a panel writes that panel's pending fields before probing its service. A failed probe leaves those changes saved. **Saved locally** confirms a file write.
3. **Connection checks** takes you to setup if required fields are missing or flagged as edited. With saved fields, select an individual test or **Test All**. The latter requires a clean form, skips unconfigured accounts and runs up to two probes at once. It includes local tools. Save first, especially after changing the Ollama address. The individual connection list can still check the previously saved Ollama address.
4. Read the detail and latency for each result. Blue indicates configuration or readiness to test, green a successful probe, red a problem, orange unsaved changes and gray optional setup. Read individual results for groups such as Verification. Probes live in the open page's memory. Saving or reloading clears prior results.

The sidebar's **System health → Check** runs only Ollama, ADB, Playwright and Camoufox. Its background monitor separately uses the simulated and real device-list endpoints about every 15 seconds to show server and Android availability. A responsive dashboard alone says nothing about mail, indexing or publication.

### What the files control

`dashboard/settings.py::bootstrap` runs at server startup and before saving. It creates the repo-root `.env` with empty field names and `seo_engine/config.json` with the defaults from [config.example.json](seo_engine/config.example.json) plus empty UI fields. It leaves existing file contents intact, rejects symlinks at these two paths and sets their mode to `0600`. A changed example file does not migrate existing settings.

[seo_engine/store.py](seo_engine/store.py) resolves settings afresh on each call. Later **nonempty** values win in this order.

1. `seo_engine/config.json` — local base values and typed defaults.
2. `data/seo-config.json` — optional local JSON overrides, useful for arrays.
3. `.env` — values saved through Settings, read with dotenv interpolation off.
4. The dashboard process environment — highest priority. A LaunchAgent may have different environment variables from an interactive shell. A running process needs a restart to inherit a changed launch environment.

JSON keys and environment names are normalized to uppercase. Legacy aliases map `WP_SITE` → `WP_URL`, `TARGET_DOMAIN` → `IMAP_TARGET_DOMAIN`, and `GOOGLE_SERVICE_ACCOUNT_JSON` → `GOOGLE_INDEXING_JSON_PATH`. Avoid setting both spellings. Empty strings, empty lists, zero and false JSON values do not mask a lower layer. Keep lists as JSON arrays. Environment strings are not parsed into lists.

**Credential handling.** The files contain plaintext. Keep them, service account files, local browser profiles, databases and backups private. Use the same owner-only permissions for manually supplied files. Avoid printing `store.settings()` because it merges the entire nonempty process environment. The dashboard returns only the allowlisted fields. It blanks values ending in `_KEY`, `_PASSWORD`, `_TOKEN`, `_ENDPOINT` or `_PROXY`, plus `WEBHOOK_URL`, `GOOGLE_INDEXING_JSON_PATH`, `PROXY_URL`, `WP_COM_CLIENT_ID` and `WP_COM_CLIENT_SECRET`. Other fields, including mailbox names and ordinary site URLs, are visible. Never put credentials in those fields.

**Save contract.** `GET /api/settings` returns `groups` and `fields`. Each field carries `secret`, `configured` and `value`. `POST /api/settings` accepts a partial JSON object of string values. Use canonical names, single lines and at most 4,096 characters per value. The server strips surrounding whitespace on ordinary fields and the CapSolver key. Other secret whitespace is preserved or rejected by field validation. Writes use a process lock, temporary file, round-trip comparison, precedence checks and atomic replacement. Invalid input rejects the patch as a unit.

- **Overridden** means a higher-priority setting, alias or fallback would defeat the proposed value or secret removal. Resolve the duplicate at its source. Clearing an ordinary field can expose a lower-priority value.
- **Re-enter the credential** protects changes of WordPress site, IMAP or SMTP host and SMS provider when a saved credential could otherwise be reused. Clear the old credential first or replace it alongside the destination. Check Ghost, webhook and media endpoints manually before reusing credentials or uploading media.
- A saved setting can affect the next queued job. Inspect active schedules and pending work before changing a production destination. Removing a local token does not revoke it at the provider.

### Service directory

| Panel and fields | Purpose and operating limits |
| --- | --- |
| Open PageRank · `OPEN_PAGERANK_API_KEY` | Use the raw key. The account test reads usage and validates quota counts. An exhausted quota can return a failed check even after successful authentication. Live authority lookups consume domain quota. An address error refers to the registered public IPv4, which can change with the VPN. A domain missing from the provider's data has no verified score. |
| Local AI · `OLLAMA_URL`, `OLLAMA_MODEL` | Defaults to `http://localhost:11434`. The form allows loopback HTTP or HTTPS. The client normalizes a trailing `/api`. The test reads `/api/tags` and can succeed with zero models. Check the installed model name and try a private draft before relying on generation. Autopilot private drafts require plain HTTP loopback at the standard API path and an eligible installed completion model. |
| Inbox · `IMAP_HOST`, `IMAP_USER`, `IMAP_PASSWORD`, `IMAP_TARGET_DOMAIN` | The test signs in with TLS on 993 and selects INBOX read-only. Confirmation workflows separately require an allowed exact domain. They inspect up to the newest 30 qualifying unread messages under 1,000,000 bytes using BODY.PEEK. Following a confirmation link can affect the remote account. |
| Mail delivery · `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Enter a bare authorized sender address. Port 465 uses implicit TLS. Other ports use STARTTLS, normally 587. The test authenticates only. Actual delivery occurs through `outreach_crm/mailer.py`. Check sender authorization separately. For Gmail, the dashboard suggests `imap.gmail.com`, `smtp.gmail.com` and an app password. |
| Indexing · `SITE_HOST`, `INDEXNOW_KEY`, `GOOGLE_INDEXING_JSON_PATH` | The host must match the public site. Use a bare DNS name, as for the mail hosts and confirmation domain. The IndexNow key takes 8–128 ASCII letters, numbers or hyphens. Serve just the key at `https://<host>/<key>.txt`. The check requires public DNS, HTTPS 200 without redirects, at most 512 bytes and exact content apart from trailing line breaks. It submits no URLs. |
| DataForSEO · `DATAFORSEO_LOGIN`, `DATAFORSEO_PASSWORD` | The Settings test queries account data. Live paid searches, keyword metrics and backlink reports can consume credit, sometimes through multiple calls. Leave these fields blank for a free-only installation. |
| 5sim · `SMS_API_PROVIDER`, `SMS_API_KEY` | Optional account profile check. Accepts `5sim` or `fivesim`, defaulting to `5sim`. Checks account identity and a finite balance. No number ordered. |
| Browser proxy · `PROXY_URL`, `HARVEST_PROXY` | Separate settings for profiles that select the saved network and for the research option. The form requires an explicit port and an HTTP, HTTPS or SOCKS5 URL. Other clients may ignore proxy settings. VPN confirmation is separate. |
| WordPress · `WP_URL`, `WP_COM_CLIENT_ID`, `WP_COM_CLIENT_SECRET`, `WP_COM_TOKEN`, `WP_USER`, `WP_APP_PASSWORD` | The HTTPS site address selects the connection method below. The probe checks identity and publishing capability without creating a post. |
| Ghost · `GHOST_URL`, `GHOST_ADMIN_KEY` | Admin API site base and a key with an identifier followed by a colon and 64 hexadecimal characters. The publisher creates a short-lived signed token and requests published status. |
| Telegraph · `TELEGRAPH_TOKEN` | A publish action converts the draft to supported Telegraph nodes and requests a new page. |
| Blogger · `BLOGGER_ID`, `BLOGGER_TOKEN` | Blog ID and bearer token used for a Blogger v3 post with `isDraft=false`. |
| Webhook · `WEBHOOK_URL`, `WEBHOOK_TOKEN` | HTTPS receiver. Sends `title`, `html`, `markdown` and `status` set to `published`. The bearer token is optional at runtime even if the panel indicator expects both fields. The receiver must return JSON containing `url` or `link`. |
| Lip sync · `LIPSYNC_ENDPOINT`, `LIPSYNC_API_KEY` | Only remote processing uploads both video and audio to this HTTPS service. The bearer token is optional. Check privacy and charges first. The response must be an MP4, subject to a 1,000,000,000-byte cap. |
| Verification · `CAPSOLVER_API_KEY`, `2CAPTCHA_API_KEY` | Optional balance checks only. No challenge submitted. A zero balance can still authenticate. A denied key or HTTP 401 alone cannot establish the balance. Masked CapSolver strings are rejected. |

Google indexing is independent of the IndexNow probe. Supply a local path to a private service account file for `google-auth[requests]`. The backend also understands a JSON object or JSON string. It validates the account type and Google token endpoint before requesting indexing authorization. A configured path alone establishes neither file validity nor site permission. Medium uses an authorized desktop browser profile. Ghost, Blogger, Telegraph, Medium, webhook, Google indexing, proxies and the GPU endpoint have no dedicated Settings probe.

### WordPress connection and recovery

1. Enter the final HTTPS site base in **WordPress**. Omit admin and REST paths, query parameters and fragments. A blog hostname ending in `.wordpress.com` selects hosted mode. A custom domain selects the self-hosted connection path in this implementation.
2. For hosted mode, use the site's root URL. In your [WordPress.com application](https://developer.wordpress.com/apps/), register the exact redirect shown by Settings. It is either `http://localhost:8000/api/settings/wordpress/callback` or `http://127.0.0.1:8000/api/settings/wordpress/callback`. Keep the same origin and browser throughout. Enter the numeric client ID and secret. Save edits in other panels first, then choose **Connect WordPress.com** and verify the intended site. An existing site token with `sites posts` access can instead be saved without a Bearer prefix.
3. For self-hosted REST, enter the username and a dedicated application password. The test reads `/wp-json/wp/v2/users/me` at the configured base. The separate XML-RPC publisher uses username and application password credentials. The REST probe cannot verify XML-RPC.
4. Run **Test WordPress**. Both modes require an authenticated positive ID and `publish_posts`. Check redirects, site identity, role and token if this fails. Check public visibility and subscriber delivery settings separately before publishing.

Hosted OAuth uses `seo_engine/wp_oauth.py`. The start request requires the local matching Origin and explicit confirmation. The callback checks a single-use state, HttpOnly session cookie, origin, unchanged site and credential settings, token type, blog identity, returned scope when supplied and publishing permission. Up to 32 pending attempts are held in memory for ten minutes each. Restarting the process, changing origins or letting the session expire requires a fresh connection. The callback strips its query from access logging, clears the cookie and returns to Settings. A successful connection saves the token locally and triggers the capability check.

### Additional configuration and maintenance

These nine keys appear in the example JSON outside the Settings editor.

| Keys | Expected configuration |
| --- | --- |
| `RSS_FEED`, `RSS_HUBS`, `RSS_HUB`, `XMLRPC_ENDPOINTS` | Same-site HTTPS feed and lists of 1–10 HTTPS notification endpoints. RSS uses the single hub fallback when its list is empty. XML-RPC update pings are separate from publishing posts. |
| `PURE_ANALYTICS_CREDENTIALS`, `PURE_GSC_PROPERTY`, `PURE_GA4_PROPERTY_ID` | Optional manual [Google performance sync](#first-party-measurement). Set at least one property and an external service account file path. Keep this separate from the indexing credentials. |
| `CHECK_PROXIES` | JSON list of 1–10 HTTP or HTTPS proxy addresses for the optional first-URL connectivity comparison. |
| `WHISPER_ENGINE`, `WHISPER_MODEL` | Defaults are `openai-whisper` and `base`. The optional `faster-whisper` path first looks for cached weights, then falls back to Whisper. |
| `QWEN_TTS_MODEL` | Model identifier for optional local MLX speech generation. Refer to the example file for the default. |
| `LIPSYNC_COMMAND` | Trusted local executable and arguments with `{video}`, `{audio}` and `{output}` placeholders. CLI mode launches this process with a one-hour timeout. |

The separate SMS and verification adapter modules read process variables directly. The legacy adapter spelling `TWOCAPTCHA_API_KEY` differs from the Settings field `2CAPTCHA_API_KEY`. A successful dashboard probe does not establish that an adapter has configuration or is connected to a workflow. Runtime markers `PURESTUDIO_EXECUTABLE`, `PURESTUDIO_LAUNCH_AGENT` and `ADBUTILS_ADB_PATH` belong to the viewer, supervisor and device manager respectively.

**Adding a service.** Update `GROUPS`, secret classification, validation and credential-destination checks in [dashboard/settings.py](dashboard/settings.py). Add matching labels, panel grouping, prerequisites and test controls in [dashboard/settings.html](dashboard/settings.html). Update defaults and the consuming module. For a probe, implement a read-only branch in `probe()` with redacted errors. `POST /api/settings/test/{service}` returns `ok`, `detail` and `latency_ms` with a 35-second outer timeout. Check `ok` even on HTTP 200. Exercise failures with mocked providers. The focused tests are `test_settings_checks.py`, `test_opr_account.py`, `test_opr_route.py`, `test_wordpress.py`, `test_wp_oauth.py` and `test_publish_indexing.py`.

## Architecture

The browser sends same-origin requests to Uvicorn on `127.0.0.1:8000`. [dashboard/app.py](dashboard/app.py) registers FastAPI routes, owns the process lifecycle and handles the original video jobs. Each feature module owns its validation and storage. Most database helpers open a fresh SQLite connection, return dictionaries and commit on success. Background work runs inside this process. There is no separate broker, hosted scheduler or requirement for a Node server.

```mermaid
flowchart TD
  UI["Browser or menu bar viewer"] --> API["FastAPI and request validation"]
  API --> Reads["Immediate reads and actions"]
  API --> Queues["SQLite plans, queues and claims"]
  API --> Tasks["In-process render and device tasks"]
  Queues --> Workers["Seven background workers"]
  Reads --> Providers["Local tools, devices and external services"]
  Tasks --> Providers
  Workers --> Providers
  Providers --> Evidence["Receipts, logs, reports and files"]
  Evidence --> UI
```

| Layer | Source | What to change there |
| --- | --- | --- |
| Entry and supervision | [start.sh](start.sh), [restart_dashboard.command](restart_dashboard.command), [enable_autopilot.command](enable_autopilot.command), [menubar_app.py](menubar_app.py) | Startup, working directory, power assertion, health and lifecycle. |
| UI shell | [shell.js](dashboard/shell.js), [style.css](dashboard/style.css) | Navigation, status, keyboard shortcut, request headers, panel selection and reusable controls. |
| Main views | [autopilot](dashboard/autopilot.html), [growth](dashboard/growth.html), [studio](dashboard/studio.html), [fleet](dashboard/fleet.html), [intelligence](dashboard/intelligence.html), [settings](dashboard/settings.html) | HTML and inline JavaScript. Workspaces also compose detailed editors. |
| Research workspace | [research.js](dashboard/research.js), [research.css](dashboard/research.css), [reports.js](dashboard/reports.js), [trial.js](dashboard/trial.js), [keywords.js](dashboard/keywords.js), [writing.js](dashboard/writing.js), [perception.js](dashboard/perception.js) | Report navigation, layout and HTML export, local lookup, charts, comparison filters, extraction rules, publisher decisions, keyword lists, draft review and brand panels. |
| Local report controls | [enterprise.js](dashboard/enterprise.js), [enterprise.css](dashboard/enterprise.css), [positions.js](dashboard/positions.js), [portable.html](dashboard/portable.html) | Action Center, saved crawl comparisons, review decisions, channel charts, organic export preview and the separate offline dashboard. |
| Admin Studio commands | [suite-bridge.js](dashboard/suite-bridge.js), [intelligence.py](dashboard/intelligence.py) | The browser transfers a private MessagePort to the selected `https://getpurelabs.com` tab. Keep the protocol, action allowlist and response shape aligned with `createSuiteBridge` in the separate Admin Studio client's `admin-studio.js`. |
| Detailed editors | [seo](dashboard/seo.html), [audit](dashboard/audit.html), [outreach](dashboard/outreach.html), [ads](dashboard/ads.html), [video](dashboard/video.html), [mobile](dashboard/mobile.html), [antidetect](dashboard/antidetect.html), [studio.js](dashboard/studio.js) | Complete tool forms and shared behavior. Check script tags before assuming which file handles a button. |
| Controllers | [dashboard](dashboard/), [autopilot](autopilot/), [seo_engine](seo_engine/), [site_auditor](site_auditor/), [outreach_crm](outreach_crm/), [ad_swipe](ad_swipe/), [video_factory](video_factory/), [mobile_bot](mobile_bot/), [antidetect](antidetect/) | Pydantic inputs, routes, adapters, local storage, locks and background workers. See the [function index](#function-index). |
| QA | [verify_routes.py](verify_routes.py) and root `test_*.py` | Integration checks, generated fixtures, provider doubles and route coverage. [PURESTUDIO_AUDIT.md](PURESTUDIO_AUDIT.md) contains earlier observations. Its original route totals and general emulator note predate newer Fleet features. |

### Browser and server boundaries

- Use one Uvicorn worker. Before initializing services the lifespan holds a nonblocking exclusive `data/dashboard.lock` on the checkout. Startup calls `settings.bootstrap()` and `init_db()`. Shutdown signals workers, cancels the two Autopilot tasks, waits for the others and closes managed browser contexts. Simply importing the app can create directories and the profile database.
- Trusted Host accepts `localhost` and `127.0.0.1`. For writes, an explicit mismatched browser `Origin` is rejected. A missing Origin can still pass the general middleware. WordPress Connect and the TikTok Main action enforce stronger checks. This is a single-user service with no general login barrier. Avoid public binds, tunnels and port forwarding. Anyone with local access could read data or trigger actions.
- The shell adds `X-Proton-VPN-Active` to local `/api/` and `/jobs` requests. Check each handler's actual `vpn`, `confirm`, `dry`, `consent` and eligibility fields. The header alone cannot authorize a job. Scheduled workers run in the server even when the browser is closed.
- Only the seven detailed tools with `?panel=1` allow same-origin frames. Other responses deny framing. HTML, CSS and JS use cache revalidation. Embedded tools inherit the parent fetch wrapper and VPN assertion. `shell.js` maps section names and anchors to visible form groups. Test an embedded panel and the full tool after changing a form ID.
- HTML and JavaScript edits generally need a browser reload. Python, imported configuration and dependency changes can require a controlled restart. Refreshing a page may discard unsaved editor content. A browser timeout after a write is an unknown outcome until checked.

### What runs in the background

The intervals below are approximate waits **after** a worker iteration. Blocking work, retries, device locks, sleep and downtime affect actual start times. Daily limits, due dates and polling intervals are different controls.

| Worker and idle wait | Trigger | How to pause or recover |
| --- | --- | --- |
| [engine.worker](autopilot/engine.py) · 2 s | Queued Autopilot runs or daily plan due. Uses an additional `autopilot.lock`. | Switch off 24/7 for future daily runs. Review interrupted jobs before repeating. |
| [campaigns.worker](autopilot/campaigns.py) · 60 s | Eligible enabled placement plan and five-minute clock. | Turn off backlink discovery or the daily plan. Inspect the last completed check and next due time. |
| [intelligence.worker](dashboard/intelligence.py) · 60 s | Check the daily history capture and branded report plan independently. Both start disabled. | Pause each in its own panel and save. Both follow Toronto time. |
| [intel.worker](seo_engine/intel.py) · 30 s | Active search trackers due for a UTC day. | Stop individual trackers. Previously pending checks become interrupted on restart. |
| [drip_worker](seo_engine/tiered_campaign.py) · 15 s | Due publishing schedule. Can publish and request indexing. | Cancel the schedule in Growth. An interrupted Running row goes to Review. Check publisher dashboards before rescheduling. |
| [index_worker](seo_engine/tiered_campaign.py) · 10 s | A due notification or eligible retry. | Cancel eligible items. Interrupted Sending rows fail for manual review. Check the provider and URL before retrying. |
| [mailer.worker](outreach_crm/mailer.py) · 30 s | Due email sequences. Can send through SMTP. | Stop sequences and record suppressions in Outreach. Interrupted Sending rows go to Review. Check Sent before any decision. |
| [scheduler.worker](mobile_bot/scheduler.py) · 2 s | Due Android tasks, grouped by device. | Cancel eligible tasks in Fleet. Running rows left behind become Interrupted. Inspect the actual app before another action. |

Video background tasks, browser workflows, manual submissions and active crawls have their own lifecycles. A remote publication or sent message cannot be recalled by cancelling local work. A simulation writes local records. A connection check may contact a real provider. PureStudio's daily task, a browser-page timer and an external scheduling service have separate owners.

## Files and browser state

Paths are relative to the checkout unless otherwise stated. Use the same user and working directory for the shell, viewer and LaunchAgent.

| Location | Contents and handling |
| --- | --- |
| `.env`, `seo_engine/config.json`, `data/seo-config.json` | Private settings layers. Only [the example](seo_engine/config.example.json) belongs in Git. Credentials and private key files referenced by path may also live outside the checkout. |
| `data/*.sqlite`, `data/browser/profiles.sqlite` | Operational state. Keep databases, possible SQLite sidecar files and associated media together. |
| `data/browser/<id>/` | Persistent browser state, logins and workflow screenshots. Treat this folder as confidential. |
| `data/raw_videos/`, `data/audio/`, `data/processed_videos/`, `data/ad_vault/`, `data/research_shorts/` | Inputs, reference recordings, outputs, subtitles, creative assets, receipts and educational exports. A jobs row alone cannot recreate a missing video. |
| `data/dashboard-server.log` | Local server and worker output under the Mac launcher. May include URLs, account context or failures. Sanitize before sharing. |
| `data/dashboard.lock`, `data/autopilot.lock`, `data/distribution.lock` | Kernel-held advisory locks. A filename remaining after exit does not prove the lock is held. Never remove a live lock to get around a busy warning. |
| `venv/`, `assets/`, `build/PureStudio.app/` | Interpreter and generated launcher assets. The bundle references this machine's paths. Rebuild after moving. Inspect `git status` before staging generated icons. |
| Report layouts | The three slots occupy `localStorage` keys `purestudio.report.layout.v1.1` through `purestudio.report.layout.v1.3` per origin. They preserve selected sections, order, metric detail and row limits. |
| SEO Intelligence files | Confirmed server imports persist normalized rows or aggregate counts under `data/`. Keyword lists live in `localStorage["purestudio.keywords.v1.getpurelabs.com"]` for the current origin. The writing editor has no saved draft store. Original files and downloaded reports may contain private queries or URLs. Store them outside Git. The pairing channel exists only in the active tabs. |
| Browser storage | `localStorage["purelabs.vpn"]` persists the desktop confirmation. `sessionStorage["pure.remix"]` transfers an edit to the timeline in the same tab and is consumed by the recipient. Other in-progress fields may exist only in page memory. |

## SQLite schema

The following private databases live under the configured data root. Back them up with SQLite's backup API or stop writers before copying the files and sidecars. Each module creates its own schema on first write.

| Database | Data model |
| --- | --- |
| `paired_google.sqlite` | `captures` is keyed by id, deduplicated by digest, with received time, reporting end day, totals and validated payload. Latest 90. |
| `reference_index.sqlite` | `imports` receipts and `refs` keyed by property, source and target. Empty target denotes unknown. Optional `keywords` FTS5 and `checkpoint` mark text index freshness. |
| `reference_watch.sqlite` | `pending` stores selected references. `reviews` stores observed proof and retry windows separately from earned edges. |
| `local_answers.sqlite` | `config` pins a local model. `runs` identifies attempts. `samples` records per-question outcomes. |
| `experiment-daily.sqlite` | `study` holds the validated daily observation grid and date settings for one study. |
| `bing_performance.sqlite` | `imports` is unique on start, end and kind. `counts` keys each report, URL and day. |
| `intelligence-events.sqlite` | `events` contains id, recorded, operation, http and duration_ms. |
| Audit store | The new `pages.render_delta` JSON stores comparison evidence only for eligible rendered pages. Existing rows default to an empty object. |


The inventory below describes a **fresh schema after all features have initialized**. Twenty-four databases contain 74 application tables and nine explicit indexes, apart from SQLite's automatic uniqueness indexes. Many objects appear lazily on the first request, check or worker tick. A missing unused table can be normal. Production table creation is spread across modules. There is no single migration runner.

```mermaid
flowchart LR
  Plan["plan + growth_options + placement_plan"] --> Runs["runs"]
  Runs -->|audit_id| Audit["audits"]
  Audit --> Pages["pages + links"]
  Audit --> Checkpoint["audit_checkpoints"]
  Runs -->|videos| Jobs["jobs + files"]
  Plan --> Clock["campaign_clock"]
  Clock --> Review["publisher_review"]
  Clock --> Activity["campaign_passes"]
  Clock --> Baseline["campaign_baseline"]
  Clock --> Evidence["earned_edges + link_visits"]
  Prospects["prospects"] --> Checks["link_checks"]
  Checks --> Evidence
  Evidence --> History["link_history"]
  Review --> ChecksForInvites["publisher_checks"]
  Evidence --> IndexPages["index_pages + index_anchors"]
  Prospects --> Seq["sequences"]
  Campaigns["campaigns"] --> Drips["drips"]
  Campaigns --> Placements["placements"]
  Placements --> Drafts["drafts"]
  Drafts --> Publications["publications"]
  Publications --> Index["indexing_queue"]
```

Arrows describe application relationships or data flow. The DDL declares no foreign keys. SQLite does not enforce cross-file relationships or cascade cleanup. Keep IDs stable during migrations. Some ID fields contain opaque text. Numeric `due` values, `runs.created` and `queue.scheduled` use Unix seconds. The calendar stores `wp_calendar.due` as ISO 8601 text. SQLite `CURRENT_TIMESTAMP` is UTC. Other text fields can be ISO timestamps, dates, or provider-specific values. Compare like units and time zones.

### Schedule and run ledger

**`data/autopilot.sqlite`** · 8 tables

| Table | Purpose and relationships | Definition |
| --- | --- | --- |
| `campaign_clock` | Five-minute clock. Stores the run window, last note, search rotation, consecutive failures and next permitted public search time. | [autopilot/campaigns.py](autopilot/campaigns.py) |
| `campaign_passes` | Seven-day campaign activity ledger. Review completed passes separately from verified publisher outcomes. | [autopilot/campaigns.py](autopilot/campaigns.py) |
| `campaign_baseline` | Snapshot of previous direct publishers. Table existence records initialization even with zero rows. | [autopilot/campaigns.py](autopilot/campaigns.py) |
| `publisher_review` | Candidate site, public URL, search topic, first-seen Unix time and priority from 0 to 3. Only scores 2 and 3 enter review. Separate from placement evidence. | [autopilot/campaigns.py](autopilot/campaigns.py) |
| `growth_options` | Per-site authority, private drafting and change notification switches for plan 1. | [autopilot/engine.py](autopilot/engine.py) |
| `placement_plan` | Presence of the matching target opts the active plan into citation checks. | [autopilot/engine.py](autopilot/engine.py) |
| `plan` | Single daily plan. Keywords are a JSON array. A disabled plan has no due time. | [autopilot/engine.py](autopilot/engine.py) |
| `runs` | Run ID and state, ordered JSON keywords, optional source, messages containing text and href, audit reference and video results. | [autopilot/engine.py](autopilot/engine.py) |

<details>
<summary>Show exact columns, defaults, keys and indexes for autopilot.sqlite</summary>

```sql
CREATE TABLE campaign_clock (
  id INTEGER PRIMARY KEY CHECK(id=1),
  due INTEGER,
  started INTEGER,
  finished INTEGER,
  note TEXT,
  rotation INTEGER,
  search_after INTEGER NOT NULL DEFAULT 0,
  failures INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE campaign_passes (
  started INTEGER PRIMARY KEY, finished INTEGER, engine TEXT, country TEXT,
  searches INTEGER, empty INTEGER, checked_sources INTEGER, extra_targets INTEGER,
  new_publishers INTEGER, invitation_checks INTEGER, invitation_matches INTEGER,
  search_state TEXT, note TEXT, placement_checks INTEGER NULL
);

CREATE TABLE campaign_baseline (
  domain TEXT PRIMARY KEY
);

CREATE TABLE publisher_review (
  domain TEXT PRIMARY KEY,
  url TEXT NOT NULL,
  topic TEXT NOT NULL,
  found INTEGER NOT NULL,
  priority INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE growth_options (
  id INTEGER PRIMARY KEY CHECK(id=1),
  target TEXT NOT NULL,
  authority INTEGER NOT NULL,
  drafts INTEGER NOT NULL,
  indexnow INTEGER NOT NULL
);

CREATE TABLE placement_plan (
  id INTEGER PRIMARY KEY CHECK(id=1),
  target TEXT NOT NULL
);

CREATE TABLE plan (
  id INTEGER PRIMARY KEY,
  target TEXT,
  keywords TEXT,
  enabled INTEGER,
  due INTEGER
);

CREATE TABLE runs (
  id INTEGER PRIMARY KEY,
  kind TEXT,
  target TEXT,
  keywords TEXT,
  url TEXT,
  state TEXT DEFAULT 'Queued',
  created INTEGER,
  messages TEXT DEFAULT '[]',
  audit_id INTEGER,
  videos TEXT DEFAULT '[]'
);

```

</details>

### Research, content and provider delivery

**`data/seo.sqlite`** · 19 tables

| Table | Purpose and relationships | Definition |
| --- | --- | --- |
| `ai_answer_evidence` | One reviewed public answer per canonical answer URL. Source URLs are JSON. The `ai_answer_recent` index orders observations by timestamp and answer URL. | [seo_engine/ai_visibility.py](seo_engine/ai_visibility.py) |
| `audit_notifications` | Latest recorded audit notification per public URL. See page_changes.py for deduplication. | [autopilot/page_changes.py](autopilot/page_changes.py) |
| `authority_watch` | Authority outcome by domain and UTC day. | [autopilot/authority_watch.py](autopilot/authority_watch.py) |
| `campaigns` | Campaign topic and model. A parent for planned placements and the scheduled drip. | [seo_engine/tiered_campaign.py](seo_engine/tiered_campaign.py) |
| `domains` | Domain opportunity per keyword, category and URL, with latest status. | [seo_engine/domain_research.py](seo_engine/domain_research.py) |
| `drafts` | Article title, meta, Markdown body and origin. Preserve the integer ID after publication. | [seo_engine/store.py](seo_engine/store.py) |
| `drips` | One scheduled job per campaign. Config is serialized input. Review detail when execution stops. | [seo_engine/tiered_campaign.py](seo_engine/tiered_campaign.py) |
| `events` | SEO activity stream, including publication and provider messages. | [seo_engine/store.py](seo_engine/store.py) |
| `harvest` | Public target URL with its discovery query. | [seo_engine/domain_research.py](seo_engine/domain_research.py) |
| `indexing_queue` | One notification state machine per provider and URL, including retry count, due time and response detail. | [seo_engine/tiered_campaign.py](seo_engine/tiered_campaign.py) |
| `indexnow_pending` | Outstanding sitemap changes for a site root and related crawl. Preserve until reconciled. | [autopilot/page_changes.py](autopilot/page_changes.py) |
| `intel_cache` | Cached provider result keyed by the serialized request identity. | [seo_engine/intel.py](seo_engine/intel.py) |
| `placements` | Plan rows. Parent references another placement, draft references drafts.id. Discovery is tracked separately. | [seo_engine/tiered_campaign.py](seo_engine/tiered_campaign.py) |
| `positions` | One ranking observation per tracker and day. Tracker points to trackers.id. | [seo_engine/intel.py](seo_engine/intel.py) |
| `private_drafts` | Daily local drafting claim. Reconcile with drafts before clearing any interrupted work. | [autopilot/private_drafts.py](autopilot/private_drafts.py) |
| `publications` | One recorded public destination per draft and platform. A remote publish may precede this local receipt. | [seo_engine/store.py](seo_engine/store.py) |
| `research` | Saved research value, deduplicated by term and result kind. | [seo_engine/store.py](seo_engine/store.py) |
| `trackers` | Tracker identity includes engine, market and device. Active status is separate from last attempt or error. | [seo_engine/intel.py](seo_engine/intel.py) |
| `wp_calendar` | Durable WordPress slot claim and remote post identity, scheduled UTC date and serialized receipt. | [autopilot/wp_calendar.py](autopilot/wp_calendar.py) |

<details>
<summary>Show exact columns, defaults, keys and indexes for seo.sqlite</summary>

```sql
CREATE TABLE ai_answer_evidence (
  answer_url TEXT PRIMARY KEY,
  provider TEXT NOT NULL,
  prompt TEXT NOT NULL,
  cited_urls TEXT NOT NULL,
  mentioned INTEGER NOT NULL CHECK(mentioned IN (0,1)),
  observed_at TEXT NOT NULL
);

CREATE INDEX ai_answer_recent ON ai_answer_evidence(observed_at DESC,answer_url);

CREATE INDEX ai_answer_pair ON ai_answer_evidence(provider, prompt COLLATE NOCASE, observed_at DESC);

CREATE TABLE audit_notifications (
  url TEXT PRIMARY KEY,
  audit INTEGER NOT NULL
);

CREATE TABLE authority_watch (
  domain TEXT,
  day TEXT,
  status TEXT,
  PRIMARY KEY(domain, day)
);

CREATE TABLE campaigns (
  id INTEGER PRIMARY KEY,
  keyword TEXT,
  model TEXT
);

CREATE TABLE domains (
  keyword TEXT,
  kind TEXT,
  url TEXT,
  status TEXT,
  checked TEXT DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(keyword,kind,url)
);

CREATE TABLE drafts (
  id INTEGER PRIMARY KEY,
  keyword TEXT,
  title TEXT,
  meta TEXT,
  body TEXT,
  source TEXT
);

CREATE TABLE drips (
  campaign INTEGER PRIMARY KEY,
  config TEXT,
  due INTEGER,
  state TEXT,
  detail TEXT DEFAULT ''
);

CREATE TABLE events (
  at TEXT DEFAULT CURRENT_TIMESTAMP,
  action TEXT,
  message TEXT
);

CREATE TABLE harvest (
  url TEXT PRIMARY KEY,
  query TEXT,
  found TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE indexing_queue (
  id INTEGER PRIMARY KEY,
  provider TEXT,
  url TEXT,
  state TEXT DEFAULT 'Queued',
  attempts INTEGER DEFAULT 0,
  due INTEGER,
  detail TEXT DEFAULT '',
  updated TEXT DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(provider,url)
);

CREATE TABLE indexnow_pending (
  root TEXT PRIMARY KEY,
  audit INTEGER NOT NULL,
  changes TEXT NOT NULL
);

CREATE TABLE intel_cache (
  request TEXT PRIMARY KEY,
  payload TEXT,
  saved TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE placements (
  id INTEGER PRIMARY KEY,
  campaign INTEGER,
  tier INTEGER,
  platform TEXT,
  parent INTEGER,
  draft INTEGER,
  discovery TEXT DEFAULT ''
);

CREATE TABLE positions (
  tracker INTEGER,
  day TEXT,
  position INTEGER,
  url TEXT,
  PRIMARY KEY(tracker,day)
);

CREATE TABLE private_drafts (
  day TEXT PRIMARY KEY,
  topic TEXT
);

CREATE TABLE publications (
  draft INTEGER,
  platform TEXT,
  url TEXT,
  UNIQUE(draft,platform)
);

CREATE TABLE research (
  keyword TEXT,
  kind TEXT,
  value TEXT,
  UNIQUE(keyword,kind,value)
);

CREATE TABLE trackers (
  id INTEGER PRIMARY KEY,
  domain TEXT,
  keyword TEXT,
  country TEXT,
  device TEXT,
  active INTEGER DEFAULT 1,
  attempted TEXT,
  error TEXT,
  engine TEXT NOT NULL DEFAULT 'dataforseo',
  vpn_confirmed INTEGER DEFAULT 0,
  UNIQUE(domain,keyword,country,device,engine)
);

CREATE TABLE wp_calendar (
  slot TEXT PRIMARY KEY,
  site_id INTEGER NOT NULL,
  post_id INTEGER UNIQUE,
  due TEXT,
  receipt TEXT,
  claimed TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

```

</details>

### Imported backlink evidence

**`data/link_intersect.sqlite`** · 2 tables

| Table | Purpose and relationships | Definition |
| --- | --- | --- |
| `imported_links` | One row per source and target pair across exports. Reimport updates restrictions, reported loss and last observation. Omission alone leaves a pair unchanged. | [seo_engine/link_intersect.py](seo_engine/link_intersect.py) |
| `link_imports` | Import receipts and changes reported by the supplied files. Independent verification lives in `outreach.sqlite`. | [seo_engine/link_intersect.py](seo_engine/link_intersect.py) |

<details>
<summary>Show exact columns, defaults, keys and indexes for link_intersect.sqlite</summary>

```sql
CREATE TABLE imported_links (
  source TEXT,
  target TEXT,
  publisher TEXT,
  destination TEXT,
  rel TEXT,
  lost INTEGER,
  first_seen TEXT,
  last_seen TEXT,
  PRIMARY KEY(source,target)
);

CREATE TABLE link_imports (
  id INTEGER PRIMARY KEY,
  observed_at TEXT,
  imported INTEGER,
  duplicates INTEGER,
  skipped INTEGER,
  restricted INTEGER,
  new INTEGER,
  reported_lost INTEGER,
  recovered INTEGER,
  changed INTEGER
);
```

</details>

### Imported Search Console performance

**`data/search-console.sqlite`** · 2 tables

| Table | Purpose and relationships | Definition |
| --- | --- | --- |
| `reports` | Latest import time and JSON period labels for each dimension. | [seo_engine/search_console.py](seo_engine/search_console.py) |
| `performance` | JSON measurements per page or query. The importer replaces one dimension and its report metadata in one transaction. | [seo_engine/search_console.py](seo_engine/search_console.py) |

<details>
<summary>Show exact columns, defaults, keys and indexes for search-console.sqlite</summary>

```sql
CREATE TABLE reports (
  kind TEXT PRIMARY KEY,
  imported_at TEXT NOT NULL,
  labels TEXT NOT NULL
);

CREATE TABLE performance (
  kind TEXT,
  name TEXT,
  measures TEXT NOT NULL,
  PRIMARY KEY(kind,name)
);
```

</details>

### Local rank history

**`data/organic.sqlite`** · 1 table

[Rank imports](seo_engine/organic_intel.py) retain one observation per market, search depth, query and day. `position` is nullable for measured absence. Feature labels are pipe-separated. The optional competitor position and URL describe one other observed result.

```sql
CREATE TABLE ranks (
  keyword TEXT, engine TEXT, country TEXT, location TEXT, device TEXT,
  depth INTEGER, day TEXT, position INTEGER, url TEXT, features TEXT,
  competitor_url TEXT, competitor_position INTEGER,
  PRIMARY KEY(keyword,engine,country,location,device,depth,day)
) WITHOUT ROWID;
```

### Manual Analytics sync

**`data/first_party.sqlite`** · 1 table

[First-party reports](seo_engine/first_party.py) store the latest successful JSON result by source (`gsc` or `ga4`), property identifier and UTC update time separately from Search Console CSV imports. Treat cached queries and metrics as confidential.

```sql
CREATE TABLE reports (
  source TEXT PRIMARY KEY, property TEXT, updated TEXT, payload TEXT
);
```

### Research comparisons and editorial records

Each of these five databases has one application table. The write handlers initialize their own local tables. The SQL below groups independent definitions by file. Use the application for writes.

| File | Evidence stored | Reader and writer |
| --- | --- | --- |
| `data/competitive.sqlite` | One observation per market, day, keyword and domain. Absent positions are SQL NULL. Optional imported metrics describe the supplied sample. | [competitive.py](seo_engine/competitive.py) |
| `data/market-trends.sqlite` | Monthly channel counts, uniquely keyed by source, country, device, month, domain and channel. | [market_trends.py](seo_engine/market_trends.py) |
| `data/perception.sqlite` | Up to 50,000 public answers. Evidence is a JSON list of normalized brand rows per answer. | [perception.py](seo_engine/perception.py) |
| `data/public_traffic.sqlite` | Latest combined log sample, aggregated to request counts. | [log_analytics.py](seo_engine/log_analytics.py) |
| `data/editorial.sqlite` | Manual editorial event history, parent grouping and deadlines. Preserve this file during migration to retain exclusions. | [publisher_register.py](autopilot/publisher_register.py) |

```sql
-- competitive.sqlite
CREATE TABLE observations (
  source TEXT, channel TEXT, engine TEXT, country TEXT, location TEXT,
  device TEXT, depth INTEGER, day TEXT, keyword TEXT, domain TEXT,
  position INTEGER, url TEXT, volume INTEGER, difficulty REAL, cpc REAL,
  currency TEXT, intent TEXT, headline TEXT,
  PRIMARY KEY(source,channel,engine,country,location,device,depth,day,keyword,domain),
  UNIQUE(source,channel,engine,country,location,device,depth,day,keyword,position)
) WITHOUT ROWID;

-- market-trends.sqlite
CREATE TABLE traffic (
  source TEXT, country TEXT, device TEXT, month TEXT, domain TEXT, channel TEXT,
  visits INTEGER NOT NULL, PRIMARY KEY(source,country,device,month,domain,channel)
) WITHOUT ROWID;

-- perception.sqlite
CREATE TABLE panels (
  answer_url TEXT PRIMARY KEY, observed_at TEXT NOT NULL, evidence TEXT NOT NULL
);
CREATE INDEX panel_date ON panels(observed_at DESC, answer_url);

-- public_traffic.sqlite
CREATE TABLE counts (
  day TEXT, path TEXT, status INTEGER, bot TEXT, n INTEGER,
  PRIMARY KEY(day,path,status,bot)
);

-- editorial.sqlite
CREATE TABLE decisions (
  id INTEGER PRIMARY KEY, publisher TEXT NOT NULL, organization TEXT NOT NULL,
  state TEXT NOT NULL, due TEXT NOT NULL, logged TEXT NOT NULL
);
CREATE INDEX by_org ON decisions(organization,id);
CREATE INDEX by_domain ON decisions(publisher);
```

### Publisher review labels

[Backlink Audit](seo_engine/link_audit.py) combines exact imported pairs with saved HTML evidence. A first import within seven days is a newly **imported** pair. Confirmed missing links require a previously seen link and absence on two UTC dates. Reclaim checks also flag recent links pointing to a recent 404 or 410. Fresh HTML wins for restrictions. Review repeated anchors and template patterns before drawing conclusions. Each table previews up to 1,000 rows. **Find publisher evidence** also searches the full set of eligible pairs loaded by the audit. Leave the search empty to browse all publishers, or type part of a domain. **Matching pairs** shows up to 200 per page. The publisher picker follows that page. Refresh returns to the overview. Other tables always show the site's overall report. A blank observed restriction field can mean missing evidence. Check the observation state before counting a link.

`data/link_audit.sqlite` stores one editable label per site and external publisher. Use **Remove label** to clear it. The separate [editorial register](#publisher-decisions) retains permanent exclusions. No search engine receives these labels.

```sql
CREATE TABLE decisions(
    domain TEXT NOT NULL, publisher TEXT NOT NULL, decision TEXT NOT NULL,
    updated TEXT NOT NULL, PRIMARY KEY(domain,publisher));
```

### Channel measurements and report history

Each file below is independent. The [social and map importer](seo_engine/channel_intel.py) stores one cell per key. Missing impressions and measured out-of-depth map positions use SQL NULL. The [history worker](seo_engine/pulse.py) stores JSON settings, aggregate metrics and thresholds alongside the timestamp and Toronto calendar date. The partial unique index permits one daily capture per date alongside manual captures. Page priorities and release comparisons do not create additional tables. Vendor files share `competitive.sqlite`.

```sql
-- data/social-performance.sqlite
CREATE TABLE social(
    date TEXT, source TEXT, platform TEXT, domain TEXT, post_id TEXT,
    channel TEXT, impressions INTEGER, engagements INTEGER NOT NULL,
    PRIMARY KEY(source, platform, domain, channel, date, post_id)) WITHOUT ROWID;

-- data/map-ranks.sqlite
CREATE TABLE maps(
    date TEXT, source TEXT, market TEXT, query TEXT, domain TEXT, size INTEGER NOT NULL,
    row INTEGER, col INTEGER, depth INTEGER NOT NULL, position INTEGER,
    PRIMARY KEY(source, market, query, domain, date, row, col)) WITHOUT ROWID;

-- data/pulse.sqlite
CREATE TABLE settings (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE snapshots(
    id INTEGER PRIMARY KEY, stamp TEXT NOT NULL, day TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('daily','manual')), metrics TEXT NOT NULL,
    thresholds TEXT NOT NULL);
CREATE UNIQUE INDEX one_daily ON snapshots(day) WHERE mode='daily';
```

### Task decisions, prompt tracking and scheduled reports

[Tasks](seo_engine/work_queue.py) append versioned events with JSON evidence. [Prompt Tracking](seo_engine/prompt_tracking.py) stores review schedules and uses existing answer stores for evidence. [Report schedule](seo_engine/report_schedule.py) keeps a JSON plan and immutable HTML copies. Its partial unique index allows one scheduled copy per Toronto date. Retain these private files with the other databases during backup. Web index and SEO experiments read existing stores.

```sql
-- data/work_queue.sqlite
CREATE TABLE events(
    seq INTEGER PRIMARY KEY, id TEXT NOT NULL, version INTEGER NOT NULL,
    stamp TEXT NOT NULL, owner TEXT NOT NULL, due TEXT NOT NULL, state TEXT NOT NULL,
    note TEXT NOT NULL, signal TEXT NOT NULL, evidence TEXT NOT NULL,
    UNIQUE(id,version));

-- data/prompt_tracking.sqlite
CREATE TABLE prompts(
    id INTEGER PRIMARY KEY, provider TEXT NOT NULL, prompt TEXT NOT NULL,
    location TEXT NOT NULL, language TEXT NOT NULL, cohort TEXT NOT NULL,
    cadence_days INTEGER NOT NULL CHECK(cadence_days BETWEEN 1 AND 90),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
    UNIQUE(provider,prompt,location,language));

-- data/report_schedule.sqlite
CREATE TABLE settings(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE reports(
    id TEXT PRIMARY KEY, created TEXT NOT NULL, day TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('manual','scheduled')),
    brand TEXT NOT NULL, title TEXT NOT NULL, sections INTEGER NOT NULL,
    content BLOB NOT NULL);
CREATE UNIQUE INDEX report_per_day ON reports(day) WHERE mode='scheduled';
```

### Crawl snapshots

**`data/audit.sqlite`** · 5 tables

| Table | Purpose and relationships | Definition |
| --- | --- | --- |
| `custom_rules` | JSON rules keyed by the first eligible audit ID. The latest row at or before the audit ID applies to that run. Results use `Custom ·` keys inside `pages.extracted`. | [site_auditor/extraction.py](site_auditor/extraction.py) |
| `audit_checkpoints` | Ordered sitemap and discovery notes for resuming a crawl by audit ID. | [site_auditor/resume.py](site_auditor/resume.py) |
| `audits` | One crawl with serialized options, progress, sitemap size and terminal message. | [site_auditor/report.py](site_auditor/report.py) |
| `links` | Per-audit source to destination relation. Used to calculate incoming references. | [site_auditor/report.py](site_auditor/report.py) |
| `pages` | Per-URL snapshot, including response, headings, metadata, outbound links, content hash, flags, issues and extracted data. The local `quality` JSON holds only versioned diagnostic counts, flags, locale labels and hashed fingerprints. It is omitted from detail and CSV output. | [site_auditor/report.py](site_auditor/report.py) |

<details>
<summary>Show exact columns, defaults, keys and indexes for audit.sqlite</summary>

```sql
CREATE TABLE custom_rules (
  starts_at INTEGER PRIMARY KEY,
  rules TEXT NOT NULL
);

CREATE TABLE audit_checkpoints (
  audit INTEGER PRIMARY KEY,
  sitemap TEXT NOT NULL,
  compared INTEGER NOT NULL,
  notes TEXT NOT NULL
);

CREATE TABLE audits (
  id INTEGER PRIMARY KEY,
  url TEXT,
  created TEXT DEFAULT CURRENT_TIMESTAMP,
  state TEXT DEFAULT 'Running',
  options TEXT,
  checked INTEGER DEFAULT 0,
  sitemap_urls INTEGER DEFAULT 0,
  message TEXT DEFAULT ''
);

CREATE TABLE links (
  audit INTEGER,
  target TEXT,
  source TEXT,
  PRIMARY KEY(audit,target,source)
);

CREATE TABLE pages (
  audit INTEGER,
  url TEXT,
  depth INTEGER,
  status INTEGER,
  final_url TEXT,
  redirects TEXT,
  response_ms INTEGER,
  title TEXT,
  title_length INTEGER,
  description TEXT,
  description_length INTEGER,
  h1 TEXT,
  h2 TEXT,
  canonical TEXT,
  meta_robots TEXT,
  internal TEXT,
  external TEXT,
  missing_alt TEXT,
  json_ld TEXT,
  content_hash TEXT,
  in_sitemap INTEGER,
  inlinks INTEGER,
  orphan INTEGER,
  duplicate INTEGER,
  issues TEXT,
  extracted TEXT DEFAULT '{}',
  quality TEXT DEFAULT '{}',
  PRIMARY KEY(audit,url)
);

CREATE INDEX by_hash ON pages(audit,content_hash);

```

</details>

### Publisher records and citation evidence

**`data/outreach.sqlite`** · 12 tables

| Table | Purpose and relationships | Definition |
| --- | --- | --- |
| `anchor_settings` | Local phrase and threshold for anchor distribution checks. | [outreach_crm/db.py](outreach_crm/db.py) |
| `citations` | Business listing details and most recent text comparison. | [outreach_crm/db.py](outreach_crm/db.py) |
| `earned_edges` | Source and target pair, current classification, timestamp and whether verification ever succeeded. Nullable evidence stores JSON fields `anchor`, `rel` (array) and `robots_restricted` (boolean). | [autopilot/earned.py](autopilot/earned.py) |
| `index_pages` | Last successful parse of a candidate source. | [autopilot/source_index.py](autopilot/source_index.py) |
| `index_anchors` | Latest sampled source–target pairs with publisher, kind and restrictions. Replaced per successful source parse. | [autopilot/source_index.py](autopilot/source_index.py) |
| `link_history` | Exact URL-pair observations and prior evidence for change detection. Retains up to 120 per pair and 60,000 total. The events table shows 500 recent observations. | [seo_engine/link_history.py](seo_engine/link_history.py) |
| `publisher_checks` | Parent publisher reservation, Toronto day, last result, matched phrase and earliest recheck. | [autopilot/publisher_research.py](autopilot/publisher_research.py) |
| `link_checks` | Automatic check by prospect ID, joined only while the matching report still applies. Uses the same nullable evidence format as `earned_edges`. Both tables add the column in place on upgrade. | [autopilot/link_watch.py](autopilot/link_watch.py) |
| `link_visits` | Per-site and URL daily check claim, including the separate earned discovery budget. | [autopilot/link_watch.py](autopilot/link_watch.py) |
| `prospects` | Unique campaign and source URL. Placement URL, target, expected text and report describe a separate verification step. | [outreach_crm/db.py](outreach_crm/db.py) |
| `sequences` | Linked to prospects.id. Persists message bodies, interval, counter, deadline, state and detail. | [outreach_crm/db.py](outreach_crm/db.py) |
| `suppressed` | Case-insensitive email suppression. Maintain institution-level exclusions separately. | [outreach_crm/db.py](outreach_crm/db.py) |

<details>
<summary>Show exact columns, defaults, keys and indexes for outreach.sqlite</summary>

```sql
CREATE TABLE anchor_settings (
  id INTEGER PRIMARY KEY,
  threshold REAL NOT NULL,
  phrase TEXT NOT NULL
);

CREATE TABLE citations (
  url TEXT PRIMARY KEY,
  name TEXT,
  address TEXT,
  phone TEXT,
  report TEXT DEFAULT ''
);

CREATE TABLE earned_edges (
  source TEXT,
  target TEXT,
  result TEXT DEFAULT 'pending',
  checked TEXT DEFAULT '',
  verified INTEGER DEFAULT 0,
  evidence TEXT,
  PRIMARY KEY(source,target)
);

CREATE TABLE index_pages (
  source TEXT PRIMARY KEY,
  checked TEXT NOT NULL
);

CREATE TABLE index_anchors (
  source TEXT, target TEXT, kind TEXT, publisher TEXT, restrictions TEXT,
  PRIMARY KEY(source,target)
);

CREATE TABLE link_history (
  id INTEGER PRIMARY KEY, source TEXT NOT NULL, target TEXT NOT NULL,
  checked TEXT NOT NULL, worker TEXT NOT NULL, result TEXT NOT NULL,
  event TEXT NOT NULL, evidence TEXT, prior_seen TEXT, prior_evidence TEXT,
  first_missing TEXT, confirmed TEXT, known INTEGER NOT NULL,
  UNIQUE(source,target,checked)
);

CREATE TABLE publisher_checks (
  publisher TEXT PRIMARY KEY, url TEXT, origin TEXT, checked INTEGER,
  day TEXT, due INTEGER, state TEXT, topic TEXT, invitation TEXT
);

CREATE TABLE link_checks (
  prospect INTEGER PRIMARY KEY,
  result TEXT,
  checked TEXT,
  report TEXT,
  evidence TEXT
);

CREATE TABLE link_visits (
  site TEXT,
  url TEXT,
  day TEXT,
  PRIMARY KEY(site,url)
);

CREATE TABLE prospects (
  id INTEGER PRIMARY KEY,
  campaign TEXT NOT NULL,
  url TEXT NOT NULL,
  email TEXT COLLATE NOCASE DEFAULT '',
  contacts TEXT DEFAULT '',
  stage TEXT DEFAULT 'Prospect',
  notes TEXT DEFAULT '',
  draft TEXT DEFAULT '',
  placement TEXT DEFAULT '',
  target TEXT DEFAULT '',
  anchor TEXT DEFAULT '',
  report TEXT DEFAULT '',
  UNIQUE(campaign,url)
);

CREATE TABLE sequences (
  id INTEGER PRIMARY KEY,
  prospect INTEGER,
  email TEXT COLLATE NOCASE,
  subject TEXT,
  bodies TEXT,
  days INTEGER,
  due INTEGER,
  sent INTEGER DEFAULT 0,
  state TEXT DEFAULT 'Queued',
  detail TEXT DEFAULT ''
);

CREATE TABLE suppressed (
  email TEXT PRIMARY KEY COLLATE NOCASE
);

CREATE UNIQUE INDEX active_email ON sequences(email) WHERE state IN ('Queued','Sending');

```

</details>

### Swipe File

**`data/ads.sqlite`** · 2 tables

| Table | Purpose and relationships | Definition |
| --- | --- | --- |
| `ads` | Creative identity and source metadata, local media and screenshot references, organization fields, brief and timestamps. | [ad_swipe/api.py](ad_swipe/api.py) |
| `watches` | Case-insensitive brand watch per platform with last check and count. | [ad_swipe/api.py](ad_swipe/api.py) |

<details>
<summary>Show exact columns, defaults, keys and indexes for ads.sqlite</summary>

```sql
CREATE TABLE ads (
  id TEXT PRIMARY KEY,
  platform TEXT,
  brand TEXT,
  source TEXT,
  copy TEXT,
  cta TEXT,
  status TEXT,
  landing TEXT,
  media TEXT,
  shot TEXT,
  board TEXT,
  tags TEXT,
  brief TEXT DEFAULT '',
  saved TEXT DEFAULT CURRENT_TIMESTAMP,
  seen TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE watches (
  id INTEGER PRIMARY KEY,
  platform TEXT,
  brand TEXT COLLATE NOCASE,
  checked TEXT,
  found INTEGER,
  UNIQUE(platform, brand)
);

```

</details>

### Shared video job history

**`data/jobs.sqlite`** · 1 table

| Table | Purpose and relationships | Definition |
| --- | --- | --- |
| `jobs` | One row per output. Log records progress and file identifies the finished asset. The Ready row and file must both exist. | [dashboard/app.py](dashboard/app.py) |

<details>
<summary>Show exact columns, defaults, keys and indexes for jobs.sqlite</summary>

```sql
CREATE TABLE jobs (
  id TEXT PRIMARY KEY,
  status TEXT,
  log TEXT,
  file TEXT
);

```

</details>

### Browser state

**`data/browser/profiles.sqlite`** · 3 tables

| Table | Purpose and relationships | Definition |
| --- | --- | --- |
| `profiles` | Case-insensitive unique profile name. Includes local storage path, network configuration and potentially sensitive credentials. | [antidetect/profile_manager.py](antidetect/profile_manager.py) |
| `sessions` | Profile name and event text in chronological log order. | [antidetect/profile_manager.py](antidetect/profile_manager.py) |
| `workflows` | Named workflow and serialized definition shared by the browser tools. | [antidetect/workflow_builder.py](antidetect/workflow_builder.py) |

<details>
<summary>Show exact columns, defaults, keys and indexes for browser/profiles.sqlite</summary>

```sql
CREATE TABLE profiles (
  id TEXT PRIMARY KEY,
  profile_name TEXT COLLATE NOCASE UNIQUE,
  user_agent TEXT,
  viewport TEXT,
  timezone TEXT,
  locale TEXT,
  storage_dir TEXT UNIQUE,
  notes TEXT,
  engine TEXT DEFAULT 'camoufox',
  proxy_url TEXT,
  proxy_username TEXT,
  proxy_password TEXT,
  sticky_session INTEGER DEFAULT 0,
  network TEXT DEFAULT 'profile'
);

CREATE TABLE sessions (
  at TEXT DEFAULT CURRENT_TIMESTAMP,
  profile_name TEXT,
  message TEXT
);

CREATE TABLE workflows (
  name TEXT PRIMARY KEY,
  payload TEXT
);

```

</details>

### Android state

**`data/mobile.sqlite`** · 4 tables

| Table | Purpose and relationships | Definition |
| --- | --- | --- |
| `events` | Device task log, including mode and message. | [mobile_bot/device_manager.py](mobile_bot/device_manager.py) |
| `queue` | Job ID, scheduled timestamp, state and serialized instructions. Separate the SIM and hardware cases when reviewing. | [mobile_bot/scheduler.py](mobile_bot/scheduler.py) |
| `research_handoffs` | Durable one-attempt claim keyed by educational clip slug. May exist even if the app never confirmed opening. | [mobile_bot/brand_share.py](mobile_bot/brand_share.py) |
| `research_outcomes` | Last known result for the same slug. A missing outcome after a claim needs manual inspection. | [autopilot/tiktok.py](autopilot/tiktok.py) |

<details>
<summary>Show exact columns, defaults, keys and indexes for mobile.sqlite</summary>

```sql
CREATE TABLE events (
  id INTEGER PRIMARY KEY,
  at TEXT DEFAULT CURRENT_TIMESTAMP,
  task TEXT,
  mode TEXT,
  message TEXT
);

CREATE TABLE queue (
  id TEXT PRIMARY KEY,
  scheduled REAL,
  state TEXT,
  payload TEXT
);

CREATE TABLE research_handoffs (
  slug TEXT PRIMARY KEY,
  requested TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE research_outcomes (
  slug TEXT PRIMARY KEY,
  outcome TEXT NOT NULL
);

```

</details>

### Schema maintenance

- The SQL above represents the resulting structures, normalized for readability. It is a reference for comparison. The initializers use create-if-absent guards. Do not run the displayed DDL against the production files.
- The profile manager adds missing engine, proxy, sticky and network columns. The audit initializer adds `pages.extracted` and `pages.quality`. Existing rows default to empty JSON objects. The resume helper initializes `audit_checkpoints` on demand. The ranking migration rebuilds legacy trackers in a transaction, preserves IDs, defaults prior entries to the paid engine and preserves the position relationship. Inspect existing tracker settings before enabling network work after an upgrade.
- Require SQLite with JSON functions and `RETURNING` support. The workers use atomic conditional updates and sometimes `BEGIN IMMEDIATE` to claim jobs. Test upgrades with both empty databases and redacted prior-version fixtures. Adding a column to the initial CREATE statement alone leaves existing installations unchanged.
- Use read-only database connections for diagnosis. The snippet below avoids creating empty files and prints only object names. Run it from the repository root. SQLite CLI and Python may use different SQLite versions.

```bash
./venv/bin/python - <<'PY'
import sqlite3
from contextlib import closing
from pathlib import Path

print(sqlite3.sqlite_version)
for db in sorted(Path("data").glob("*.sqlite")) + [Path("data/browser/profiles.sqlite")]:
    if not db.is_file() or db.is_symlink():
        continue
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        rows = con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        print(db, [row[0] for row in rows])
PY
```

## HTTP reference

The table covers the 165 operations on 151 paths in this version's FastAPI contract. Open [Swagger UI](http://127.0.0.1:8000/docs), [ReDoc](http://127.0.0.1:8000/redoc) or the [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) on the same Mac. Swagger's authorization helper uses `/docs/oauth2-redirect`. These framework routes and the actual WordPress OAuth return, `GET /api/settings/wordpress/callback`, are outside the table. The latter validates the pending browser session and exchanges the authorization code. Leave it to the WordPress flow.

**Read-only inspection** of an already running instance. The first line prints only API counts. The second checks page availability. Neither starts a worker. Avoid dumping a full private API response into an issue.

```bash
curl --noproxy '*' -fsS http://127.0.0.1:8000/openapi.json |
  ./venv/bin/python -c 'import json,sys; p=json.load(sys.stdin)["paths"]; print(len(p), sum(map(len, p.values())))'
curl --noproxy '*' -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/autopilot
```

**How to read the contract**

- Each line links to the implementation. Replace `{…}` in a path with a URL-encoded value. Parameters marked `?` belong in the query string. A star means required. The body column refers to [request models](#request-models). Requests use JSON unless marked multipart. The two untyped Settings objects are described inline. [AI observations](#request-models) also use a free-form body with explicit validation. Use Settings itself for authorization.
- Swagger's **Try it out** operates on the actual engine. A GET can initialize storage, inspect a device, contact a service or return sensitive data. A write can affect a live account. Test against a disposable instance with isolated credentials and stub external actions.
- The expected happy-path status is 200, except `POST /jobs` which uses 202. Read the response body for individual failures and retain the returned IDs. Successful enqueueing means further work remains. Check the appropriate state endpoint, history and provider. File routes can return bytes, HTML or attachments. Several handlers return dynamic dictionaries, so consult their return statements before changing a client.
- Invalid input can produce 422 with field locations or 400 from application checks. A 403 may mean an origin or authorization violation. Check missing IDs and assets for 404, conflicts for 409, and browser or provider availability for 5xx responses. Look at the actual `detail` and the relevant activity log. Never replay a write solely because the client timed out.

<details>
<summary>Video jobs and files · 3 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `POST /jobs` | — | `Job` | Accept a legacy video job and return its tracking information. | [submit](dashboard/app.py#L168) |
| `GET /jobs` | — | — | Read video job history and output states. | [jobs](dashboard/app.py#L183) |
| `GET /videos/{key}` | `key*: string`<br>`?download: boolean = false` | — | Preview or download a completed video. | [video](dashboard/app.py#L205) |

</details>

<details>
<summary>Autopilot and pages · 15 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /api/autopilot` | — | — | Read the daily plan and run history. | [status](autopilot/engine.py#L122) |
| `GET /api/autopilot/overview` | — | — | Build the Autopilot summary and evidence panels. | [overview](autopilot/engine.py#L142) |
| `POST /api/autopilot/schedule` | — | `Schedule` | Replace daily schedule settings and related switches. | [schedule](autopilot/engine.py#L237) |
| `POST /api/autopilot/run` | — | `autopilot__engine__Run` | Request a manual run. | [enqueue](autopilot/engine.py#L267) |
| `GET /autopilot` | — | — | Serve the Autopilot screen. | [home](dashboard/app.py#L258) |
| `GET /` | — | — | Serve the same home screen. | [home](dashboard/app.py#L258) |
| `GET /growth` | — | — | Serve Growth. | [growth](dashboard/app.py#L263) |
| `GET /studio` | — | — | Serve Studio. | [studio_workbench](dashboard/app.py#L268) |
| `GET /fleet` | — | — | Serve Fleet. | [fleet](dashboard/app.py#L273) |
| `GET /video` | — | — | Serve the complete video editor. | [video_factory](dashboard/app.py#L278) |
| `GET /shell.js` | — | — | Serve shared navigation and panel logic. | [shell](dashboard/app.py#L283) |
| `GET /style.css` | — | — | Serve shared styles. | [style](dashboard/app.py#L288) |
| `GET /mobile` | — | — | Serve the complete Android tool. | [mobile](dashboard/app.py#L293) |
| `GET /antidetect` | — | — | Serve the complete browser tool. | [browser_profiles](dashboard/app.py#L298) |
| `GET /settings` | — | — | Serve the configuration screen. | [settings_page](dashboard/app.py#L303) |

</details>

<details>
<summary>SEO Intelligence and Admin Studio · 45 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /intelligence` | — | — | Serve the SEO Intelligence workspace. | [intelligence_view](dashboard/app.py#L217) |
| `GET /research.css` | — | — | Serve the local research layout, responsive controls and print styles. | [research_css](dashboard/app.py#L222) |
| `GET /research.js` | — | — | Serve local search, comparison charts, filters and editors. | [research_js](dashboard/app.py#L227) |
| `GET /trial.js` | — | — | Compare provider totals locally in the browser. | [trial_js](dashboard/app.py#L468) |
| `GET /reports.js` | — | — | Serve report presets, local layout controls and static HTML export. | [reports_js](dashboard/app.py#L232) |
| `GET /perception.js` | — | — | Serve brand comparisons and filters. | [perception_js](dashboard/app.py#L237) |
| `GET /keywords.js` | — | — | Serve keyword exploration and browser lists. | [keywords_js](dashboard/app.py#L242) |
| `GET /writing.js` | — | — | Serve the unsaved draft editor. | [writing_js](dashboard/app.py#L247) |
| `GET /suite-bridge.js` | — | — | Serve the local Admin Studio pairing script. | [studio_bridge](dashboard/app.py#L252) |
| `GET /enterprise.js` | — | — | Serve the Action Center and report controls. | [enterprise_js](dashboard/app.py#L473) |
| `GET /enterprise.css` | — | — | Serve report control styles. | [enterprise_styles](dashboard/app.py#L478) |
| `GET /positions.js` | — | — | Serve organic position file controls. | [positions_js](dashboard/app.py#L488) |
| `GET /operations.js` | — | — | Serve controls for tasks, crawl searches, prompt review, experiments and report schedules. | [operations_js](dashboard/app.py#L493) |
| `GET /intelligence/portable` | — | — | Open the unpopulated offline dashboard. | [portable_report](dashboard/app.py#L483) |
| `POST /api/intelligence/references/import` | — | Binary | Select provider and domain by query. Stream application/octet-stream. | [import_references](dashboard/intelligence.py#L586) |
| `POST /api/intelligence/references/search` | — | Object | Filter domain, target, mode, provider, source, phrase, since, until, offset and limit. | [find_references](dashboard/intelligence.py#L609) |
| `POST /api/intelligence/verification` | — | Object | Approve 1–50 imported ids with confirm and vpn both true. | [approve_sources](dashboard/intelligence.py#L614) |
| `POST /api/intelligence/paired_google` | — | Object | Validate dated paired totals, pages, queries and channels. Return a receipt only. | [save_google](dashboard/intelligence.py#L621) |
| `POST /api/intelligence/local_answers/models` | — | Empty object | Read installed local models. | [list_local_models](dashboard/intelligence.py#L627) |
| `POST /api/intelligence/local_answers/configure` | — | Object | Choose model and enabled. | [configure_local_models](dashboard/intelligence.py#L632) |
| `POST /api/intelligence/local_answers/start` | — | Object | Request a run with confirmed true. | [test_local_models](dashboard/intelligence.py#L637) |
| `POST /api/intelligence/ai/bing` | — | Object | Supply start, end and text. See [Bing](#measuring-ai-answers). | [save_bing](dashboard/intelligence.py#L642) |
| `GET /api/intelligence` | — | — | Read site, campaign and 45 local modules. Writing starts blank. Check individual errors. | [dashboard](dashboard/intelligence.py#L236) |
| `POST /api/intelligence/tasks` | — | Object | Append a [task decision](#seo-tasks) with returned `id`, `version`, `evidence_key`, `owner`, `state` and optional `due` (YYYY-MM-DD) and `note`. | [update_task](dashboard/intelligence.py#L548) |
| `POST /api/intelligence/tasks/history` | — | Object | Supply only the saved task `id` to read its history. | [task_history](dashboard/intelligence.py#L553) |
| `POST /api/intelligence/web_index` | — | Object | [Search saved pages](#web-index) with optional `target`, `mode` (domain, host, prefix or exact), `phrase`, `days`, `source` and `as_of` (YYYY-MM-DD). | [search_web_index](dashboard/intelligence.py#L538) |
| `POST /api/intelligence/prompts` | — | Object | [Track](#prompt-tracking) `provider`, `cohort`, `cadence_days`, optional `location` and `language`, and either `prompt` or `starter: true`. Use only integer `id` and Boolean `enabled` to toggle. | [track_prompt](dashboard/intelligence.py#L543) |
| `POST /api/intelligence/experiments` | — | Object | [Compare pages](#seo-experiments) with `source` (CSV, Google or Daily). Daily also needs `weeks`, `change_date` and CSV `text`. Include URL arrays `test` and `control`. | [compare_experiment](dashboard/intelligence.py#L581) |
| `POST /api/intelligence/delivery` | — | Object | Save [report settings](#report-schedule). Fields are `enabled`, `frequency`, `time` (HH:MM), `weekday` (Monday 0), `monthday` (1–31), `brand`, `title`, `accent` (#RRGGBB) and `reports` (IDs from `available`). | [configure_delivery](dashboard/intelligence.py#L560) |
| `POST /api/intelligence/delivery/generate` | — | `dashboard__intelligence__Capture` | Supply `confirmed: true` to generate a manual copy using saved settings. | [generate_report](dashboard/intelligence.py#L565) |
| `GET /api/intelligence/delivery/{report_id}` | `report_id` path | — | Download retained HTML by 32-character lowercase hex ID from the inventory. | [report_download](dashboard/intelligence.py#L572) |
| `POST /api/intelligence/domain` | — | `DomainInput` | Read positions, imported links and audit evidence for a bare host. | [profile](dashboard/intelligence.py#L251) |
| `POST /api/intelligence/competitive` | — | `CSVInput` | Import dated organic and paid observations for domain comparison. | [add_comparison](dashboard/intelligence.py#L257) |
| `POST /api/intelligence/positions/export` | — | JSON object | [Preview or confirm](#vendor-position-files) a single organic vendor export. | [positions_export](dashboard/intelligence.py#L515) |
| `POST /api/intelligence/social` | — | `CSVInput` | Add daily post observations to the local benchmark. | [import_social](dashboard/intelligence.py#L449) |
| `POST /api/intelligence/maps` | — | `CSVInput` | Add measured positions from an authorized grid. | [import_maps](dashboard/intelligence.py#L454) |
| `POST /api/intelligence/backlink_audit/browse` | — | `PublisherSearch` | Search saved publisher domains. Returns 200 pairs per page in publisher, source and destination order. | [search_publishers](dashboard/intelligence.py#L533) |
| `POST /api/intelligence/backlink_audit/decision` | — | `PublisherDecision` | Set or clear a review label for a known external publisher. | [save_publisher_review](dashboard/intelligence.py#L459) |
| `POST /api/intelligence/release/compare` | — | `ReleasePair` | Read a detailed matched-path comparison from two saved crawls. | [compare_releases](dashboard/intelligence.py#L464) |
| `POST /api/intelligence/pulse/configure` | — | `PulseOptions` | Save daily capture preferences and future alert thresholds. | [configure_history](dashboard/intelligence.py#L469) |
| `POST /api/intelligence/pulse/capture` | — | `dashboard__intelligence__Capture` | Capture manual aggregates. Check `saved` and `reason`. | [capture_history](dashboard/intelligence.py#L480) |
| `POST /api/intelligence/traffic` | — | `CSVInput` | Merge monthly visits per market, host and channel. | [add_market](dashboard/intelligence.py#L262) |
| `POST /api/intelligence/perception` | — | `CSVInput` | Add complete reviewed public brand panels. | [add_perception](dashboard/intelligence.py#L268) |
| `POST /api/intelligence/perception/filter` | — | `BrandFilters` | Recompute brand comparisons on matching observations without saving filters. | [filter_perception](dashboard/intelligence.py#L274) |
| `POST /api/intelligence/magic` | — | `KeywordFilters` | Read local keywords, group ideas, page overlap and strategy. | [explore_terms](dashboard/intelligence.py#L280) |
| `POST /api/intelligence/writing` | — | JSON object | Analyze one private draft in memory. | [analyze_draft](dashboard/intelligence.py#L308) |
| `POST /api/intelligence/logs` | — | JSON object | Validate `LogInput` manually and replace the local log aggregates after confirmation. | [import_logs](dashboard/intelligence.py#L321) |
| `POST /api/intelligence/extraction` | — | `RuleSet` | Save new rules for subsequent Pure homepage audits. An empty list disables them. | [configure_checks](dashboard/intelligence.py#L333) |
| `POST /api/intelligence/register` | — | `EditorialEvent` | Record an event and exclude the publisher and parent from suggestions after confirmation. | [log_decision](dashboard/intelligence.py#L338) |
| `POST /api/intelligence/links` | — | `CSVInput` | Merge backlink export rows and return an import receipt. | [add_links](dashboard/intelligence.py#L345) |
| `POST /api/intelligence/console` | — | `CSVInput` | Replace the page or query report and return import metadata. | [add_console](dashboard/intelligence.py#L350) |
| `POST /api/intelligence/rankings` | — | `CSVInput` | Append measured rank observations, rejecting conflicting history. | [add_rankings](dashboard/intelligence.py#L355) |
| `POST /api/intelligence/answers` | — | `CSVInput` | Import manually reviewed public answer evidence. | [add_answers](dashboard/intelligence.py#L360) |
| `POST /api/intelligence/sync` | — | `SyncInput` | Request one read-only Google sync. Check success and failure per source. | [sync_performance](dashboard/intelligence.py#L365) |
| `POST /api/intelligence/ai` | — | JSON object | Save a reviewed public answer once per canonical answer URL. | [observe_answer](dashboard/intelligence.py#L373) |
| `POST /api/intelligence/command` | — | `Command` | Return a summary or request a site audit, a due link check or both. Read `message` and check the underlying job. | [command](dashboard/intelligence.py#L418) |

</details>

<details>
<summary>Settings · 4 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /api/settings` | — | — | Read saved state, checks and masked settings. | [read](dashboard/settings.py#L76) |
| `POST /api/settings` | — | `map[string, string]` | Persist partial changes to the allowed settings. | [save](dashboard/settings.py#L132) |
| `POST /api/settings/test/{service}` | `service*: string` | — | Run the named connection probe. This may contact a provider. | [check](dashboard/settings.py#L399) |
| `POST /api/settings/wordpress/connect` | — | `{"confirm":true}` | Start the local WordPress.com authorization flow. | [wordpress_connect](dashboard/settings.py#L437) |

</details>

<details>
<summary>Video tools · 4 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `POST /api/video/batch-matrix` | — | `Matrix` | Validate clip combinations, enqueue renders and return job IDs. | [matrix](video_factory/api.py#L152) |
| `GET /api/video/raw/{name}` | `name*: string` | — | Serve a local input for preview. | [preview](video_factory/api.py#L170) |
| `GET /api/video/{key}/karaoke` | `key*: string` | — | Retrieve word-level caption output for a video. | [captions](video_factory/api.py#L177) |
| `POST /api/video/ingest` | — | `Ingest` | Import supported source media. | [ingest](video_factory/api.py#L253) |

</details>

<details>
<summary>Ad research · 9 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /ads` | — | — | Serve the full creative library. | [ads_page](dashboard/app.py#L312) |
| `GET /api/ads` | — | — | Read watches and saved creatives. | [state](ad_swipe/api.py#L115) |
| `POST /api/ads/watch` | — | `Watch` | Add an ad watch. Existing pairs are left intact. | [watch](ad_swipe/api.py#L123) |
| `DELETE /api/ads/watch/{key}` | `key*: integer` | — | Remove a watch. | [forget](ad_swipe/api.py#L133) |
| `POST /api/ads/capture` | — | `ad_swipe__api__Capture` | Collect references and save available assets. | [collect](ad_swipe/api.py#L139) |
| `GET /api/ads/{key}/asset/{kind}` | `key*: string`<br>`kind*: media/shot` | — | Return a local creative asset or screenshot. | [asset](ad_swipe/api.py#L190) |
| `PUT /api/ads/{key}` | `key*: string` | `CreativeEdit` | Edit a saved creative's organization fields. | [organize](ad_swipe/api.py#L199) |
| `POST /api/ads/{key}/brief` | `key*: string` | — | Generate a creative brief. | [brief](ad_swipe/api.py#L210) |
| `POST /api/ads/{key}/remix` | `key*: string` | — | Prepare editable, transcribed cuts for the timeline. | [remix](ad_swipe/api.py#L242) |

</details>

<details>
<summary>Audits and outreach · 21 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /audit` | — | — | Serve Site Audit. | [audit_page](dashboard/app.py#L320) |
| `GET /outreach` | — | — | Serve the full Outreach workspace. | [outreach_page](dashboard/app.py#L325) |
| `POST /api/audit` | — | `Options` | Start a crawl with the requested limits. | [start](site_auditor/api.py#L89) |
| `GET /api/audit` | — | — | List audit runs. | [history](site_auditor/api.py#L96) |
| `POST /api/audit/{key}/stop` | `key*: integer` | — | Request a crawl stop. | [stop](site_auditor/api.py#L110) |
| `POST /api/audit/{key}/complete-sitemap` | `key*: integer` | `ResumeRequest` | Save a separate, resumable report for a capped crawl and check only its remaining sitemap URLs. | [complete_sitemap](site_auditor/api.py) |
| `POST /api/audit/{key}/retry-rendering` | `key*: integer` | `ResumeRequest` | Retry incomplete or failed eligible JavaScript captures in a separate audit. | [retry_rendering](site_auditor/api.py) |
| `POST /api/audit/{key}/resume` | `key*: integer` | `ResumeRequest` | Resume a stopped or interrupted audit with the original settings and fresh VPN confirmation. | [resume_audit](site_auditor/api.py#L119) |
| `GET /api/audit/{key}` | `key*: integer`<br>`?issue: string = ""`<br>`?q: string = ""`<br>`?offset: integer ≥0 = 0` | — | Read an audit report with filters and pagination. | [results](site_auditor/api.py#L139) |
| `GET /api/audit/{key}/page` | `key*: integer`<br>`?url*: string` | — | Inspect one crawled URL. | [detail](site_auditor/api.py#L144) |
| `GET /api/audit/{key}/export.csv` | `key*: integer`<br>`?issue: string = ""`<br>`?q: string = ""` | — | Download the filtered page report. | [export](site_auditor/api.py#L153) |
| `GET /api/audit/{key}/diff` | `key*: integer` | — | Compare with the preceding matching crawl. | [compare](site_auditor/api.py#L163) |
| `GET /api/outreach` | — | — | Read CRM records, activity and campaign information. | [state](outreach_crm/api.py#L104) |
| `POST /api/outreach/harvest` | — | `outreach_crm__api__Harvest` | Research and store potential publisher records. | [harvest](outreach_crm/api.py#L115) |
| `PUT /api/outreach/prospects/{key}` | `key*: integer` | `outreach_crm__api__Edit` | Update a prospect, including review fields. | [save](outreach_crm/api.py#L148) |
| `POST /api/outreach/prospects/{key}/draft` | `key*: integer` | `Draft` | Prepare an outreach draft for review. | [draft](outreach_crm/api.py#L180) |
| `POST /api/outreach/prospects/{key}/sequence` | `key*: integer` | `outreach_crm__api__Sequence` | Set up a mail sequence. The mail worker can send it. | [schedule](outreach_crm/api.py#L226) |
| `POST /api/outreach/prospects/{key}/stop` | `key*: integer` | `Stop` | Stop the sequence and optionally suppress the address. | [stop_sequence](outreach_crm/api.py#L256) |
| `POST /api/outreach/prospects/{key}/check` | `key*: integer` | `Check` | Check the recorded public placement. | [check_link](outreach_crm/api.py#L297) |
| `POST /api/outreach/citations` | — | `Citation` | Record or check a local citation. | [citation](outreach_crm/api.py#L314) |
| `PUT /api/outreach/diversity` | — | `Diversity` | Save anchor diversity targets. | [save_threshold](outreach_crm/api.py#L334) |
| `GET /api/outreach/diversity` | `?campaign: string = ""` | — | Calculate the campaign's anchor breakdown. | [anchor_shares](outreach_crm/api.py#L344) |
| `GET /api/outreach/placements.{kind}` | `kind*: csv/html`<br>`?campaign: string = ""` | — | Export a placement report. | [export_placements](outreach_crm/api.py#L349) |

</details>

<details>
<summary>Android · 11 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `POST /api/mobile/queue` | — | `mobile_bot__scheduler__Sequence` | Schedule Android work. | [enqueue](mobile_bot/scheduler.py#L43) |
| `GET /api/mobile/queue` | — | — | Read Android jobs and states. | [listing](mobile_bot/scheduler.py#L95) |
| `DELETE /api/mobile/queue/{key}` | `key*: string` | — | Mark an active or queued item cancelled. | [cancel](mobile_bot/scheduler.py#L112) |
| `POST /api/mobile/queue/{key}/resume` | `key*: string` | — | Revalidate and resume an eligible device job. | [resume](mobile_bot/scheduler.py#L121) |
| `GET /api/mobile/tiktok/main` | — | — | Inspect the approved Main clip set and prior actions. | [main_clips](mobile_bot/api.py#L40) |
| `POST /api/mobile/tiktok/main` | — | `MainVideo` | Perform the selected, guarded Main clip action. | [share_main_clip](mobile_bot/api.py#L66) |
| `GET /api/mobile/devices` | `?dry: boolean = true` | — | List simulated or attached devices. | [devices](mobile_bot/api.py#L97) |
| `GET /api/mobile/devices/{serial}/network` | `serial*: string`<br>`?dry: boolean = true` | — | Check the selected device's network state. | [device_network](mobile_bot/api.py#L105) |
| `POST /api/mobile/devices/{serial}/clone-app` | `serial*: string` | `Clone` | Request an existing app for another Android user. | [clone](mobile_bot/api.py#L119) |
| `GET /api/mobile/logs` | — | — | Read mobile activity. | [logs](mobile_bot/api.py#L136) |
| `POST /api/mobile/{kind}` | `kind*: rotate/warmup/outreach` | `Task` | Run a supported simulated or authorized device action. | [start](mobile_bot/api.py#L177) |

</details>

<details>
<summary>Workflows · 5 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /api/workflows` | — | — | List saved browser workflows. | [listing](antidetect/workflow_builder.py#L166) |
| `POST /api/workflows` | — | `Flow` | Save a workflow definition. | [save](antidetect/workflow_builder.py#L174) |
| `POST /api/workflows/run` | — | `antidetect__workflow_builder__Run` | Run the selected browser workflow. | [run](antidetect/workflow_builder.py#L184) |
| `GET /api/workflows/screens/{profile}/{name}` | `profile*: string`<br>`name*: string` | — | Return a stored workflow screenshot. | [screenshot](antidetect/workflow_builder.py#L314) |
| `POST /api/antidetect/workflows/run-batch` | — | `Batch` | Apply a workflow across the requested profiles. | [run_batch](antidetect/workflow_builder.py#L337) |

</details>

<details>
<summary>Domain tools · 6 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /api/domains` | — | — | Read domain opportunities. | [listing](seo_engine/domain_research.py#L34) |
| `POST /api/domains` | — | `Request` | Collect domain opportunities from research. | [scan](seo_engine/domain_research.py#L102) |
| `POST /api/domains/check` | — | `StatusRequest` | Refresh selected opportunity statuses. | [check](seo_engine/domain_research.py#L157) |
| `GET /api/domains/harvest` | — | — | Read stored research targets. | [harvested](seo_engine/domain_research.py#L199) |
| `POST /api/domains/harvest` | — | `seo_engine__domain_research__Harvest` | Collect and store search targets. | [harvest](seo_engine/domain_research.py#L204) |
| `POST /api/domains/bulk` | — | `Bulk` | Run keyword expansion, registration checks or link checks. | [bulk](seo_engine/domain_research.py#L397) |

</details>

<details>
<summary>Publishing and indexing · 7 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /api/campaigns` | — | — | Read campaign, placement and schedule data. | [listing](seo_engine/tiered_campaign.py#L78) |
| `POST /api/campaigns` | — | `Plan` | Create a publishing plan. | [create](seo_engine/tiered_campaign.py#L98) |
| `POST /api/campaigns/{key}/schedule` | `key*: integer` | `Drip` | Update scheduled campaign work. | [schedule](seo_engine/tiered_campaign.py#L126) |
| `POST /api/campaigns/{key}/{action}` | `key*: integer`<br>`action*: generate/publish/discover` | `Confirm` | Generate content, publish or run discovery. | [advance](seo_engine/tiered_campaign.py#L159) |
| `GET /api/seo/indexing` | — | — | Read indexing queue details. | [indexing](seo_engine/tiered_campaign.py#L345) |
| `POST /api/seo/indexing` | — | `IndexBatch` | Add discovery requests to the queue. | [enqueue_index](seo_engine/tiered_campaign.py#L363) |
| `POST /api/seo/indexing/{key}/{action}` | `key*: integer`<br>`action*: retry/cancel` | `Confirm` | Retry or cancel an eligible request. | [manage_index](seo_engine/tiered_campaign.py#L391) |

</details>

<details>
<summary>Studio script and browser management · 13 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /studio.js` | — | — | Serve shared Studio scripts. | [studio](dashboard/app.py#L341) |
| `GET /api/antidetect/profiles` | — | — | List browser profiles. | [profiles](antidetect/profile_manager.py#L322) |
| `GET /api/antidetect/logs` | — | — | Read browser events. | [logs](antidetect/profile_manager.py#L327) |
| `POST /api/antidetect/profiles` | — | `Profile` | Create a persistent profile. | [create](antidetect/profile_manager.py#L332) |
| `POST /api/antidetect/profiles/{key}/launch` | `key*: string` | `Launch` | Launch a browser context. | [launch](antidetect/profile_manager.py#L337) |
| `POST /api/antidetect/profiles/{key}/close` | `key*: string` | — | Close a running context. | [close](antidetect/profile_manager.py#L343) |
| `POST /api/antidetect/profiles/{key}/check-ip` | `key*: string` | — | Check the profile's external network path. | [check_ip](antidetect/profile_manager.py#L349) |
| `DELETE /api/antidetect/profiles/{key}` | `key*: string` | — | Delete the selected profile and associated local state. | [delete](antidetect/profile_manager.py#L385) |
| `POST /api/antidetect/solve-captcha` | — | `Body_solve_captcha_api_antidetect_solve_captcha_post` (multipart) | Provider-backed image check. Potential external data transfer and cost. | [solve_captcha](antidetect/profile_manager.py#L391) |
| `POST /api/antidetect/profiles/{key}/preferences` | `key*: string` | `Preferences` | Change profile preferences. | [preferences](antidetect/profile_manager.py#L422) |
| `POST /api/antidetect/profiles/{key}/cookies/export` | `key*: string` | `Snapshot` | Export sensitive profile session data. | [export_snapshot](antidetect/profile_manager.py#L488) |
| `POST /api/antidetect/profiles/{key}/cookies/import` | `key*: string` | `Snapshot` | Load session data into the profile. | [import_snapshot](antidetect/profile_manager.py#L519) |
| `POST /api/antidetect/profiles/{key}/network` | `key*: string` | `Network` | Edit the stored profile network configuration. | [bind_network](antidetect/profile_manager.py#L562) |

</details>

<details>
<summary>SEO and intelligence · 16 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /seo` | — | — | Serve the full SEO workspace. | [seo](dashboard/app.py#L349) |
| `GET /api/seo/logs` | — | — | Read the latest 100 SEO events. | [logs](seo_engine/api.py#L66) |
| `GET /api/seo/state` | — | — | Read draft summaries, topics, models and publishing status. | [state](seo_engine/api.py#L71) |
| `GET /api/seo/research` | `?keyword*: string` | — | Read up to 500 saved results for a keyword. | [results](seo_engine/api.py#L87) |
| `POST /api/seo/research` | — | `Topic` | Run keyword research. | [collect](seo_engine/api.py#L95) |
| `POST /api/seo/drafts` | — | `Topic` | Create a draft. | [generate](seo_engine/api.py#L108) |
| `GET /api/seo/drafts/{key}` | `key*: integer` | — | Retrieve the stored article. | [draft](seo_engine/api.py#L113) |
| `PUT /api/seo/drafts/{key}` | `key*: integer` | `seo_engine__api__Edit` | Save revised article fields. | [edit](seo_engine/api.py#L121) |
| `GET /api/seo/drafts/{key}/export/{kind}` | `key*: integer`<br>`kind*: html/md` | — | Download the draft as HTML or Markdown. | [download](seo_engine/api.py#L136) |
| `POST /api/seo/drafts/{key}/publish/{platform}` | `key*: integer`<br>`platform*: medium/wordpress/wordpress_xmlrpc/ghost/webhook/blogger/telegraph` | `Publication` | Submit a draft to the chosen publication adapter. | [publish](seo_engine/api.py#L170) |
| `POST /api/seo/notify/{kind}` | `kind*: indexnow/rss/xmlrpc` | `Submission` | Request an immediate discovery notification. | [notify](seo_engine/api.py#L207) |
| `POST /api/seo/confirmation` | — | `MailCheck` | Inspect mailbox confirmation links or attempt verification. | [confirmation](seo_engine/api.py#L221) |
| `POST /api/seo/intel` | — | `Query` | Run the selected search intelligence report. | [search](seo_engine/intel.py#L294) |
| `GET /api/seo/intel/ranks` | — | — | Read saved rank trackers and observations. | [tracking](seo_engine/intel.py#L373) |
| `DELETE /api/seo/intel/ranks/{key}` | `key*: integer` | — | Pause tracking and clear VPN confirmation. History remains. | [pause](seo_engine/intel.py#L386) |
| `POST /api/seo/intel/optimizer` | — | `OptimizerRequest` | Analyze text and term coverage. | [optimize](seo_engine/intel.py#L647) |

</details>

<details>
<summary>Media and composition · 3 operations</summary>

| Method and path | Parameters | Body | Result or action | Handler |
| --- | --- | --- | --- | --- |
| `GET /api/video/files` | — | — | List local source and audio choices. | [media](dashboard/app.py#L373) |
| `POST /api/video/compose` | — | `Composition` | Validate and enqueue timeline work. | [enqueue_video](dashboard/app.py#L418) |
| `GET /videos/{key}/captions` | `key*: string` | — | Retrieve a video's subtitle file. | [subtitles](dashboard/app.py#L455) |

</details>

## Request models

All 66 schemas in the OpenAPI components are listed here, including nested types, upload data and the two validation error shapes. A star marks required fields. A field without a star or an explicit default may use a default factory or be populated in application code. Values separated by slashes are enumerated choices. Double underscores in schema identifiers distinguish classes with the same name in separate modules. Use the canonical OpenAPI schema for code generation.

**Read the validators too.** Cross-field rules, platform constraints, business limits and user confirmations are enforced in handlers and Pydantic validators. A well-formed request can still be refused. Do not reuse values from a previous device, site or provider.

**Intelligence imports and commands.** `CSVInput` and `Command` reject extra fields. Supply decoded text inside JSON. After field validation the backlink reader accepts up to 2,000,000 UTF-8 bytes and the Search Console reader accepts up to 2 MiB. The `audit`, `discover` and `grow` actions require `vpn: true`, which records the caller's confirmation. The latter two also require an enabled plan.

**Batch inputs.** Send `{"text":"..."}` with the full CSV as a JSON string for `/api/intelligence/rankings` or `/api/intelligence/answers`. Follow [rank and answer imports](#rank-and-answer-imports). The imports store normalized observations locally. Manual analytics sync requires both `vpn` and `confirmed` set to `true`. Resume a stopped or interrupted crawl with `{"vpn":true}` and the numeric audit ID in the path.

**Local research inputs.** Use `CSVInput` for the [competitive and traffic imports](#domain-and-traffic-imports), [social and map imports](#social-and-map-imports) and [brand panels](#brand-performance-panels). Filter keys are optional. For brand filters, null rivals allows all reviewed brands and an empty array restricts the panel to Pure. Provide the Monday start date of a Toronto week as `YYYY-MM-DD`. For keyword exploration, seed, include and exclude accept up to five comma-separated phrases each. Empty country and intent permit all values. A country filter uses two letters. Intent can be a named classification from the competitive import or `unclassified`. Numeric filters exclude rows without a supplied measurement.

**Private request bodies.** The writing, log and vendor position handlers parse `application/json` directly and cap the raw request at 4 MiB. Invalid structure returns 422, unsupported media type returns 415 and oversized requests return 413. Their bodies are described here because the routes use a raw `Request` instead of generated OpenAPI input models.

- `POST /api/intelligence/positions/export` accepts `text`, `source` (semrush or ahrefs), `domain`, `date`, `country`, `location`, `device`, integer `depth` (1–100), optional `engine` (default google), `volume_column`, `difficulty_column` and strict Boolean `confirm` (default false). Set `confirm` to true with the complete reviewed payload to import. Read `preview`, `unknown`, `skipped`, `added` and `duplicates`. This route validates JSON manually and does not retain a preview token.
- `POST /api/intelligence/writing` accepts `text`, optional `title`, `description`, `keywords` as a list of strings or delimited text and `audience` as `general` (default), `students` or `technical`. See the [writing limits](#keyword-and-writing-workflow). The response has `summary`, `metrics`, `notes`, `suggestions`, `keywords`, `outline`, `links` and `related`. Refreshing the dashboard cannot restore this review.
- `POST /api/intelligence/logs` validates `LogInput` with `text` as a decoded single-site combined log and `confirmed` as the Boolean `true`. The decoded log limit is 2 MiB. Check `imported`, `skipped` and `message`. Avoid attaching raw request logs to bug reports.

**AI observations.** `POST /api/intelligence/ai` requires `provider` (ChatGPT, Claude, Gemini, Copilot or Perplexity), `answer_url` (a matching public answer), `prompt` (5–400 printable characters), `cited_urls` (an array of up to 40 public HTTPS URLs), `mentioned` (boolean) and `confirmed` (true). Optional `observed_at` accepts an ISO 8601 timestamp with a timezone from 2020 through the present and defaults to now. Extra keys fail. Review the [URL rules](SEO_CAPABILITY_MAP.md#input-checklist) and [validator](seo_engine/ai_visibility.py) before importing. The handler performs no independent check of the answer's contents.

<details>
<summary>Models A–D · 18 schemas</summary>

| Schema | Fields, types, limits and defaults |
| --- | --- |
| `Batch` | `name*: string`<br>`profiles*: list[string] count≥1 count≤20`<br>`concurrency: integer ≥1.0 ≤6.0 = 3`<br>`csv_data: string length≤500000 = ""`<br>`vpn: boolean = false` |
| `Body_solve_captcha_api_antidetect_solve_captcha_post` | `file*: binary upload` |
| `BrandFilters` | `provider: string length≤80 or null`<br>`location: string length≤80 or null`<br>`language: string length≤24 or null`<br>`week: string length≤16 or null`<br>`rivals: list[string] count≤9 or null`. Defaults are null. |
| `Bulk` | `tool*: keywords/links/rdap`<br>`items*: list[string] count≥1 count≤30`<br>`depth: integer ≥0.0 ≤3.0 = 1`<br>`limit: integer ≥1.0 ≤100.0 = 30`<br>`anchor: string length≤200 = ""`<br>`target: uri length≥1 length≤2083 or null`<br>`vpn: boolean = false` |
| `CSVInput` | `text*: string length≥1 length≤2097152` |
| `Check` | `vpn: boolean = false` |
| `Citation` | `vpn: boolean = false`<br>`url*: uri length≥1 length≤2083`<br>`name*: string length≥1 length≤200`<br>`address*: string length≥1 length≤500`<br>`phone*: string length≥7 length≤40 pattern ^[0-9+ ().-]+$` |
| `Clip` | `source*: string length≥1 length≤255`<br>`start: number ≥0.0 = 0`<br>`end: number >0.0 or null` |
| `Clone` | `profile_id*: integer >0.0`<br>`package*: com.instagram.android/com.zhiliaoapp.musically`<br>`dry: boolean = false` |
| `Command` | `action*: status/analyze/links/graph/keywords/ai/console/coverage/comparison/share/history/publishers/activity/sources/rankings/quality/analytics/portfolio/competitive/explorer/voice/forecast/extraction/register/perception/magic/traffic/logs/writing/social/maps/backlink_audit/release/pulse/priorities/journal/paired_google/references/verification/render_delta/local_answers/tasks/web_index/prompts/delivery/experiments/briefs/leads/audit/discover/grow`<br>`vpn: strict boolean = false` |
| `Composition` | `source: string = ""`<br>`batch: boolean = false`<br>`music: string = ""`<br>`transcript: string length≤8000 = ""`<br>`audio: string = ""`<br>`narration: string length≤8000 = ""`<br>`mode: edge/voice_clone/local = "edge"`<br>`reference: string = ""`<br>`reference_text: string length≤1500 = ""`<br>`lipsync_avatar: /cli/remote = ""`<br>`consent: boolean = false`<br>`voice: string pattern ^[A-Za-z0-9-]{3,75}$ = "en-US-AriaNeural"` |
| `Confirm` | `confirm: boolean = false`<br>`vpn: boolean = false`<br>`profile: string = ""` |
| `CreativeEdit` | `board: string length≤80 = "Inbox"`<br>`tags: string length≤300 = ""`<br>`brief: string length≤24000 or null` |
| `CustomRule` | `name*: string length≥1 length≤50`<br>`kind*: css/include/exclude`<br>`expression*: string length≥1 length≤160`<br>`attribute: string length≤20 = ""`. See the [allowed selectors and attributes](#custom-checks-and-crawler-logs). |
| `Diversity` | `threshold*: number ≥0.0 ≤100.0`<br>`phrase: string length≤250 = ""` |
| `DomainInput` | `domain*: string length≥3 length≤253`. Use a public hostname without a scheme, port or path. |
| `Draft` | `kind*: Guest post/Niche edit`<br>`brief*: string length≥1 length≤8000` |
| `Drip` | `confirm: boolean = false`<br>`vpn: boolean = false`<br>`profile: string = ""`<br>`interval_minutes: integer ≥1.0 ≤43200.0 = 60`<br>`start_minutes: integer ≥0.0 ≤43200.0 = 0`<br>`providers: list[indexnow/google] count≥1 count≤2 = ["indexnow"]`<br>`eligible: boolean = false`<br>`cancel: boolean = false` |

</details>

<details>
<summary>Models E–N · 13 schemas</summary>

| Schema | Fields, types, limits and defaults |
| --- | --- |
| `EditorialEvent` | `publisher*: string length≥3 length≤253`<br>`organization: string length≤253 = ""`<br>`state*: contacted/reply/author due/submitted/accepted/failed/declined/opted out`<br>`due: string length≤10 = ""`<br>`confirmed*: strict boolean`. Only an author commitment can have a due date. Confirming permanently excludes the group. |
| `Extractor` | `name*: string length≥1 length≤50 pattern ^[\w][\w .-]*$`<br>`kind*: css/xpath/regex`<br>`expression*: string length≥1 length≤300`<br>`attribute: string length≤80 = ""` |
| `Flow` | `name*: string length≥1 length≤80 pattern \S`<br>`steps*: list[Step] count≥1 count≤80` |
| `HTTPValidationError` | `detail: list[ValidationError]` |
| `IndexBatch` | `provider*: indexnow/google`<br>`urls*: list[uri] count≥1 count≤1000`<br>`eligible: boolean = false`<br>`confirm: boolean = false` |
| `Ingest` | `source: string length≤255 = ""`<br>`url: uri length≥1 length≤2083 or null`<br>`ad_id: string length≤128 = ""`<br>`vpn: boolean = false` |
| `Job` | `variants: integer ≥1.0 ≤5.0 = 1`<br>`speed_shift: boolean = true`<br>`pitch_shift: boolean = true`<br>`color: boolean = true`<br>`grain: boolean = true`<br>`url*: uri length≥1 length≤2083`<br>`vpn*: boolean` |
| `KeywordFilters` | `seed: string length≤500 = ""`<br>`mode: all/exact/phrase/broad/related = all`<br>`questions: strict boolean = false`<br>`country: string length≤2 = ""`<br>`intent: string length≤40 = ""`<br>`include: string length≤500 = ""`<br>`exclude: string length≤500 = ""`<br>`min_volume: number 0–100000000000 or null`<br>`max_difficulty: number 0–100 or null` |
| `Launch` | `url: uri length≥1 length≤2083 or null`<br>`vpn_confirmed: boolean = false`<br>`geoip: boolean = false` |
| `MailCheck` | `recipient*: string length≤254 pattern ^[^@\s]+@[^@\s]+$`<br>`attempts: integer ≥1.0 ≤6.0 = 3`<br>`verify: boolean = false`<br>`vpn: boolean = false` |
| `MainVideo` | `serial*: string pattern ^emulator-[0-9]{1,8}$`<br>`number*: integer ≥1.0 ≤5.0`<br>`slug*: string length≤100`<br>`action*: prepare/post`<br>`handle*: '@getpurelabs'` |
| `Matrix` | `hooks: list[Clip] count≤24`<br>`body*: list[Clip] count≥1 count≤30`<br>`cta: Clip or null`<br>`voice_tracks: list[string] count≤24`<br>`variants: integer ≥1.0 ≤100.0 or null`<br>`music: string = ""`<br>`karaoke: boolean = true`<br>`transcript: string length≤8000 = ""`<br>`narration: string length≤8000 = ""`<br>`mode: voice_clone/edge/local = "local"`<br>`voice: string pattern ^[A-Za-z0-9-]{3,75}$ = "en-US-AriaNeural"`<br>`reference: string = ""`<br>`reference_text: string length≤1500 = ""`<br>`lipsync_avatar: /cli/remote = ""`<br>`consent: boolean = false` |
| `Network` | `mode*: phone/settings/profile`<br>`serial: string length≤150 = ""` |

</details>

<details>
<summary>Models O–Z · 24 schemas</summary>

| Schema | Fields, types, limits and defaults |
| --- | --- |
| `OptimizerRequest` | `keyword*: string length≥1 length≤140`<br>`draft*: string length≥1 length≤101000`<br>`country: US/CA = "US"`<br>`device: desktop/mobile = "desktop"`<br>`source: offline/saved_urls/live = "offline"`<br>`engine: dataforseo/duckduckgo/bing = "dataforseo"`<br>`confirm: boolean = false`<br>`vpn: boolean = false` |
| `Options` | `url*: string length≥8 length≤4096`<br>`max_urls: integer ≥1.0 ≤100000.0 = 100`<br>`max_depth: integer ≥0.0 ≤30.0 = 3`<br>`sitemap: string length≤4096 = ""`<br>`render_js: boolean = false`<br>`incremental: boolean = false`<br>`sample_only: boolean = false`<br>`vpn: boolean = false`<br>`extractors: list[Extractor] count≤10` |
| `Plan` | `keyword*: string length≥1 length≤120`<br>`model: string = ""`<br>`primary*: list[blogger/medium/telegraph/wordpress/wordpress_xmlrpc/ghost/webhook] count≥1 count≤4`<br>`supporting*: list[blogger/medium/telegraph/wordpress/wordpress_xmlrpc/ghost/webhook] count≥1 count≤4` |
| `Preferences` | `values: map[string, string] or null` |
| `Profile` | `profile_name*: string length≥1 length≤80`<br>`engine: camoufox/chromium = "camoufox"`<br>`user_agent: string length≤512 pattern ^[ -~]*$ = ""`<br>`viewport: string pattern ^[1-9]\d{2,3}x[1-9]\d{2,3}$ = "1280x800"`<br>`timezone: string = "America/Toronto"`<br>`locale: string pattern ^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8}){0,3}$ = "en-CA"`<br>`notes: string length≤1500 = ""`<br>`proxy_url: string length≤255 = ""`<br>`proxy_username: string length≤128 = ""`<br>`proxy_password: string length≤128 = ""`<br>`sticky_session: boolean = false` |
| `Publication` | `confirm: boolean = false`<br>`vpn: boolean = false`<br>`profile: string = ""`<br>`url: string = ""`<br>`anchor: string length≤200 pattern ^[^\n\r]*$ = ""`<br>`target: string length≤2048 = ""`<br>`recipient: string length≤254 pattern ^(?:[^@\s]+@[^@\s]+)?$ = ""`<br>`indexnow: boolean = false` |
| `PublisherSearch` | `query: string, up to 253 characters, default empty`<br>`page: integer 1–100000, default 1` |
| `PublisherDecision` | `publisher*: string length 3–253`<br>`decision*: allow/monitor/review/ignore/clear` |
| `PulseOptions` | `enabled*: strict boolean`<br>`change_pct*: number 1–100`<br>`min_count*: integer 1–1000000`<br>`points*: number 0.1–100` |
| `ReleasePair` | `baseline_id*` and `candidate_id*` are distinct positive signed 64-bit integers. `baseline_prefix` and `candidate_prefix` default to `/`. Each string accepts up to 1,024 characters at the model boundary and 240 in the path validator. |
| `Query` | `tool*: keywords/domain/gap/intersect/rank`<br>`domain: string = ""`<br>`keyword: string length≤140 = ""`<br>`competitors: list[string] count≤3`<br>`country: US/CA = "US"`<br>`device: desktop/mobile = "desktop"`<br>`confirm: boolean = false`<br>`vpn: boolean = false`<br>`include_links: boolean = false`<br>`engine: dataforseo/duckduckgo/bing or 'openpagerank' = "dataforseo"` |
| `Request` | `keyword*: string length≥1 length≤120`<br>`page: string = ""`<br>`vpn: boolean = false`<br>`limit: integer ≥1.0 ≤30.0 = 8` |
| `ResumeRequest` | `vpn: strict boolean = false`. Resume requires `true` and rejects extra keys. |
| `RuleSet` | `rules*: list[CustomRule] count≤12`. An empty array disables future checks. |
| `Schedule` | `target: string = "getpurelabs.com"`<br>`keywords: list[string] count≥1 count≤10`<br>`vpn: boolean = false`<br>`enabled*: boolean`<br>`authority: boolean = false`<br>`drafts: boolean = false`<br>`indexnow: boolean = false`<br>`placements: boolean = false` |
| `Snapshot` | `format: json/netscape = "json"`<br>`values: map[string, string]`<br>`localStorage: map[string, string]`<br>`netscape: string length≤4096 = ""` |
| `StatusRequest` | `urls*: list[string] count≥1 count≤30`<br>`proxies: boolean = false`<br>`vpn: boolean = false` |
| `Step` | `action*: open/wait/click/type/scroll/screenshot/solve_captcha/if_selector_exists/retry/sms_otp/manual_challenge`<br>`else_goto_step: integer ≥1.0 ≤81.0 or null`<br>`max_retries: integer ≥0.0 ≤5.0 = 0`<br>`backoff_seconds: number ≥0.0 ≤60.0 = 1`<br>`value: string length≤4096 = ""`<br>`selector: string length≤600 = ""` |
| `Stop` | `suppress: boolean = false` |
| `Submission` | `confirm: boolean = false`<br>`vpn: boolean = false`<br>`profile: string = ""`<br>`url: string = ""`<br>`anchor: string length≤200 pattern ^[^\n\r]*$ = ""`<br>`target: string length≤2048 = ""`<br>`recipient: string length≤254 pattern ^(?:[^@\s]+@[^@\s]+)?$ = ""` |
| `SyncInput` | `vpn*: strict boolean`<br>`confirmed*: strict boolean`. Both must be true for Google sync. |
| `Task` | `dry: boolean = true`<br>`serial: string = "SIM"`<br>`confirm: boolean = false`<br>`profile_user_id: integer ≥0.0 = 0`<br>`platform: instagram/tiktok = "instagram"`<br>`story: boolean = true`<br>`duration_minutes: number ≥0.16666666666666666 ≤60.0 = 1`<br>`niche: string length≤150 = "fitness,wellness"`<br>`source: followers/commenters = "followers"`<br>`target_username: string pattern ^@?[A-Za-z0-9_][A-Za-z0-9_.]{0,29}$ = "demo"`<br>`spintax_dm_template: string length≥1 length≤600 = "{Hi&#124;Hello}! Visit getpurelabs.com"`<br>`max_actions: integer ≥1.0 ≤20.0 = 1` |
| `Topic` | `keyword*: string length≥1 length≤140`<br>`model: string = ""`<br>`sitemap: string = ""`<br>`vpn: boolean = false`<br>`minimum: number = 3`<br>`maximum: number = 7` |
| `ValidationError` | `loc*: list[string or integer]`<br>`msg*: string`<br>`type*: string`<br>`input: any`<br>`ctx: object` |
| `Watch` | `platform*: Meta/TikTok`<br>`brand*: string length≥1 length≤120 pattern ^[^:/]+$` |

</details>

<details>
<summary>Module-qualified names · 10 schemas</summary>

| Schema | Fields, types, limits and defaults |
| --- | --- |
| `ad_swipe__api__Capture` | `board: string length≤80 = "Inbox"`<br>`tags: string length≤300 = ""`<br>`platform*: Meta/TikTok`<br>`query*: string length≥1 length≤2048`<br>`serial: string length≤150 = ""`<br>`vpn: boolean = false`<br>`limit: integer ≥1.0 ≤12.0 = 3` |
| `antidetect__workflow_builder__Run` | `csv_data: string length≤500000 = ""`<br>`name*: string`<br>`profile*: string`<br>`vpn: boolean = false` |
| `autopilot__engine__Run` | `target: string = "getpurelabs.com"`<br>`keywords: list[string] count≥1 count≤10`<br>`vpn: boolean = false`<br>`kind*: daily/videos/fixer`<br>`url: uri length≥1 length≤2083 or null` |
| `dashboard__intelligence__Capture` | `confirmed*: strict boolean`. Must be true to save. |
| `mobile_bot__scheduler__Sequence` | `dry: boolean = true`<br>`serial: string = "SIM"`<br>`confirm: boolean = false`<br>`profile_user_id: integer ≥0.0 = 0`<br>`platform: instagram/tiktok = "instagram"`<br>`story: boolean = true`<br>`duration_minutes: number ≥0.16666666666666666 ≤60.0 = 1`<br>`niche: string length≤150 = "fitness,wellness"`<br>`source: followers/commenters = "followers"`<br>`target_username: string pattern ^@?[A-Za-z0-9_][A-Za-z0-9_.]{0,29}$ = "demo"`<br>`spintax_dm_template: string length≥1 length≤600 = "{Hi&#124;Hello}! Visit getpurelabs.com"`<br>`max_actions: integer ≥1.0 ≤20.0 = 1`<br>`profiles*: list[integer] count≥1 count≤30`<br>`kind*: latest/warmup/outreach/progressive_warmup/publish_video`<br>`video: string length≤255 = ""`<br>`caption: string length≤1800 = ""`<br>`hashtags: string length≤300 = ""`<br>`day: integer ≥1.0 ≤14.0 = 1`<br>`contacts: list[string] count≤28`<br>`scheduled: number = 0`<br>`cycle: boolean = true`<br>`comment: string length≤250 = ""` |
| `outreach_crm__api__Edit` | `email: string length≤254 = ""`<br>`stage*: Prospect/Contacted/Negotiating/Content Drafted/Live`<br>`notes: string length≤4000 = ""`<br>`draft: string length≤100000 = ""`<br>`placement: uri length≥1 length≤2083 or '' = ""`<br>`target: uri length≥1 length≤2083 or '' = ""`<br>`anchor: string length≤250 = ""` |
| `outreach_crm__api__Harvest` | `campaign*: string length≥1 length≤200`<br>`urls: list[uri] count≤20`<br>`limit: integer ≥1.0 ≤20.0 = 5`<br>`vpn: boolean = false` |
| `outreach_crm__api__Sequence` | `email*: string length≥1 length≤200`<br>`subject*: string length≥1 length≤180 pattern ^[^\n\r]+$`<br>`messages*: list[string] count≥1 count≤3`<br>`days: integer ≥1.0 ≤60.0 = 4`<br>`consent: boolean = false`<br>`confirm: boolean = false` |
| `seo_engine__api__Edit` | `title*: string length≥1 length≤200 pattern ^[^\r\n]+$`<br>`meta*: string length≥1 length≤200`<br>`body*: string length≥1 length≤100000` |
| `seo_engine__domain_research__Harvest` | `queries*: list[string] count≥1 count≤10`<br>`limit: integer ≥1.0 ≤100.0 = 20`<br>`use_proxy: boolean = false`<br>`vpn: boolean = false` |

</details>

## Function index

Use this as a source map after locating a feature above. Each symbol opens its definition. The 1,176 entries cover module-level Python functions, classes and directly declared methods across the 107 modules with definitions. Test cases, nested helpers, imported functions and generated methods are excluded. Line links refer to the documented revision. After a refactor, search the linked file by symbol if line numbers move.

Two files also carry important data without defining functions. [autopilot/editorial.py](autopilot/editorial.py) holds the approved article and caption records. [video_factory/__init__.py](video_factory/__init__.py) defines the shared `DATA` root. Review the editorial records, scheduling code and idempotency tests together before changing a slug.

<details>
<summary>Root · 9 definitions</summary>

**[build_purestudio.py](build_purestudio.py)** · Create icons, compile the desktop helpers and assemble the app bundle.

[`logo`](build_purestudio.py#L21)

**[menubar_app.py](menubar_app.py)** · Connect the menu bar, engine launcher and embedded viewer.

[`PureLabsMenuBarApp`](menubar_app.py#L16) · [`PureLabsMenuBarApp.__init__`](menubar_app.py#L17) · [`PureLabsMenuBarApp._engine`](menubar_app.py#L31) · [`PureLabsMenuBarApp.start_server`](menubar_app.py#L43) · [`PureLabsMenuBarApp.restart_server`](menubar_app.py#L47) · [`PureLabsMenuBarApp.open_studio`](menubar_app.py#L51) · [`PureLabsMenuBarApp.quit_app`](menubar_app.py#L55)

**[verify_routes.py](verify_routes.py)** · Compare exercised method and path pairs with the FastAPI contract.

[`main`](verify_routes.py#L8)

</details>

<details>
<summary>dashboard · 119 definitions</summary>

**[dashboard/app.py](dashboard/app.py)** · Lifecycle, origin checks, page routes, file serving and video job persistence.

[`lifespan`](dashboard/app.py#L31) · [`run_workers`](dashboard/app.py#L44) · [`local_writes`](dashboard/app.py#L82) · [`query`](dashboard/app.py#L113) · [`init_db`](dashboard/app.py#L119) · [`update`](dashboard/app.py#L128) · [`run`](dashboard/app.py#L138) · [`Job`](dashboard/app.py#L157) · [`submit`](dashboard/app.py#L168) · [`jobs`](dashboard/app.py#L183) · [`video`](dashboard/app.py#L205) · [`intelligence_view`](dashboard/app.py#L217) · [`research_css`](dashboard/app.py#L222) · [`research_js`](dashboard/app.py#L227) · [`reports_js`](dashboard/app.py#L232) · [`perception_js`](dashboard/app.py#L237) · [`keywords_js`](dashboard/app.py#L242) · [`writing_js`](dashboard/app.py#L247) · [`studio_bridge`](dashboard/app.py#L252) · [`home`](dashboard/app.py#L258) · [`growth`](dashboard/app.py#L263) · [`studio_workbench`](dashboard/app.py#L268) · [`fleet`](dashboard/app.py#L273) · [`video_factory`](dashboard/app.py#L278) · [`shell`](dashboard/app.py#L283) · [`style`](dashboard/app.py#L288) · [`mobile`](dashboard/app.py#L293) · [`browser_profiles`](dashboard/app.py#L298) · [`settings_page`](dashboard/app.py#L303) · [`ads_page`](dashboard/app.py#L312) · [`audit_page`](dashboard/app.py#L320) · [`outreach_page`](dashboard/app.py#L325) · [`studio`](dashboard/app.py#L341) · [`seo`](dashboard/app.py#L349) · [`Composition`](dashboard/app.py#L357) · [`media`](dashboard/app.py#L373) · [`batch_process`](dashboard/app.py#L380) · [`enqueue_video`](dashboard/app.py#L418) · [`subtitles`](dashboard/app.py#L455) · [`trial_js`](dashboard/app.py#L468) · [`enterprise_js`](dashboard/app.py#L473) · [`enterprise_styles`](dashboard/app.py#L478) · [`portable_report`](dashboard/app.py#L483) · [`positions_js`](dashboard/app.py#L488) · [`operations_js`](dashboard/app.py#L493) · [`evidence_charts_js`](dashboard/app.py#L498)

**[autopilot/reference_watch.py](autopilot/reference_watch.py)** · One-shot, operator-selected public evidence checks. No mail, posting or campaign credit.

[`_database`](autopilot/reference_watch.py#L30) · [`_public`](autopilot/reference_watch.py#L60) · [`_selected`](autopilot/reference_watch.py#L66) · [`enqueue_many`](autopilot/reference_watch.py#L82) · [`enqueue`](autopilot/reference_watch.py#L112) · [`_next`](autopilot/reference_watch.py#L116) · [`_prepare`](autopilot/reference_watch.py#L151) · [`_render`](autopilot/reference_watch.py#L172) · [`_matches`](autopilot/reference_watch.py#L206) · [`_inspect`](autopilot/reference_watch.py#L225) · [`_save`](autopilot/reference_watch.py#L237) · [`check`](autopilot/reference_watch.py#L255) · [`_preview`](autopilot/reference_watch.py#L293) · [`snapshot`](autopilot/reference_watch.py#L306)

**[seo_engine/action_history.py](seo_engine/action_history.py)** · Bounded operator activity for the local Intelligence API. No request bodies.

[`_open`](seo_engine/action_history.py#L12) · [`record`](seo_engine/action_history.py#L32) · [`snapshot`](seo_engine/action_history.py#L45)

**[seo_engine/bing_performance.py](seo_engine/bing_performance.py)** · Private Bing Webmaster Tools AI Performance CSV history.

[`_now`](seo_engine/bing_performance.py#L32) · [`_date`](seo_engine/bing_performance.py#L36) · [`_page`](seo_engine/bing_performance.py#L45) · [`_parse`](seo_engine/bing_performance.py#L51) · [`_database`](seo_engine/bing_performance.py#L102) · [`_counts`](seo_engine/bing_performance.py#L138) · [`ingest`](seo_engine/bing_performance.py#L145) · [`_page_counts`](seo_engine/bing_performance.py#L162) · [`_history`](seo_engine/bing_performance.py#L171) · [`snapshot`](seo_engine/bing_performance.py#L178)

**[seo_engine/local_answers.py](seo_engine/local_answers.py)** · Daily, opt-in local answer samples. No remote model calls or search evidence.

[`_now`](seo_engine/local_answers.py#L34) · [`_local`](seo_engine/local_answers.py#L38) · [`_remote`](seo_engine/local_answers.py#L44) · [`_tagged`](seo_engine/local_answers.py#L48) · [`_request`](seo_engine/local_answers.py#L52) · [`_installed`](seo_engine/local_answers.py#L79) · [`models`](seo_engine/local_answers.py#L100) · [`_evidence`](seo_engine/local_answers.py#L108) · [`_sample`](seo_engine/local_answers.py#L134) · [`_db`](seo_engine/local_answers.py#L149) · [`_config`](seo_engine/local_answers.py#L186) · [`configure`](seo_engine/local_answers.py#L195) · [`_active`](seo_engine/local_answers.py#L216) · [`_state`](seo_engine/local_answers.py#L222) · [`_finish`](seo_engine/local_answers.py#L237) · [`_run`](seo_engine/local_answers.py#L243) · [`_start`](seo_engine/local_answers.py#L279) · [`tick`](seo_engine/local_answers.py#L302) · [`start`](seo_engine/local_answers.py#L313) · [`_rate`](seo_engine/local_answers.py#L323) · [`_metrics`](seo_engine/local_answers.py#L327) · [`_rows`](seo_engine/local_answers.py#L339) · [`_overlap`](seo_engine/local_answers.py#L352) · [`snapshot`](seo_engine/local_answers.py#L371)

**[seo_engine/paired_google.py](seo_engine/paired_google.py)** · Local history for explicit transfers from the paired Admin Studio tab.

[`_now`](seo_engine/paired_google.py#L67) · [`_dates`](seo_engine/paired_google.py#L71) · [`_require`](seo_engine/paired_google.py#L77) · [`_object`](seo_engine/paired_google.py#L82) · [`_measure`](seo_engine/paired_google.py#L86) · [`_label`](seo_engine/paired_google.py#L113) · [`_rows`](seo_engine/paired_google.py#L126) · [`_validate`](seo_engine/paired_google.py#L141) · [`_database`](seo_engine/paired_google.py#L174) · [`_encode`](seo_engine/paired_google.py#L203) · [`_totals`](seo_engine/paired_google.py#L207) · [`ingest`](seo_engine/paired_google.py#L212) · [`_flat`](seo_engine/paired_google.py#L230) · [`_share`](seo_engine/paired_google.py#L240) · [`_compare`](seo_engine/paired_google.py#L244) · [`_period`](seo_engine/paired_google.py#L254) · [`_detail`](seo_engine/paired_google.py#L260) · [`_review`](seo_engine/paired_google.py#L275) · [`_load`](seo_engine/paired_google.py#L291) · [`snapshot`](seo_engine/paired_google.py#L317)

**[seo_engine/reference_index.py](seo_engine/reference_index.py)** · Private, offline index of operator-supplied external reference exports.

[`_Input`](seo_engine/reference_index.py#L56) · [`_rows`](seo_engine/reference_index.py#L83) · [`_columns`](seo_engine/reference_index.py#L100) · [`_date`](seo_engine/reference_index.py#L129) · [`_metadata`](seo_engine/reference_index.py#L140) · [`_terms`](seo_engine/reference_index.py#L158) · [`_clean`](seo_engine/reference_index.py#L162) · [`_below`](seo_engine/reference_index.py#L167) · [`_url`](seo_engine/reference_index.py#L171) · [`_record`](seo_engine/reference_index.py#L177) · [`_private`](seo_engine/reference_index.py#L205) · [`_schema`](seo_engine/reference_index.py#L220) · [`_stage`](seo_engine/reference_index.py#L246) · [`_fulltext`](seo_engine/reference_index.py#L271) · [`_update_text`](seo_engine/reference_index.py#L275) · [`_commit`](seo_engine/reference_index.py#L294) · [`import_file`](seo_engine/reference_index.py#L314) · [`_reader`](seo_engine/reference_index.py#L342) · [`candidates`](seo_engine/reference_index.py#L357) · [`_filters`](seo_engine/reference_index.py#L372) · [`_where`](seo_engine/reference_index.py#L414) · [`_search`](seo_engine/reference_index.py#L447) · [`search`](seo_engine/reference_index.py#L501) · [`snapshot`](seo_engine/reference_index.py#L514)

**[site_auditor/render_delta.py](site_auditor/render_delta.py)** · Compare one public response with its existing offline Chromium replay.

[`probe`](site_auditor/render_delta.py#L64) · [`_root`](site_auditor/render_delta.py#L77) · [`eligible`](site_auditor/render_delta.py#L84) · [`measure`](site_auditor/render_delta.py#L92) · [`_counts`](site_auditor/render_delta.py#L123) · [`_shadow`](site_auditor/render_delta.py#L128) · [`_timings`](site_auditor/render_delta.py#L136) · [`compare`](site_auditor/render_delta.py#L143) · [`_decode`](site_auditor/render_delta.py#L156) · [`_empty`](site_auditor/render_delta.py#L186) · [`_append`](site_auditor/render_delta.py#L190) · [`_page`](site_auditor/render_delta.py#L195) · [`_read`](site_auditor/render_delta.py#L230) · [`snapshot`](site_auditor/render_delta.py#L293)

**[dashboard/intelligence.py](dashboard/intelligence.py)** · Assemble SEO reports, process imports, validate commands and request bounded network checks.

[`RecordedRoute`](dashboard/intelligence.py#L32) · [`_empty_draft`](dashboard/intelligence.py#L66) · [`_ai_reports`](dashboard/intelligence.py#L72) · [`CSVInput`](dashboard/intelligence.py#L107) · [`LogInput`](dashboard/intelligence.py#L112) · [`BrandFilters`](dashboard/intelligence.py#L116) · [`KeywordFilters`](dashboard/intelligence.py#L125) · [`DomainInput`](dashboard/intelligence.py#L138) · [`EditorialEvent`](dashboard/intelligence.py#L143) · [`CustomRule`](dashboard/intelligence.py#L152) · [`RuleSet`](dashboard/intelligence.py#L160) · [`SyncInput`](dashboard/intelligence.py#L165) · [`PublisherDecision`](dashboard/intelligence.py#L171) · [`ReleasePair`](dashboard/intelligence.py#L177) · [`PulseOptions`](dashboard/intelligence.py#L185) · [`Capture`](dashboard/intelligence.py#L193) · [`Command`](dashboard/intelligence.py#L198) · [`_module`](dashboard/intelligence.py#L212) · [`_reports`](dashboard/intelligence.py#L222) · [`_campaign`](dashboard/intelligence.py#L230) · [`dashboard`](dashboard/intelligence.py#L236) · [`_import`](dashboard/intelligence.py#L241) · [`profile`](dashboard/intelligence.py#L251) · [`add_comparison`](dashboard/intelligence.py#L257) · [`add_market`](dashboard/intelligence.py#L262) · [`add_perception`](dashboard/intelligence.py#L268) · [`filter_perception`](dashboard/intelligence.py#L274) · [`explore_terms`](dashboard/intelligence.py#L280) · [`_private_body`](dashboard/intelligence.py#L288) · [`analyze_draft`](dashboard/intelligence.py#L308) · [`import_logs`](dashboard/intelligence.py#L321) · [`configure_checks`](dashboard/intelligence.py#L333) · [`log_decision`](dashboard/intelligence.py#L338) · [`add_links`](dashboard/intelligence.py#L345) · [`add_console`](dashboard/intelligence.py#L350) · [`add_rankings`](dashboard/intelligence.py#L355) · [`add_answers`](dashboard/intelligence.py#L360) · [`sync_performance`](dashboard/intelligence.py#L365) · [`observe_answer`](dashboard/intelligence.py#L373) · [`_summary`](dashboard/intelligence.py#L377) · [`command`](dashboard/intelligence.py#L418) · [`import_social`](dashboard/intelligence.py#L449) · [`import_maps`](dashboard/intelligence.py#L454) · [`save_publisher_review`](dashboard/intelligence.py#L459) · [`compare_releases`](dashboard/intelligence.py#L464) · [`configure_history`](dashboard/intelligence.py#L469) · [`_capture`](dashboard/intelligence.py#L473) · [`capture_history`](dashboard/intelligence.py#L480) · [`daily_check`](dashboard/intelligence.py#L486) · [`scheduled_report`](dashboard/intelligence.py#L491) · [`worker`](dashboard/intelligence.py#L496) · [`positions_export`](dashboard/intelligence.py#L515) · [`PublisherSearch`](dashboard/intelligence.py#L526) · [`search_publishers`](dashboard/intelligence.py#L533) · [`search_web_index`](dashboard/intelligence.py#L538) · [`track_prompt`](dashboard/intelligence.py#L543) · [`update_task`](dashboard/intelligence.py#L548) · [`task_history`](dashboard/intelligence.py#L553) · [`configure_delivery`](dashboard/intelligence.py#L560) · [`generate_report`](dashboard/intelligence.py#L565) · [`report_download`](dashboard/intelligence.py#L572) · [`compare_experiment`](dashboard/intelligence.py#L581) · [`import_references`](dashboard/intelligence.py#L586) · [`find_references`](dashboard/intelligence.py#L609) · [`approve_sources`](dashboard/intelligence.py#L614) · [`save_google`](dashboard/intelligence.py#L621) · [`list_local_models`](dashboard/intelligence.py#L627) · [`configure_local_models`](dashboard/intelligence.py#L632) · [`test_local_models`](dashboard/intelligence.py#L637) · [`save_bing`](dashboard/intelligence.py#L642)

**[dashboard/settings.py](dashboard/settings.py)** · Public settings view, input validation, credential files and service checks.

[`bootstrap`](dashboard/settings.py#L50) · [`read`](dashboard/settings.py#L76) · [`protect_credentials`](dashboard/settings.py#L92) · [`capsolver_input_error`](dashboard/settings.py#L123) · [`save`](dashboard/settings.py#L132) · [`test_mail`](dashboard/settings.py#L206) · [`test_wordpress`](dashboard/settings.py#L241) · [`check_account`](dashboard/settings.py#L301) · [`probe`](dashboard/settings.py#L348) · [`check`](dashboard/settings.py#L399) · [`hide_callback_query`](dashboard/settings.py#L422) · [`wordpress_connect`](dashboard/settings.py#L437) · [`finish_wordpress`](dashboard/settings.py#L455) · [`wordpress_callback`](dashboard/settings.py#L483)

</details>

<details>
<summary>autopilot · 167 definitions</summary>

**[autopilot/authority_watch.py](autopilot/authority_watch.py)** · Save daily authority results and distinguish absent data from a failed request.

[`check`](autopilot/authority_watch.py#L12)

**[autopilot/bot_access.py](autopilot/bot_access.py)** · Evaluate crawler permissions against robots rules.

[`_pages`](autopilot/bot_access.py#L21) · [`_policy`](autopilot/bot_access.py#L37) · [`check`](autopilot/bot_access.py#L48)

**[autopilot/campaigns.py](autopilot/campaigns.py)** · Claim five-minute checks, rotate targets and summarize results.

[`_eligible`](autopilot/campaigns.py#L78) · [`_enabled`](autopilot/campaigns.py#L84) · [`_clock`](autopilot/campaigns.py#L90) · [`_leads`](autopilot/campaigns.py#L120) · [`_save_leads`](autopilot/campaigns.py#L132) · [`_tracking`](autopilot/campaigns.py#L155) · [`_baseline`](autopilot/campaigns.py#L160) · [`_goal`](autopilot/campaigns.py#L172) · [`_claim`](autopilot/campaigns.py#L216) · [`_search_result`](autopilot/campaigns.py#L232) · [`overview`](autopilot/campaigns.py#L243) · [`targets`](autopilot/campaigns.py#L254) · [`_market`](autopilot/campaigns.py#L269) · [`_cooldown_note`](autopilot/campaigns.py#L277) · [`activity`](autopilot/campaigns.py#L295) · [`run_due`](autopilot/campaigns.py#L328) · [`worker`](autopilot/campaigns.py#L457)

**[autopilot/distribution.py](autopilot/distribution.py)** · Coordinate the fixed editorial calendar, receipts and handoff of approved videos.

[`enable_links`](autopilot/distribution.py#L19) · [`record_published`](autopilot/distribution.py#L29) · [`register_clips`](autopilot/distribution.py#L42) · [`setup`](autopilot/distribution.py#L57) · [`main`](autopilot/distribution.py#L99)

**[autopilot/earned.py](autopilot/earned.py)** · Maintain verified referring edges and query the citation graph.

[`_init`](autopilot/earned.py#L40) · [`_page`](autopilot/earned.py#L49) · [`_domain`](autopilot/earned.py#L58) · [`_direct`](autopilot/earned.py#L62) · [`_matches`](autopilot/earned.py#L66) · [`_observations`](autopilot/earned.py#L71) · [`_fresh`](autopilot/earned.py#L96) · [`_referrers`](autopilot/earned.py#L103) · [`_details`](autopilot/earned.py#L126) · [`_paths`](autopilot/earned.py#L139) · [`summary`](autopilot/earned.py#L217) · [`register`](autopilot/earned.py#L221) · [`_claim`](autopilot/earned.py#L253) · [`_read`](autopilot/earned.py#L265) · [`check`](autopilot/earned.py#L280)

**[autopilot/engine.py](autopilot/engine.py)** · Store the plan, claim runs, coordinate steps and build dashboard state.

[`Plan`](autopilot/engine.py#L40) · [`Schedule`](autopilot/engine.py#L60) · [`Run`](autopilot/engine.py#L68) · [`database`](autopilot/engine.py#L74) · [`options`](autopilot/engine.py#L99) · [`active`](autopilot/engine.py#L108) · [`status`](autopilot/engine.py#L122) · [`overview`](autopilot/engine.py#L142) · [`insert`](autopilot/engine.py#L206) · [`start_pure_growth`](autopilot/engine.py#L213) · [`schedule`](autopilot/engine.py#L237) · [`enqueue`](autopilot/engine.py#L267) · [`log`](autopilot/engine.py#L293) · [`research`](autopilot/engine.py#L301) · [`research_term`](autopilot/engine.py#L327) · [`fixes`](autopilot/engine.py#L383) · [`audit_site`](autopilot/engine.py#L415) · [`daily_step`](autopilot/engine.py#L503) · [`videos`](autopilot/engine.py#L519) · [`claim`](autopilot/engine.py#L553) · [`tick`](autopilot/engine.py#L581) · [`recover`](autopilot/engine.py#L639) · [`worker`](autopilot/engine.py#L654)

**[autopilot/link_watch.py](autopilot/link_watch.py)** · Revisit saved placements and reconcile their verification evidence.

[`_add_evidence`](autopilot/link_watch.py#L38) · [`_init`](autopilot/link_watch.py#L46) · [`_public`](autopilot/link_watch.py#L57) · [`_records`](autopilot/link_watch.py#L70) · [`summary`](autopilot/link_watch.py#L95) · [`_claim`](autopilot/link_watch.py#L118) · [`_fetch`](autopilot/link_watch.py#L129) · [`_Anchor`](autopilot/link_watch.py#L141) · [`_Anchor.flags`](autopilot/link_watch.py#L148) · [`_Anchor.evidence`](autopilot/link_watch.py#L151) · [`_hidden`](autopilot/link_watch.py#L155) · [`_inspect`](autopilot/link_watch.py#L160) · [`_result`](autopilot/link_watch.py#L198) · [`_record`](autopilot/link_watch.py#L217) · [`_capture`](autopilot/link_watch.py#L247) · [`check`](autopilot/link_watch.py#L256)

**[autopilot/page_changes.py](autopilot/page_changes.py)** · Compare public audit snapshots, queue changes and reconcile notifications.

[`delivery_summary`](autopilot/page_changes.py#L22) · [`_eligible`](autopilot/page_changes.py#L61) · [`_signature`](autopilot/page_changes.py#L79) · [`_candidates`](autopilot/page_changes.py#L88) · [`_stage`](autopilot/page_changes.py#L156) · [`_discard`](autopilot/page_changes.py#L184) · [`_queue`](autopilot/page_changes.py#L194) · [`check`](autopilot/page_changes.py#L228)

**[autopilot/private_drafts.py](autopilot/private_drafts.py)** · Turn eligible observations into private, deduplicated drafts.

[`_words`](autopilot/private_drafts.py#L106) · [`_duplicate`](autopilot/private_drafts.py#L113) · [`_known`](autopilot/private_drafts.py#L123) · [`_available`](autopilot/private_drafts.py#L130) · [`remaining`](autopilot/private_drafts.py#L149) · [`_local_url`](autopilot/private_drafts.py#L159) · [`_installed`](autopilot/private_drafts.py#L169) · [`_select`](autopilot/private_drafts.py#L178) · [`_compose`](autopilot/private_drafts.py#L195) · [`_save`](autopilot/private_drafts.py#L225) · [`check`](autopilot/private_drafts.py#L245)

**[autopilot/proposals.py](autopilot/proposals.py)** · Rank local page analysis for the activity log.

[`collect`](autopilot/proposals.py#L11)

**[autopilot/publisher_register.py](autopilot/publisher_register.py)** · Record manual editorial outcomes, group aliases by parent and track pending work.

[`_domain`](autopilot/publisher_register.py#L16) · [`record`](autopilot/publisher_register.py#L28) · [`_read`](autopilot/publisher_register.py#L68) · [`excluded`](autopilot/publisher_register.py#L79) · [`snapshot`](autopilot/publisher_register.py#L83)

**[autopilot/publisher_research.py](autopilot/publisher_research.py)** · Read possible editorial invitations with shared source limits and manual review.

[`_source`](autopilot/publisher_research.py#L93) · [`_reader`](autopilot/publisher_research.py#L102) · [`_local`](autopilot/publisher_research.py#L115) · [`exclusions`](autopilot/publisher_research.py#L154) · [`_inputs`](autopilot/publisher_research.py#L162) · [`_inspect`](autopilot/publisher_research.py#L187) · [`_capture`](autopilot/publisher_research.py#L224) · [`_day`](autopilot/publisher_research.py#L229) · [`_claim`](autopilot/publisher_research.py#L233) · [`scan`](autopilot/publisher_research.py#L258) · [`snapshot`](autopilot/publisher_research.py#L302)

**[autopilot/referral_search.py](autopilot/referral_search.py)** · Discover potential references and group publishing domains.

[`Review`](autopilot/referral_search.py#L48) · [`Review.discard_leads`](autopilot/referral_search.py#L64) · [`Review.topic`](autopilot/referral_search.py#L70) · [`_retry_seconds`](autopilot/referral_search.py#L74) · [`publisher`](autopilot/referral_search.py#L85) · [`parent`](autopilot/referral_search.py#L112) · [`suppressed`](autopilot/referral_search.py#L117) · [`_page`](autopilot/referral_search.py#L131) · [`_priority`](autopilot/referral_search.py#L140) · [`discover`](autopilot/referral_search.py#L158)

**[autopilot/research_shorts.py](autopilot/research_shorts.py)** · Build the approved educational video assets and captions.

[`Scene`](autopilot/research_shorts.py#L24) · [`_font`](autopilot/research_shorts.py#L87) · [`_text`](autopilot/research_shorts.py#L97) · [`_ease`](autopilot/research_shorts.py#L106) · [`_mark`](autopilot/research_shorts.py#L111) · [`_table`](autopilot/research_shorts.py#L117) · [`_figure`](autopilot/research_shorts.py#L133) · [`_frame`](autopilot/research_shorts.py#L209) · [`_encoder`](autopilot/research_shorts.py#L242) · [`_render`](autopilot/research_shorts.py#L253) · [`_digest`](autopilot/research_shorts.py#L273) · [`render_all`](autopilot/research_shorts.py#L278)

**[autopilot/resource_rotation.py](autopilot/resource_rotation.py)** · Load verified research paths from the local sitemap audit.

[`public_resources`](autopilot/resource_rotation.py#L45)

**[autopilot/source_index.py](autopilot/source_index.py)** · Index public teaching references on parsed sources and propose exact pairs for independent verification.

[`_owned`](autopilot/source_index.py#L22) · [`_public`](autopilot/source_index.py#L30) · [`_init`](autopilot/source_index.py#L40) · [`capture`](autopilot/source_index.py#L48) · [`_read`](autopilot/source_index.py#L93) · [`candidates`](autopilot/source_index.py#L119) · [`snapshot`](autopilot/source_index.py#L146)

**[autopilot/tiktok.py](autopilot/tiktok.py)** · Resolve Main clips and protect single attempts with claims and receipts.

[`_asset`](autopilot/tiktok.py#L24) · [`status`](autopilot/tiktok.py#L39) · [`_record`](autopilot/tiktok.py#L49) · [`run`](autopilot/tiktok.py#L54) · [`main`](autopilot/tiktok.py#L79)

**[autopilot/wp_calendar.py](autopilot/wp_calendar.py)** · Reconcile approved WordPress.com articles with the remote calendar.

[`CalendarError`](autopilot/wp_calendar.py#L40) · [`_body`](autopilot/wp_calendar.py#L44) · [`_normalized`](autopilot/wp_calendar.py#L48) · [`_field`](autopilot/wp_calendar.py#L58) · [`_stamp`](autopilot/wp_calendar.py#L63) · [`_verify`](autopilot/wp_calendar.py#L68) · [`_read`](autopilot/wp_calendar.py#L94) · [`_preflight`](autopilot/wp_calendar.py#L101) · [`_public_story`](autopilot/wp_calendar.py#L116) · [`_find`](autopilot/wp_calendar.py#L126) · [`_create`](autopilot/wp_calendar.py#L147) · [`_record`](autopilot/wp_calendar.py#L168) · [`enroll`](autopilot/wp_calendar.py#L185) · [`main`](autopilot/wp_calendar.py#L235)

</details>

<details>
<summary>seo_engine · 515 definitions</summary>

**[seo_engine/ai_visibility.py](seo_engine/ai_visibility.py)** · Validate public answer observations, deduplicate sources and summarize citations by provider and prompt.

[`_url`](seo_engine/ai_visibility.py#L51) · [`_answer`](seo_engine/ai_visibility.py#L66) · [`_observed`](seo_engine/ai_visibility.py#L85) · [`_validate`](seo_engine/ai_visibility.py#L98) · [`_decode`](seo_engine/ai_visibility.py#L124) · [`_writer`](seo_engine/ai_visibility.py#L129) · [`_insert`](seo_engine/ai_visibility.py#L149) · [`record`](seo_engine/ai_visibility.py#L164) · [`import_csv`](seo_engine/ai_visibility.py#L171) · [`_rows`](seo_engine/ai_visibility.py#L211) · [`_hosts`](seo_engine/ai_visibility.py#L255) · [`_pct`](seo_engine/ai_visibility.py#L260) · [`_stats`](seo_engine/ai_visibility.py#L264) · [`_group`](seo_engine/ai_visibility.py#L276) · [`_queue`](seo_engine/ai_visibility.py#L283) · [`_changes`](seo_engine/ai_visibility.py#L297) · [`snapshot`](seo_engine/ai_visibility.py#L327)

**[seo_engine/answer_competition.py](seo_engine/answer_competition.py)** · Compare reviewed answers by provider, prompt, brand and cited host.

[`_host`](seo_engine/answer_competition.py#L17) · [`_role`](seo_engine/answer_competition.py#L21) · [`_sample`](seo_engine/answer_competition.py#L31) · [`_votes`](seo_engine/answer_competition.py#L55) · [`_matched`](seo_engine/answer_competition.py#L67) · [`_stats`](seo_engine/answer_competition.py#L83) · [`_breakdown`](seo_engine/answer_competition.py#L93) · [`_overlap`](seo_engine/answer_competition.py#L100) · [`_sources`](seo_engine/answer_competition.py#L125) · [`_changes`](seo_engine/answer_competition.py#L158) · [`_gaps`](seo_engine/answer_competition.py#L181) · [`snapshot`](seo_engine/answer_competition.py#L220)

**[seo_engine/api.py](seo_engine/api.py)** · Orchestrate research, draft editing, rendering, publishing and confirmation.

[`Topic`](seo_engine/api.py#L20) · [`Edit`](seo_engine/api.py#L30) · [`Submission`](seo_engine/api.py#L37) · [`Publication`](seo_engine/api.py#L47) · [`run`](seo_engine/api.py#L51) · [`logs`](seo_engine/api.py#L66) · [`state`](seo_engine/api.py#L71) · [`results`](seo_engine/api.py#L87) · [`collect`](seo_engine/api.py#L95) · [`generate`](seo_engine/api.py#L108) · [`draft`](seo_engine/api.py#L113) · [`edit`](seo_engine/api.py#L121) · [`download`](seo_engine/api.py#L136) · [`queue_publication`](seo_engine/api.py#L148) · [`publish`](seo_engine/api.py#L170) · [`notify`](seo_engine/api.py#L207) · [`MailCheck`](seo_engine/api.py#L213) · [`confirmation`](seo_engine/api.py#L221)

**[seo_engine/authority.py](seo_engine/authority.py)** · Look up authority metrics and interpret provider status.

[`_headers`](seo_engine/authority.py#L13) · [`_payload`](seo_engine/authority.py#L20) · [`test_key`](seo_engine/authority.py#L53) · [`_score`](seo_engine/authority.py#L82) · [`_count`](seo_engine/authority.py#L88) · [`report`](seo_engine/authority.py#L94)

**[seo_engine/backlink_explorer.py](seo_engine/backlink_explorer.py)** · Group observed links by publisher, source, destination, anchor and restriction.

[`_row`](seo_engine/backlink_explorer.py#L25) · [`_anchor`](seo_engine/backlink_explorer.py#L70) · [`_group`](seo_engine/backlink_explorer.py#L74) · [`_domains`](seo_engine/backlink_explorer.py#L81) · [`_anchors`](seo_engine/backlink_explorer.py#L99) · [`_pages`](seo_engine/backlink_explorer.py#L126) · [`_flags`](seo_engine/backlink_explorer.py#L142) · [`_attributes`](seo_engine/backlink_explorer.py#L168) · [`_changes`](seo_engine/backlink_explorer.py#L186) · [`snapshot`](seo_engine/backlink_explorer.py#L195)

**[seo_engine/channel_intel.py](seo_engine/channel_intel.py)** · Validate daily social observations and local grids, then compare equivalent samples.

[`_label`](seo_engine/channel_intel.py#L39) · [`_number`](seo_engine/channel_intel.py#L45) · [`_social_values`](seo_engine/channel_intel.py#L51) · [`_map_values`](seo_engine/channel_intel.py#L62) · [`_parse`](seo_engine/channel_intel.py#L76) · [`_store`](seo_engine/channel_intel.py#L109) · [`import_social`](seo_engine/channel_intel.py#L149) · [`import_maps`](seo_engine/channel_intel.py#L154) · [`_read`](seo_engine/channel_intel.py#L159) · [`_pct`](seo_engine/channel_intel.py#L164) · [`_opportunity`](seo_engine/channel_intel.py#L168) · [`_totals`](seo_engine/channel_intel.py#L174) · [`_week`](seo_engine/channel_intel.py#L182) · [`_social_panel`](seo_engine/channel_intel.py#L194) · [`social_snapshot`](seo_engine/channel_intel.py#L255) · [`_grid_summary`](seo_engine/channel_intel.py#L294) · [`_movement`](seo_engine/channel_intel.py#L305) · [`_map_series`](seo_engine/channel_intel.py#L316) · [`map_snapshot`](seo_engine/channel_intel.py#L360)

**[seo_engine/citation_coverage.py](seo_engine/citation_coverage.py)** · Rank educational coverage gaps, distinguish evidence by destination and flag previously observed links that require review.

[`_open`](seo_engine/citation_coverage.py#L19) · [`_audit`](seo_engine/citation_coverage.py#L23) · [`snapshot`](seo_engine/citation_coverage.py#L48)

**[seo_engine/competitive.py](seo_engine/competitive.py)** · Compare domain positions and paid headlines for dated markets and matching coverage.

[`_sensitive`](seo_engine/competitive.py#L33) · [`_host`](seo_engine/competitive.py#L39) · [`_number`](seo_engine/competitive.py#L46) · [`_record`](seo_engine/competitive.py#L57) · [`_parse`](seo_engine/competitive.py#L93) · [`import_csv`](seo_engine/competitive.py#L124) · [`_markets`](seo_engine/competitive.py#L164) · [`_cache`](seo_engine/competitive.py#L196) · [`_gap`](seo_engine/competitive.py#L215) · [`_same_panel`](seo_engine/competitive.py#L229) · [`_series`](seo_engine/competitive.py#L234) · [`_analyze`](seo_engine/competitive.py#L256) · [`snapshot`](seo_engine/competitive.py#L334)

**[seo_engine/content_generator.py](seo_engine/content_generator.py)** · Access local text generation, parse content and build drafts.

[`ollama_url`](seo_engine/content_generator.py#L10) · [`schema`](seo_engine/content_generator.py#L19) · [`models`](seo_engine/content_generator.py#L28) · [`template`](seo_engine/content_generator.py#L41) · [`generate`](seo_engine/content_generator.py#L64)

**[seo_engine/content_planner.py](seo_engine/content_planner.py)** · Match local evidence to educational briefs and possible internal links.

[`_rows`](seo_engine/content_planner.py#L66) · [`_topic`](seo_engine/content_planner.py#L71) · [`_asset`](seo_engine/content_planner.py#L80) · [`_number`](seo_engine/content_planner.py#L87) · [`_links`](seo_engine/content_planner.py#L91) · [`plan`](seo_engine/content_planner.py#L105)

**[seo_engine/crawl_compare.py](seo_engine/crawl_compare.py)** · Compare metadata and issue changes in comparable public crawls.

[`_empty`](seo_engine/crawl_compare.py#L29) · [`_read`](seo_engine/crawl_compare.py#L34) · [`_observe`](seo_engine/crawl_compare.py#L88) · [`snapshot`](seo_engine/crawl_compare.py#L136)

**[seo_engine/domain_profile.py](seo_engine/domain_profile.py)** · Combine a single host's observed positions, imported backlinks and local audit.

[`_links`](seo_engine/domain_profile.py#L8) · [`snapshot`](seo_engine/domain_profile.py#L31)

**[seo_engine/domain_research.py](seo_engine/domain_research.py)** · Analyze domains, store research targets and run batch lookups.

[`Request`](seo_engine/domain_research.py#L21) · [`init`](seo_engine/domain_research.py#L28) · [`listing`](seo_engine/domain_research.py#L34) · [`links`](seo_engine/domain_research.py#L39) · [`inspect`](seo_engine/domain_research.py#L60) · [`scan`](seo_engine/domain_research.py#L102) · [`StatusRequest`](seo_engine/domain_research.py#L150) · [`check`](seo_engine/domain_research.py#L157) · [`Harvest`](seo_engine/domain_research.py#L185) · [`targets`](seo_engine/domain_research.py#L192) · [`harvested`](seo_engine/domain_research.py#L199) · [`harvest`](seo_engine/domain_research.py#L204) · [`Bulk`](seo_engine/domain_research.py#L244) · [`expand`](seo_engine/domain_research.py#L254) · [`check_chain`](seo_engine/domain_research.py#L276) · [`rdap`](seo_engine/domain_research.py#L340) · [`bulk`](seo_engine/domain_research.py#L397) · [`organic_target`](seo_engine/domain_research.py#L419) · [`parse_organic`](seo_engine/domain_research.py#L455) · [`_organic_page`](seo_engine/domain_research.py#L459) · [`public_search_client`](seo_engine/domain_research.py#L499) · [`free_serp`](seo_engine/domain_research.py#L515) · [`free_keywords`](seo_engine/domain_research.py#L528)

**[seo_engine/first_party.py](seo_engine/first_party.py)** · Read configured Google properties on explicit request and cache dated comparison reports.

[`_Unavailable`](seo_engine/first_party.py#L37) · [`_identity`](seo_engine/first_party.py#L41) · [`_read_account`](seo_engine/first_party.py#L53) · [`_connect`](seo_engine/first_party.py#L71) · [`_windows`](seo_engine/first_party.py#L112) · [`_number`](seo_engine/first_party.py#L118) · [`_gsc`](seo_engine/first_party.py#L125) · [`_ga4`](seo_engine/first_party.py#L212) · [`_run`](seo_engine/first_party.py#L275) · [`sync`](seo_engine/first_party.py#L323) · [`snapshot`](seo_engine/first_party.py#L328)

**[seo_engine/experiments.py](seo_engine/experiments.py)** · Compare preassigned test and control URLs across adjacent Search Console windows.

[`_empty`](seo_engine/experiments.py#L38) · [`_load`](seo_engine/experiments.py#L46) · [`snapshot`](seo_engine/experiments.py#L77) · [`_validate`](seo_engine/experiments.py#L111) · [`_validate_groups`](seo_engine/experiments.py#L118) · [`_aggregate`](seo_engine/experiments.py#L138) · [`_rounded`](seo_engine/experiments.py#L149) · [`_diff`](seo_engine/experiments.py#L153) · [`_sensitivity`](seo_engine/experiments.py#L157) · [`analyze`](seo_engine/experiments.py#L171) · [`_parse_daily`](seo_engine/experiments.py#L240) · [`_save_daily`](seo_engine/experiments.py#L289) · [`_read_daily`](seo_engine/experiments.py#L312) · [`_interval`](seo_engine/experiments.py#L330) · [`_statistics`](seo_engine/experiments.py#L372) · [`_page_range`](seo_engine/experiments.py#L405) · [`_daily_report`](seo_engine/experiments.py#L417)

**[seo_engine/export_reports.py](seo_engine/export_reports.py)** · Write a private, bounded set of aggregate reports and evidence tables.

[`_cell`](seo_engine/export_reports.py#L76) · [`_csv`](seo_engine/export_reports.py#L88) · [`_clean`](seo_engine/export_reports.py#L100) · [`_project`](seo_engine/export_reports.py#L130) · [`_write`](seo_engine/export_reports.py#L159) · [`export`](seo_engine/export_reports.py#L188) · [`main`](seo_engine/export_reports.py#L209)

**[seo_engine/forecast.py](seo_engine/forecast.py)** · Model click changes from observed impression counts and comparable CTR samples.

[`_Observation`](seo_engine/forecast.py#L31) · [`_Observation.band`](seo_engine/forecast.py#L37) · [`_measure`](seo_engine/forecast.py#L46) · [`_adjacent`](seo_engine/forecast.py#L60) · [`_csv`](seo_engine/forecast.py#L80) · [`_google`](seo_engine/forecast.py#L107) · [`_segment`](seo_engine/forecast.py#L132) · [`_rate`](seo_engine/forecast.py#L138) · [`_decompose`](seo_engine/forecast.py#L142) · [`_model`](seo_engine/forecast.py#L153) · [`snapshot`](seo_engine/forecast.py#L208)

**[seo_engine/indexnow.py](seo_engine/indexnow.py)** · Prepare and validate IndexNow requests.

[`valid_host`](seo_engine/indexnow.py#L11) · [`verify_key`](seo_engine/indexnow.py#L26)

**[seo_engine/intel.py](seo_engine/intel.py)** · Search reports, ranking, caching and optimization.

[`init`](seo_engine/intel.py#L24) · [`credentials`](seo_engine/intel.py#L50) · [`Query`](seo_engine/intel.py#L61) · [`Query.validate_query`](seo_engine/intel.py#L77) · [`domain_name`](seo_engine/intel.py#L95) · [`call`](seo_engine/intel.py#L104) · [`client`](seo_engine/intel.py#L117) · [`organic`](seo_engine/intel.py#L126) · [`metrics`](seo_engine/intel.py#L144) · [`report`](seo_engine/intel.py#L156) · [`saved_report`](seo_engine/intel.py#L284) · [`search`](seo_engine/intel.py#L294) · [`tracking`](seo_engine/intel.py#L373) · [`pause`](seo_engine/intel.py#L386) · [`rank_tick`](seo_engine/intel.py#L392) · [`worker`](seo_engine/intel.py#L454) · [`OptimizerRequest`](seo_engine/intel.py#L469) · [`content_profile`](seo_engine/intel.py#L496) · [`optimizer_pages`](seo_engine/intel.py#L540) · [`optimizer_report`](seo_engine/intel.py#L586) · [`optimize`](seo_engine/intel.py#L647)

**[seo_engine/keyword_explorer.py](seo_engine/keyword_explorer.py)** · Filter local keyword samples, group terms and suggest page roles.

[`_clean`](seo_engine/keyword_explorer.py#L20) · [`_terms`](seo_engine/keyword_explorer.py#L27) · [`_words`](seo_engine/keyword_explorer.py#L36) · [`_stem`](seo_engine/keyword_explorer.py#L40) · [`_match`](seo_engine/keyword_explorer.py#L48) · [`_intent`](seo_engine/keyword_explorer.py#L62) · [`_collect`](seo_engine/keyword_explorer.py#L73) · [`_strategy`](seo_engine/keyword_explorer.py#L155) · [`explore`](seo_engine/keyword_explorer.py#L183) · [`snapshot`](seo_engine/keyword_explorer.py#L255)

**[seo_engine/keyword_research.py](seo_engine/keyword_research.py)** · Collect keyword and result data.

[`public_host`](seo_engine/keyword_research.py#L13) · [`fetch`](seo_engine/keyword_research.py#L23) · [`questions`](seo_engine/keyword_research.py#L37) · [`research`](seo_engine/keyword_research.py#L43)

**[seo_engine/link_audit.py](seo_engine/link_audit.py)** · Join imported URL pairs and local checks, then store separate publisher review labels.

[`_host`](seo_engine/link_audit.py#L34) · [`_owned`](seo_engine/link_audit.py#L40) · [`_read_only`](seo_engine/link_audit.py#L48) · [`_labels`](seo_engine/link_audit.py#L54) · [`_imports`](seo_engine/link_audit.py#L64) · [`_evidence`](seo_engine/link_audit.py#L94) · [`_patterns`](seo_engine/link_audit.py#L139) · [`_classify`](seo_engine/link_audit.py#L176) · [`_group_counts`](seo_engine/link_audit.py#L249) · [`_distributions`](seo_engine/link_audit.py#L262) · [`_detail`](seo_engine/link_audit.py#L306) · [`_report`](seo_engine/link_audit.py#L315) · [`snapshot`](seo_engine/link_audit.py#L393) · [`decide`](seo_engine/link_audit.py#L400) · [`browse`](seo_engine/link_audit.py#L431)

**[seo_engine/link_history.py](seo_engine/link_history.py)** · Persist exact pair observations, changes, restrictions, pending losses and recoveries.

[`safe`](seo_engine/link_history.py#L26) · [`_utc`](seo_engine/link_history.py#L34) · [`_proof`](seo_engine/link_history.py#L42) · [`_state`](seo_engine/link_history.py#L61) · [`_restricted`](seo_engine/link_history.py#L65) · [`_init`](seo_engine/link_history.py#L72) · [`_save`](seo_engine/link_history.py#L82) · [`_baseline`](seo_engine/link_history.py#L89) · [`record`](seo_engine/link_history.py#L98) · [`_observations`](seo_engine/link_history.py#L171) · [`read`](seo_engine/link_history.py#L218) · [`fields`](seo_engine/link_history.py#L243) · [`snapshot`](seo_engine/link_history.py#L252)

**[seo_engine/link_intersect.py](seo_engine/link_intersect.py)** · Normalize CSV exports, maintain pair history and compare referring publishers against verified evidence.

[`_url`](seo_engine/link_intersect.py#L51) · [`_columns`](seo_engine/link_intersect.py#L64) · [`_attributes`](seo_engine/link_intersect.py#L78) · [`_read`](seo_engine/link_intersect.py#L116) · [`import_csv`](seo_engine/link_intersect.py#L168) · [`_campaign`](seo_engine/link_intersect.py#L210) · [`snapshot`](seo_engine/link_intersect.py#L243)

**[seo_engine/log_analytics.py](seo_engine/log_analytics.py)** · Aggregate eligible combined log requests without retaining raw log lines.

[`_allowed`](seo_engine/log_analytics.py#L36) · [`_parse`](seo_engine/log_analytics.py#L64) · [`import_text`](seo_engine/log_analytics.py#L85) · [`_read`](seo_engine/log_analytics.py#L113) · [`_stats`](seo_engine/log_analytics.py#L127) · [`snapshot`](seo_engine/log_analytics.py#L134)

**[seo_engine/market_trends.py](seo_engine/market_trends.py)** · Validate monthly visits and compare complete markets across channels.

[`_host`](seo_engine/market_trends.py#L23) · [`_parse`](seo_engine/market_trends.py#L30) · [`import_csv`](seo_engine/market_trends.py#L69) · [`_pct`](seo_engine/market_trends.py#L100) · [`_prior`](seo_engine/market_trends.py#L104) · [`_panel`](seo_engine/market_trends.py#L108) · [`_totals`](seo_engine/market_trends.py#L115) · [`_movement`](seo_engine/market_trends.py#L123) · [`_analyze`](seo_engine/market_trends.py#L128) · [`snapshot`](seo_engine/market_trends.py#L199)

**[seo_engine/opportunity_engine.py](seo_engine/opportunity_engine.py)** · Combine educational URL signals and rank review actions with explicit reasons.

[`_dict`](seo_engine/opportunity_engine.py#L60) · [`_rows`](seo_engine/opportunity_engine.py#L64) · [`_url`](seo_engine/opportunity_engine.py#L70) · [`_count`](seo_engine/opportunity_engine.py#L76) · [`_sample`](seo_engine/opportunity_engine.py#L80) · [`_periods`](seo_engine/opportunity_engine.py#L89) · [`_previous`](seo_engine/opportunity_engine.py#L113) · [`_search`](seo_engine/opportunity_engine.py#L126) · [`_index`](seo_engine/opportunity_engine.py#L200) · [`_performance`](seo_engine/opportunity_engine.py#L239) · [`_review`](seo_engine/opportunity_engine.py#L277) · [`plan`](seo_engine/opportunity_engine.py#L350)

**[seo_engine/organic_intel.py](seo_engine/organic_intel.py)** · Validate CSV rank history and compare search markets, query groups and competing landing pages.

[`_resolve`](seo_engine/organic_intel.py#L36) · [`_public`](seo_engine/organic_intel.py#L47) · [`_integer`](seo_engine/organic_intel.py#L51) · [`_record`](seo_engine/organic_intel.py#L57) · [`_parse`](seo_engine/organic_intel.py#L90) · [`import_csv`](seo_engine/organic_intel.py#L122) · [`_imports`](seo_engine/organic_intel.py#L161) · [`_native`](seo_engine/organic_intel.py#L170) · [`_observations`](seo_engine/organic_intel.py#L190) · [`_compare`](seo_engine/organic_intel.py#L206) · [`_analyze`](seo_engine/organic_intel.py#L232) · [`_topic_terms`](seo_engine/organic_intel.py#L297) · [`_themes`](seo_engine/organic_intel.py#L303) · [`_format`](seo_engine/organic_intel.py#L321) · [`_topics`](seo_engine/organic_intel.py#L331) · [`snapshot`](seo_engine/organic_intel.py#L404)

**[seo_engine/perception.py](seo_engine/perception.py)** · Validate reviewed brand panels and compare mentions, sentiment, drivers and citation evidence.

[`_label`](seo_engine/perception.py#L29) · [`_domain`](seo_engine/perception.py#L37) · [`_answer`](seo_engine/perception.py#L45) · [`_row`](seo_engine/perception.py#L53) · [`_panel`](seo_engine/perception.py#L93) · [`import_csv`](seo_engine/perception.py#L104) · [`_read`](seo_engine/perception.py#L157) · [`_stats`](seo_engine/perception.py#L193) · [`_breakdown`](seo_engine/perception.py#L205) · [`_compare`](seo_engine/perception.py#L215) · [`_distribution`](seo_engine/perception.py#L236) · [`_drivers`](seo_engine/perception.py#L242) · [`_citations`](seo_engine/perception.py#L262) · [`snapshot`](seo_engine/perception.py#L278)

**[seo_engine/portfolio.py](seo_engine/portfolio.py)** · Summarize local properties, tracking coverage and common-page crawl changes.

[`_host`](seo_engine/portfolio.py#L17) · [`_when`](seo_engine/portfolio.py#L23) · [`_plan`](seo_engine/portfolio.py#L30) · [`_markets`](seo_engine/portfolio.py#L38) · [`_scope`](seo_engine/portfolio.py#L79) · [`_history`](seo_engine/portfolio.py#L91) · [`_triage`](seo_engine/portfolio.py#L106) · [`_analyze`](seo_engine/portfolio.py#L119) · [`_collect`](seo_engine/portfolio.py#L164) · [`snapshot`](seo_engine/portfolio.py#L190)

**[seo_engine/positions_adapter.py](seo_engine/positions_adapter.py)** · Preview one vendor position file and import confirmed organic observations.

[`_metadata`](seo_engine/positions_adapter.py#L28) · [`_reader`](seo_engine/positions_adapter.py#L48) · [`_metric_column`](seo_engine/positions_adapter.py#L66) · [`_metric`](seo_engine/positions_adapter.py#L73) · [`_check_extra`](seo_engine/positions_adapter.py#L85) · [`_select`](seo_engine/positions_adapter.py#L96) · [`_convert`](seo_engine/positions_adapter.py#L111) · [`ingest`](seo_engine/positions_adapter.py#L180)

**[seo_engine/prompt_tracking.py](seo_engine/prompt_tracking.py)** · Track review cadences and compare observed answer sources and rates.

[`_today`](seo_engine/prompt_tracking.py#L23) · [`_clean`](seo_engine/prompt_tracking.py#L27) · [`_db`](seo_engine/prompt_tracking.py#L54) · [`configure`](seo_engine/prompt_tracking.py#L85) · [`_read`](seo_engine/prompt_tracking.py#L114) · [`_key`](seo_engine/prompt_tracking.py#L129) · [`_history`](seo_engine/prompt_tracking.py#L133) · [`_read_latest`](seo_engine/prompt_tracking.py#L178) · [`_match`](seo_engine/prompt_tracking.py#L184) · [`_change`](seo_engine/prompt_tracking.py#L197) · [`_source`](seo_engine/prompt_tracking.py#L203) · [`_rates`](seo_engine/prompt_tracking.py#L209) · [`_stats`](seo_engine/prompt_tracking.py#L217) · [`_series`](seo_engine/prompt_tracking.py#L230) · [`snapshot`](seo_engine/prompt_tracking.py#L243)

**[seo_engine/pulse.py](seo_engine/pulse.py)** · Persist selected daily or manual measurements and compare eligible periods.

[`_now`](seo_engine/pulse.py#L61) · [`_validate`](seo_engine/pulse.py#L65) · [`_database`](seo_engine/pulse.py#L79) · [`_settings`](seo_engine/pulse.py#L109) · [`_due`](seo_engine/pulse.py#L114) · [`due`](seo_engine/pulse.py#L119) · [`configure`](seo_engine/pulse.py#L125) · [`_value`](seo_engine/pulse.py#L133) · [`_window`](seo_engine/pulse.py#L142) · [`_extract`](seo_engine/pulse.py#L156) · [`_scope`](seo_engine/pulse.py#L202) · [`_changes`](seo_engine/pulse.py#L219) · [`_read_values`](seo_engine/pulse.py#L252) · [`_periods`](seo_engine/pulse.py#L270) · [`snapshot`](seo_engine/pulse.py#L285) · [`capture`](seo_engine/pulse.py#L354)

**[seo_engine/report_schedule.py](seo_engine/report_schedule.py)** · Generate private branded HTML on demand or on a Toronto schedule.

[`_now`](seo_engine/report_schedule.py#L60) · [`_validate`](seo_engine/report_schedule.py#L64) · [`_database`](seo_engine/report_schedule.py#L92) · [`_settings`](seo_engine/report_schedule.py#L127) · [`_clock`](seo_engine/report_schedule.py#L132) · [`due`](seo_engine/report_schedule.py#L154) · [`configure`](seo_engine/report_schedule.py#L161) · [`snapshot`](seo_engine/report_schedule.py#L169) · [`_measure`](seo_engine/report_schedule.py#L211) · [`_render`](seo_engine/report_schedule.py#L224) · [`generate`](seo_engine/report_schedule.py#L259) · [`download`](seo_engine/report_schedule.py#L283)

**[seo_engine/search_console.py](seo_engine/search_console.py)** · Validate page or query exports, replace a dimension atomically and compare periods.

[`_headers`](seo_engine/search_console.py#L33) · [`_key`](seo_engine/search_console.py#L71) · [`_count`](seo_engine/search_console.py#L84) · [`_number`](seo_engine/search_console.py#L92) · [`_measures`](seo_engine/search_console.py#L98) · [`_parse`](seo_engine/search_console.py#L119) · [`import_csv`](seo_engine/search_console.py#L157) · [`_empty`](seo_engine/search_console.py#L187) · [`_difference`](seo_engine/search_console.py#L192) · [`_report`](seo_engine/search_console.py#L201) · [`snapshot`](seo_engine/search_console.py#L240)

**[seo_engine/search_gaps.py](seo_engine/search_gaps.py)** · Compare tracked queries, search reports and audited headings for gaps and URL changes.

[`_host`](seo_engine/search_gaps.py#L25) · [`_belongs`](seo_engine/search_gaps.py#L35) · [`_location`](seo_engine/search_gaps.py#L39) · [`_term`](seo_engine/search_gaps.py#L57) · [`_json`](seo_engine/search_gaps.py#L63) · [`_day`](seo_engine/search_gaps.py#L70) · [`_rows`](seo_engine/search_gaps.py#L77) · [`_read`](seo_engine/search_gaps.py#L87) · [`_rankings`](seo_engine/search_gaps.py#L106) · [`_distribution`](seo_engine/search_gaps.py#L159) · [`_organic`](seo_engine/search_gaps.py#L175) · [`_tokens`](seo_engine/search_gaps.py#L250) · [`_headings`](seo_engine/search_gaps.py#L254) · [`_gaps`](seo_engine/search_gaps.py#L280) · [`snapshot`](seo_engine/search_gaps.py#L307)

**[seo_engine/serp_share.py](seo_engine/serp_share.py)** · Measure observed organic positions by market, host and topic in saved searches.

[`_pct`](seo_engine/serp_share.py#L20) · [`_stamp`](seo_engine/serp_share.py#L24) · [`_market`](seo_engine/serp_share.py#L36) · [`_slots`](seo_engine/serp_share.py#L46) · [`_reports`](seo_engine/serp_share.py#L64) · [`_label`](seo_engine/serp_share.py#L87) · [`_prior`](seo_engine/serp_share.py#L91) · [`_comparison`](seo_engine/serp_share.py#L103) · [`_history`](seo_engine/serp_share.py#L120) · [`_measure`](seo_engine/serp_share.py#L162) · [`snapshot`](seo_engine/serp_share.py#L185)

**[seo_engine/site_graph.py](seo_engine/site_graph.py)** · Analyze the latest crawl for internal link problems, depth, weight and changes.

[`_safe`](seo_engine/site_graph.py#L31) · [`_scope`](seo_engine/site_graph.py#L38) · [`_read`](seo_engine/site_graph.py#L49) · [`_depths`](seo_engine/site_graph.py#L111) · [`_weights`](seo_engine/site_graph.py#L125) · [`_compare`](seo_engine/site_graph.py#L147) · [`_empty`](seo_engine/site_graph.py#L162) · [`snapshot`](seo_engine/site_graph.py#L167)

**[seo_engine/store.py](seo_engine/store.py)** · Read configuration and maintain SEO data and events.

[`settings`](seo_engine/store.py#L20) · [`setting`](seo_engine/store.py#L35) · [`query`](seo_engine/store.py#L39) · [`init`](seo_engine/store.py#L45) · [`log`](seo_engine/store.py#L56) · [`draft`](seo_engine/store.py#L60)

**[seo_engine/syndicator.py](seo_engine/syndicator.py)** · Serialize articles for destination services and process mail or discovery responses.

[`requirements`](seo_engine/syndicator.py#L42) · [`required`](seo_engine/syndicator.py#L48) · [`export`](seo_engine/syndicator.py#L59) · [`nodes`](seo_engine/syndicator.py#L76) · [`ghost_token`](seo_engine/syndicator.py#L96) · [`endpoint`](seo_engine/syndicator.py#L112) · [`inject_anchor`](seo_engine/syndicator.py#L125) · [`api_publish`](seo_engine/syndicator.py#L147) · [`medium`](seo_engine/syndicator.py#L251) · [`publish`](seo_engine/syndicator.py#L308) · [`notify`](seo_engine/syndicator.py#L334) · [`confirmation_links`](seo_engine/syndicator.py#L417) · [`poll_mail`](seo_engine/syndicator.py#L475) · [`poll_confirmation`](seo_engine/syndicator.py#L500) · [`verify_confirmation`](seo_engine/syndicator.py#L510)

**[seo_engine/technical_quality.py](seo_engine/technical_quality.py)** · Measure mobile markup, accessibility signals, JSON-LD, hreflang return links and content similarity.

[`_digest`](seo_engine/technical_quality.py#L53) · [`_sketch`](seo_engine/technical_quality.py#L57) · [`_markup`](seo_engine/technical_quality.py#L75) · [`_array`](seo_engine/technical_quality.py#L128) · [`_name`](seo_engine/technical_quality.py#L132) · [`_breadcrumbs`](seo_engine/technical_quality.py#L136) · [`_schema`](seo_engine/technical_quality.py#L150) · [`collect`](seo_engine/technical_quality.py#L190) · [`_decode`](seo_engine/technical_quality.py#L248) · [`_similarities`](seo_engine/technical_quality.py#L268) · [`_alternates`](seo_engine/technical_quality.py#L305) · [`_empty`](seo_engine/technical_quality.py#L334) · [`snapshot`](seo_engine/technical_quality.py#L339)

**[seo_engine/tiered_campaign.py](seo_engine/tiered_campaign.py)** · Plan dependencies and run publication and indexing queues.

[`Plan`](seo_engine/tiered_campaign.py#L32) · [`Confirm`](seo_engine/tiered_campaign.py#L39) · [`Drip`](seo_engine/tiered_campaign.py#L45) · [`init`](seo_engine/tiered_campaign.py#L55) · [`placements`](seo_engine/tiered_campaign.py#L65) · [`listing`](seo_engine/tiered_campaign.py#L78) · [`create`](seo_engine/tiered_campaign.py#L98) · [`schedule`](seo_engine/tiered_campaign.py#L126) · [`advance`](seo_engine/tiered_campaign.py#L159) · [`drip_tick`](seo_engine/tiered_campaign.py#L232) · [`drip_worker`](seo_engine/tiered_campaign.py#L309) · [`IndexBatch`](seo_engine/tiered_campaign.py#L330) · [`init_index`](seo_engine/tiered_campaign.py#L337) · [`indexing`](seo_engine/tiered_campaign.py#L345) · [`site_url`](seo_engine/tiered_campaign.py#L351) · [`enqueue_index`](seo_engine/tiered_campaign.py#L363) · [`manage_index`](seo_engine/tiered_campaign.py#L391) · [`google_token`](seo_engine/tiered_campaign.py#L414) · [`notify_batch`](seo_engine/tiered_campaign.py#L449) · [`index_tick`](seo_engine/tiered_campaign.py#L483) · [`index_worker`](seo_engine/tiered_campaign.py#L524)

**[seo_engine/web_index.py](seo_engine/web_index.py)** · Search saved audits for inbound references, changes and metadata mentions.

[`_host`](seo_engine/web_index.py#L38) · [`_url`](seo_engine/web_index.py#L46) · [`_filters`](seo_engine/web_index.py#L59) · [`_terms`](seo_engine/web_index.py#L100) · [`_matches`](seo_engine/web_index.py#L108) · [`_empty`](seo_engine/web_index.py#L117) · [`_choose`](seo_engine/web_index.py#L124) · [`_strings`](seo_engine/web_index.py#L165) · [`_mentions`](seo_engine/web_index.py#L175) · [`_read`](seo_engine/web_index.py#L184) · [`_observe`](seo_engine/web_index.py#L237) · [`_append`](seo_engine/web_index.py#L285) · [`_collect`](seo_engine/web_index.py#L290) · [`search`](seo_engine/web_index.py#L365) · [`_revision`](seo_engine/web_index.py#L398) · [`snapshot`](seo_engine/web_index.py#L418)

**[seo_engine/wordpress.py](seo_engine/wordpress.py)** · Handle site-specific WordPress connection details.

[`hosted`](seo_engine/wordpress.py#L11) · [`valid_base`](seo_engine/wordpress.py#L18) · [`connection`](seo_engine/wordpress.py#L41)

**[seo_engine/wp_oauth.py](seo_engine/wp_oauth.py)** · Validate local authorization and exchange the pending session for access.

[`Attempt`](seo_engine/wp_oauth.py#L25) · [`fingerprint`](seo_engine/wp_oauth.py#L37) · [`begin`](seo_engine/wp_oauth.py#L42) · [`consume`](seo_engine/wp_oauth.py#L69) · [`exchange`](seo_engine/wp_oauth.py#L79)

**[seo_engine/work_queue.py](seo_engine/work_queue.py)** · Maintain versioned task decisions and compare saved and current evidence.

[`_now`](seo_engine/work_queue.py#L47) · [`_hash`](seo_engine/work_queue.py#L51) · [`_body`](seo_engine/work_queue.py#L56) · [`_database`](seo_engine/work_queue.py#L85) · [`_rows`](seo_engine/work_queue.py#L124) · [`_local`](seo_engine/work_queue.py#L130) · [`_measure`](seo_engine/work_queue.py#L134) · [`_stamp`](seo_engine/work_queue.py#L139) · [`_reading`](seo_engine/work_queue.py#L148) · [`_inventory`](seo_engine/work_queue.py#L152) · [`_latest`](seo_engine/work_queue.py#L230) · [`_saved`](seo_engine/work_queue.py#L238) · [`_trail`](seo_engine/work_queue.py#L247) · [`history`](seo_engine/work_queue.py#L256) · [`_signal`](seo_engine/work_queue.py#L267) · [`_item`](seo_engine/work_queue.py#L275) · [`plan`](seo_engine/work_queue.py#L287) · [`update`](seo_engine/work_queue.py#L336)

**[seo_engine/writing.py](seo_engine/writing.py)** · Review a private Markdown draft and identify related teaching pages.

[`_words`](seo_engine/writing.py#L20) · [`_validate`](seo_engine/writing.py#L24) · [`_syllables`](seo_engine/writing.py#L55) · [`_related`](seo_engine/writing.py#L61) · [`_link`](seo_engine/writing.py#L80) · [`analyze`](seo_engine/writing.py#L100)

</details>

<details>
<summary>site_auditor · 97 definitions</summary>

**[site_auditor/api.py](site_auditor/api.py)** · Manage asynchronous crawls, report filters, exports and comparison requests.

[`lifespan`](site_auditor/api.py#L16) · [`Options`](site_auditor/api.py#L31) · [`Options.unique_names`](site_auditor/api.py#L43) · [`ResumeRequest`](site_auditor/api.py#L49) · [`validate_scope`](site_auditor/api.py#L54) · [`launch`](site_auditor/api.py#L71) · [`start`](site_auditor/api.py#L89) · [`history`](site_auditor/api.py#L96) · [`lookup`](site_auditor/api.py#L101) · [`stop`](site_auditor/api.py#L110) · [`resume_audit`](site_auditor/api.py#L119) · [`results`](site_auditor/api.py#L139) · [`detail`](site_auditor/api.py#L144) · [`export`](site_auditor/api.py#L153) · [`compare`](site_auditor/api.py#L163)

**[site_auditor/crawler.py](site_auditor/crawler.py)** · Discover pages, enforce crawl boundaries and record responses.

[`normalize`](site_auditor/crawler.py#L44) · [`validate`](site_auditor/crawler.py#L57) · [`same_site`](site_auditor/crawler.py#L70) · [`_check_html_privacy`](site_auditor/crawler.py#L74) · [`_before_render`](site_auditor/crawler.py#L93) · [`extract`](site_auditor/crawler.py#L100) · [`Blocked`](site_auditor/crawler.py#L166) · [`Crawler`](site_auditor/crawler.py#L170)

**[site_auditor/extraction.py](site_auditor/extraction.py)** · Version persistent checks and compare page text and CSS samples across matched audits.

[`_validate`](site_auditor/extraction.py#L32) · [`_rules`](site_auditor/extraction.py#L74) · [`save_rules`](site_auditor/extraction.py#L83) · [`_reader`](site_auditor/extraction.py#L100) · [`for_audit`](site_auditor/extraction.py#L104) · [`_prepare`](site_auditor/extraction.py#L115) · [`_sample`](site_auditor/extraction.py#L139) · [`_capture`](site_auditor/extraction.py#L146) · [`collect`](site_auditor/extraction.py#L164) · [`_read`](site_auditor/extraction.py#L183) · [`_describe`](site_auditor/extraction.py#L221) · [`snapshot`](site_auditor/extraction.py#L228)

**[site_auditor/extractors.py](site_auditor/extractors.py)** · Extract requested structured fields from pages.

[`Extractor`](site_auditor/extractors.py#L12) · [`Extractor.validate_rule`](site_auditor/extractors.py#L20) · [`value`](site_auditor/extractors.py#L43) · [`extract`](site_auditor/extractors.py#L51)

**[site_auditor/release_check.py](site_auditor/release_check.py)** · Evaluate completed release crawls against change and coverage budgets.

[`_Parser`](site_auditor/release_check.py#L10) · [`_Parser.error`](site_auditor/release_check.py#L11) · [`_number`](site_auditor/release_check.py#L16) · [`_arguments`](site_auditor/release_check.py#L22) · [`_evaluate`](site_auditor/release_check.py#L44) · [`main`](site_auditor/release_check.py#L84)

**[site_auditor/release_review.py](site_auditor/release_review.py)** · Compare saved release crawls by public path and detect changed issues.

[`_empty`](site_auditor/release_review.py#L53) · [`_prefix`](site_auditor/release_review.py#L59) · [`_runs`](site_auditor/release_review.py#L66) · [`_route`](site_auditor/release_review.py#L91) · [`_Page`](site_auditor/release_review.py#L100) · [`_Page.status`](site_auditor/release_review.py#L117) · [`_Page.html`](site_auditor/release_review.py#L121) · [`_chain`](site_auditor/release_review.py#L125) · [`_canonical`](site_auditor/release_review.py#L161) · [`_html`](site_auditor/release_review.py#L181) · [`_read`](site_auditor/release_review.py#L204) · [`_check_targets`](site_auditor/release_review.py#L272) · [`_duplicates`](site_auditor/release_review.py#L296) · [`_changes`](site_auditor/release_review.py#L318) · [`_review`](site_auditor/release_review.py#L373) · [`_load`](site_auditor/release_review.py#L471) · [`_SelectionError`](site_auditor/release_review.py#L524) · [`snapshot`](site_auditor/release_review.py#L528) · [`compare`](site_auditor/release_review.py#L538)

**[site_auditor/report.py](site_auditor/report.py)** · Store crawl evidence, classify issues and assemble reports.

[`Page`](site_auditor/report.py#L14) · [`database`](site_auditor/report.py#L48) · [`init`](site_auditor/report.py#L54) · [`query`](site_auditor/report.py#L83) · [`start`](site_auditor/report.py#L88) · [`save`](site_auditor/report.py#L96) · [`finish`](site_auditor/report.py#L122) · [`filters`](site_auditor/report.py#L165) · [`results`](site_auditor/report.py#L176) · [`detail`](site_auditor/report.py#L195) · [`csv_rows`](site_auditor/report.py#L223) · [`diff`](site_auditor/report.py#L260)

**[site_auditor/resume.py](site_auditor/resume.py)** · Restore an audited page queue from its checkpoint, preserving committed visits and limits.

[`ensure_table`](site_auditor/resume.py#L15) · [`CheckpointCrawler`](site_auditor/resume.py#L21) · [`CheckpointCrawler.__init__`](site_auditor/resume.py#L22) · [`CheckpointCrawler._check_url`](site_auditor/resume.py#L28) · [`CheckpointCrawler._snapshot`](site_auditor/resume.py#L42) · [`CheckpointCrawler._prefix`](site_auditor/resume.py#L49) · [`CheckpointCrawler.claim`](site_auditor/resume.py#L80) · [`CheckpointCrawler.compare`](site_auditor/resume.py#L148) · [`CheckpointCrawler.visit`](site_auditor/resume.py#L180) · [`CheckpointCrawler.run`](site_auditor/resume.py#L193)

**[site_auditor/robots.py](site_auditor/robots.py)** · Interpret crawler rules and sitemap hints.

[`Robots`](site_auditor/robots.py#L9) · [`Robots.__init__`](site_auditor/robots.py#L10) · [`Robots.allows`](site_auditor/robots.py#L42)

</details>

<details>
<summary>outreach_crm · 43 definitions</summary>

**[outreach_crm/api.py](outreach_crm/api.py)** · Validate prospect edits, drafts, sequences and verification requests.

[`Form`](outreach_crm/api.py#L27) · [`Harvest`](outreach_crm/api.py#L31) · [`Edit`](outreach_crm/api.py#L38) · [`Edit.validate_email`](outreach_crm/api.py#L49) · [`Draft`](outreach_crm/api.py#L55) · [`Sequence`](outreach_crm/api.py#L60) · [`Stop`](outreach_crm/api.py#L69) · [`Check`](outreach_crm/api.py#L73) · [`Citation`](outreach_crm/api.py#L77) · [`Citation.digits`](outreach_crm/api.py#L85) · [`prospect`](outreach_crm/api.py#L91) · [`check_vpn`](outreach_crm/api.py#L98) · [`state`](outreach_crm/api.py#L104) · [`harvest`](outreach_crm/api.py#L115) · [`save`](outreach_crm/api.py#L148) · [`draft`](outreach_crm/api.py#L180) · [`schedule`](outreach_crm/api.py#L226) · [`stop_sequence`](outreach_crm/api.py#L256) · [`require_ok`](outreach_crm/api.py#L272) · [`report`](outreach_crm/api.py#L279) · [`check_link`](outreach_crm/api.py#L297) · [`citation`](outreach_crm/api.py#L314) · [`Diversity`](outreach_crm/api.py#L328) · [`save_threshold`](outreach_crm/api.py#L334) · [`anchor_shares`](outreach_crm/api.py#L344) · [`export_placements`](outreach_crm/api.py#L349)

**[outreach_crm/db.py](outreach_crm/db.py)** · Create the CRM database and supply transaction helpers.

[`connection`](outreach_crm/db.py#L10) · [`query`](outreach_crm/db.py#L35)

**[outreach_crm/mailer.py](outreach_crm/mailer.py)** · Claim eligible messages, check suppression and record SMTP outcomes.

[`config`](outreach_crm/mailer.py#L22) · [`deliver`](outreach_crm/mailer.py#L33) · [`tick`](outreach_crm/mailer.py#L53) · [`worker`](outreach_crm/mailer.py#L90)

**[outreach_crm/placements.py](outreach_crm/placements.py)** · Report confirmed placements and anchor diversity.

[`normalized`](outreach_crm/placements.py#L14) · [`live`](outreach_crm/placements.py#L18) · [`settings`](outreach_crm/placements.py#L28) · [`summary`](outreach_crm/placements.py#L33) · [`export`](outreach_crm/placements.py#L60)

**[outreach_crm/research.py](outreach_crm/research.py)** · Analyze publisher pages, placement evidence and citation details.

[`discover`](outreach_crm/research.py#L18) · [`page`](outreach_crm/research.py#L25) · [`emails`](outreach_crm/research.py#L34) · [`contacts`](outreach_crm/research.py#L45) · [`placement`](outreach_crm/research.py#L65) · [`citation`](outreach_crm/research.py#L90)

</details>

<details>
<summary>ad_swipe · 26 definitions</summary>

**[ad_swipe/api.py](ad_swipe/api.py)** · Manage watches, saved references, assets, briefs and remix preparation.

[`query`](ad_swipe/api.py#L27) · [`Organize`](ad_swipe/api.py#L44) · [`CreativeEdit`](ad_swipe/api.py#L50) · [`Watch`](ad_swipe/api.py#L54) · [`Capture`](ad_swipe/api.py#L60) · [`labels`](ad_swipe/api.py#L68) · [`save`](ad_swipe/api.py#L73) · [`state`](ad_swipe/api.py#L115) · [`watch`](ad_swipe/api.py#L123) · [`forget`](ad_swipe/api.py#L133) · [`collect`](ad_swipe/api.py#L139) · [`find`](ad_swipe/api.py#L182) · [`asset`](ad_swipe/api.py#L190) · [`organize`](ad_swipe/api.py#L199) · [`brief`](ad_swipe/api.py#L210) · [`remix`](ad_swipe/api.py#L242)

**[ad_swipe/capture.py](ad_swipe/capture.py)** · Capture reference metadata and local media.

[`source_url`](ad_swipe/capture.py#L19) · [`public_url`](ad_swipe/capture.py#L52) · [`pause`](ad_swipe/capture.py#L82) · [`phone`](ad_swipe/capture.py#L86) · [`session`](ad_swipe/capture.py#L98) · [`visit`](ad_swipe/capture.py#L143) · [`meta_media`](ad_swipe/capture.py#L177) · [`android_media`](ad_swipe/capture.py#L197) · [`extension`](ad_swipe/capture.py#L232) · [`collect`](ad_swipe/capture.py#L248)

</details>

<details>
<summary>video_factory · 37 definitions</summary>

**[video_factory/api.py](video_factory/api.py)** · Prepare media ingest and matrix jobs, previews and subtitle downloads.

[`Clip`](video_factory/api.py#L27) · [`Clip.from_name`](video_factory/api.py#L35) · [`Clip.trim`](video_factory/api.py#L39) · [`Matrix`](video_factory/api.py#L45) · [`Matrix.single_clips`](video_factory/api.py#L75) · [`plan`](video_factory/api.py#L83) · [`process`](video_factory/api.py#L120) · [`matrix`](video_factory/api.py#L152) · [`preview`](video_factory/api.py#L170) · [`captions`](video_factory/api.py#L177) · [`Ingest`](video_factory/api.py#L193) · [`Ingest.single_source`](video_factory/api.py#L201) · [`validate_source_url`](video_factory/api.py#L207) · [`imported_video`](video_factory/api.py#L229) · [`ingest`](video_factory/api.py#L253)

**[video_factory/caption_and_compose.py](video_factory/caption_and_compose.py)** · Select media, produce audio and captions, and run the render pipeline.

[`files`](video_factory/caption_and_compose.py#L23) · [`ffmpeg`](video_factory/caption_and_compose.py#L36) · [`recognize`](video_factory/caption_and_compose.py#L49) · [`stamp`](video_factory/caption_and_compose.py#L67) · [`word_timings`](video_factory/caption_and_compose.py#L74) · [`groups`](video_factory/caption_and_compose.py#L98) · [`subtitles`](video_factory/caption_and_compose.py#L107) · [`transcribe`](video_factory/caption_and_compose.py#L119) · [`duck_music`](video_factory/caption_and_compose.py#L124) · [`lipsync_avatar`](video_factory/caption_and_compose.py#L133) · [`compose`](video_factory/caption_and_compose.py#L183)

**[video_factory/scraper.py](video_factory/scraper.py)** · Handle supported source downloads and file selection.

[`download`](video_factory/scraper.py#L11)

**[video_factory/timeline.py](video_factory/timeline.py)** · Validate the edit specification and construct timeline operations.

[`ass_time`](video_factory/timeline.py#L26) · [`karaoke`](video_factory/timeline.py#L33) · [`join`](video_factory/timeline.py#L61) · [`grade`](video_factory/timeline.py#L115) · [`render`](video_factory/timeline.py#L127)

**[video_factory/tts_captions.py](video_factory/tts_captions.py)** · Coordinate speech providers, timing and subtitle generation.

[`local_voice`](video_factory/tts_captions.py#L12) · [`voiceover`](video_factory/tts_captions.py#L53)

**[video_factory/uniqueizer.py](video_factory/uniqueizer.py)** · Apply optional video, color and audio transformations.

[`process`](video_factory/uniqueizer.py#L12)

**[video_factory/whisper_worker.py](video_factory/whisper_worker.py)** · Perform isolated speech recognition.

[`transcribe`](video_factory/whisper_worker.py#L8) · [`main`](video_factory/whisper_worker.py#L45)

</details>

<details>
<summary>antidetect · 58 definitions</summary>

**[antidetect/captcha_adapter.py](antidetect/captcha_adapter.py)** · Optional external image service integration.

[`_decode_image`](antidetect/captcha_adapter.py#L13) · [`resolve_captcha`](antidetect/captcha_adapter.py#L21)

**[antidetect/profile_manager.py](antidetect/profile_manager.py)** · Store browser profiles and control their lifecycle.

[`Profile`](antidetect/profile_manager.py#L35) · [`Profile.check_zone`](antidetect/profile_manager.py#L51) · [`Launch`](antidetect/profile_manager.py#L59) · [`Profiles`](antidetect/profile_manager.py#L65) · [`Profiles.__init__`](antidetect/profile_manager.py#L66) · [`Profiles.sql`](antidetect/profile_manager.py#L93) · [`Profiles.log`](antidetect/profile_manager.py#L98) · [`Profiles.get`](antidetect/profile_manager.py#L105) · [`Profiles.create`](antidetect/profile_manager.py#L121) · [`Profiles.listing`](antidetect/profile_manager.py#L149) · [`Profiles.delete`](antidetect/profile_manager.py#L155) · [`Profiles.stop_unused_bridge`](antidetect/profile_manager.py#L167) · [`Profiles.network_config`](antidetect/profile_manager.py#L171) · [`Profiles.launch`](antidetect/profile_manager.py#L200) · [`Profiles.close`](antidetect/profile_manager.py#L288) · [`Profiles.shutdown`](antidetect/profile_manager.py#L298) · [`public_profile`](antidetect/profile_manager.py#L311) · [`profiles`](antidetect/profile_manager.py#L322) · [`logs`](antidetect/profile_manager.py#L327) · [`create`](antidetect/profile_manager.py#L332) · [`launch`](antidetect/profile_manager.py#L337) · [`close`](antidetect/profile_manager.py#L343) · [`check_ip`](antidetect/profile_manager.py#L349) · [`delete`](antidetect/profile_manager.py#L385) · [`solve_captcha`](antidetect/profile_manager.py#L391) · [`Preferences`](antidetect/profile_manager.py#L402) · [`Preferences.validate_values`](antidetect/profile_manager.py#L408) · [`preferences`](antidetect/profile_manager.py#L422) · [`Snapshot`](antidetect/profile_manager.py#L458) · [`storefront`](antidetect/profile_manager.py#L465) · [`portable`](antidetect/profile_manager.py#L476) · [`export_snapshot`](antidetect/profile_manager.py#L488) · [`import_snapshot`](antidetect/profile_manager.py#L519) · [`Network`](antidetect/profile_manager.py#L556) · [`bind_network`](antidetect/profile_manager.py#L562)

**[antidetect/session_helpers.py](antidetect/session_helpers.py)** · Provide navigation, manual review and image recognition helpers.

[`_get_ocr`](antidetect/session_helpers.py#L14) · [`solve_image_captcha`](antidetect/session_helpers.py#L20) · [`step_delay`](antidetect/session_helpers.py#L33) · [`smooth_scroll`](antidetect/session_helpers.py#L39) · [`destination`](antidetect/session_helpers.py#L43) · [`navigate`](antidetect/session_helpers.py#L50) · [`manual_check`](antidetect/session_helpers.py#L65)

**[antidetect/workflow_builder.py](antidetect/workflow_builder.py)** · Represent and execute browser tasks with logs and screenshots.

[`Step`](antidetect/workflow_builder.py#L21) · [`Step.aliases`](antidetect/workflow_builder.py#L43) · [`Step.valid`](antidetect/workflow_builder.py#L56) · [`Flow`](antidetect/workflow_builder.py#L85) · [`Flow.check_targets`](antidetect/workflow_builder.py#L90) · [`datasets`](antidetect/workflow_builder.py#L111) · [`Run`](antidetect/workflow_builder.py#L152) · [`sql`](antidetect/workflow_builder.py#L159) · [`listing`](antidetect/workflow_builder.py#L166) · [`save`](antidetect/workflow_builder.py#L174) · [`run`](antidetect/workflow_builder.py#L184) · [`screenshot`](antidetect/workflow_builder.py#L314) · [`Batch`](antidetect/workflow_builder.py#L328) · [`run_batch`](antidetect/workflow_builder.py#L337)

</details>

<details>
<summary>mobile_bot · 105 definitions</summary>

**[mobile_bot/api.py](mobile_bot/api.py)** · Expose device controls, checks and the dedicated Main action.

[`Task`](mobile_bot/api.py#L13) · [`MainVideo`](mobile_bot/api.py#L30) · [`main_clips`](mobile_bot/api.py#L40) · [`share_main_clip`](mobile_bot/api.py#L66) · [`devices`](mobile_bot/api.py#L97) · [`device_network`](mobile_bot/api.py#L105) · [`Clone`](mobile_bot/api.py#L112) · [`clone`](mobile_bot/api.py#L119) · [`logs`](mobile_bot/api.py#L136) · [`execute`](mobile_bot/api.py#L141) · [`start`](mobile_bot/api.py#L177)

**[mobile_bot/brand_share.py](mobile_bot/brand_share.py)** · Stage approved assets and verify the selected Android destination.

[`BrandShareError`](mobile_bot/brand_share.py#L24) · [`_clip`](mobile_bot/brand_share.py#L28) · [`_require_main`](mobile_bot/brand_share.py#L46) · [`_main`](mobile_bot/brand_share.py#L52) · [`_stage`](mobile_bot/brand_share.py#L79) · [`_media_uri`](mobile_bot/brand_share.py#L101) · [`stage_main`](mobile_bot/brand_share.py#L117) · [`_claim`](mobile_bot/brand_share.py#L128) · [`share_main`](mobile_bot/brand_share.py#L138) · [`_dispatch`](mobile_bot/brand_share.py#L149)

**[mobile_bot/device_manager.py](mobile_bot/device_manager.py)** · Enumerate and select devices and users and check connectivity.

[`events`](mobile_bot/device_manager.py#L17) · [`profiles`](mobile_bot/device_manager.py#L36) · [`shell`](mobile_bot/device_manager.py#L46) · [`usb_devices`](mobile_bot/device_manager.py#L55) · [`devices`](mobile_bot/device_manager.py#L63) · [`connect`](mobile_bot/device_manager.py#L104) · [`cellular`](mobile_bot/device_manager.py#L115) · [`network_info`](mobile_bot/device_manager.py#L130) · [`rotate`](mobile_bot/device_manager.py#L187) · [`device_lock`](mobile_bot/device_manager.py#L218) · [`active_devices`](mobile_bot/device_manager.py#L223) · [`clone_app`](mobile_bot/device_manager.py#L228) · [`tether_interface`](mobile_bot/device_manager.py#L250)

**[mobile_bot/main_controls.py](mobile_bot/main_controls.py)** · Inspect Android UI state and enforce account and action requirements.

[`ControlError`](mobile_bot/main_controls.py#L25) · [`_labels`](mobile_bot/main_controls.py#L29) · [`_point`](mobile_bot/main_controls.py#L33) · [`_one`](mobile_bot/main_controls.py#L41) · [`_button`](mobile_bot/main_controls.py#L47) · [`Controls`](mobile_bot/main_controls.py#L55) · [`Controls.__init__`](mobile_bot/main_controls.py#L56) · [`Controls._run`](mobile_bot/main_controls.py#L63) · [`Controls._focus`](mobile_bot/main_controls.py#L69) · [`Controls.check_session`](mobile_bot/main_controls.py#L88) · [`Controls._pid`](mobile_bot/main_controls.py#L93) · [`Controls._screen`](mobile_bot/main_controls.py#L99) · [`Controls._tap`](mobile_bot/main_controls.py#L124) · [`Controls.verify_profile`](mobile_bot/main_controls.py#L128) · [`Controls._editor`](mobile_bot/main_controls.py#L146) · [`Controls._ready`](mobile_bot/main_controls.py#L153) · [`Controls.prepare`](mobile_bot/main_controls.py#L165) · [`Controls.post`](mobile_bot/main_controls.py#L200)

**[mobile_bot/scheduler.py](mobile_bot/scheduler.py)** · Persist, claim, cancel and recover device work.

[`Sequence`](mobile_bot/scheduler.py#L19) · [`query`](mobile_bot/scheduler.py#L34) · [`enqueue`](mobile_bot/scheduler.py#L43) · [`listing`](mobile_bot/scheduler.py#L95) · [`cancel`](mobile_bot/scheduler.py#L112) · [`resume`](mobile_bot/scheduler.py#L121) · [`due_devices`](mobile_bot/scheduler.py#L130) · [`tick`](mobile_bot/scheduler.py#L141) · [`worker`](mobile_bot/scheduler.py#L221)

**[mobile_bot/setup_adb.py](mobile_bot/setup_adb.py)** · Install and check the macOS Android debugging client.

[`install`](mobile_bot/setup_adb.py#L15)

**[mobile_bot/sms_otp_adapter.py](mobile_bot/sms_otp_adapter.py)** · Optional third-party telephone verification integration.

[`_resolve_creds`](mobile_bot/sms_otp_adapter.py#L12) · [`_extract_code`](mobile_bot/sms_otp_adapter.py#L16) · [`request_number`](mobile_bot/sms_otp_adapter.py#L21) · [`poll_otp`](mobile_bot/sms_otp_adapter.py#L40)

**[mobile_bot/social_actions.py](mobile_bot/social_actions.py)** · Represent supported app tasks and their simulation boundaries.

[`expand`](mobile_bot/social_actions.py#L20) · [`spin`](mobile_bot/social_actions.py#L30) · [`curve`](mobile_bot/social_actions.py#L39) · [`AdbUI`](mobile_bot/social_actions.py#L47) · [`AdbUI.__init__`](mobile_bot/social_actions.py#L48) · [`AdbUI.driver_or_none`](mobile_bot/social_actions.py#L53) · [`AdbUI.window_size`](mobile_bot/social_actions.py#L61) · [`AdbUI.dump_hierarchy`](mobile_bot/social_actions.py#L67) · [`AdbUI.double_tap`](mobile_bot/social_actions.py#L87) · [`AdbUI.find_node`](mobile_bot/social_actions.py#L92) · [`AdbUI.center`](mobile_bot/social_actions.py#L114) · [`AdbUI.click_node`](mobile_bot/social_actions.py#L120) · [`AdbUI.swipe_points`](mobile_bot/social_actions.py#L127) · [`AdbUI.type_text`](mobile_bot/social_actions.py#L147) · [`Session`](mobile_bot/social_actions.py#L155) · [`Session.__init__`](mobile_bot/social_actions.py#L156) · [`Session.pause`](mobile_bot/social_actions.py#L170) · [`Session.check`](mobile_bot/social_actions.py#L176) · [`Session.launch`](mobile_bot/social_actions.py#L184) · [`Session.has_handle`](mobile_bot/social_actions.py#L242) · [`Session.tap`](mobile_bot/social_actions.py#L248) · [`Session.like`](mobile_bot/social_actions.py#L262) · [`Session.swipe`](mobile_bot/social_actions.py#L283) · [`Session.candidates`](mobile_bot/social_actions.py#L293) · [`Session.message`](mobile_bot/social_actions.py#L333) · [`warmup_feed`](mobile_bot/social_actions.py#L360) · [`competitor_outreach`](mobile_bot/social_actions.py#L416) · [`latest_post`](mobile_bot/social_actions.py#L439) · [`video_path`](mobile_bot/social_actions.py#L473) · [`publish_video`](mobile_bot/social_actions.py#L486) · [`sequence`](mobile_bot/social_actions.py#L594)

**[mobile_bot/tether.py](mobile_bot/tether.py)** · Manage the loopback bridge for authorized web checks over a USB tether.

[`pipe`](mobile_bot/tether.py#L13) · [`dial`](mobile_bot/tether.py#L19) · [`Bridge`](mobile_bot/tether.py#L45) · [`Bridge.__init__`](mobile_bot/tether.py#L46) · [`Bridge.start`](mobile_bot/tether.py#L53) · [`Bridge.monitor`](mobile_bot/tether.py#L64) · [`Bridge.stop`](mobile_bot/tether.py#L78) · [`Bridge.handle`](mobile_bot/tether.py#L87)

</details>

### Browser-side code

HTML files contain much of the UI logic. Start at the field or button, trace its handler to the request wrapper and match its URL to the HTTP reference. Check [shared styles](dashboard/style.css) before adding view-specific CSS. The map lists named JavaScript function declarations and the research editor entry points. Arrow functions, event callbacks, variables and anonymous wrappers are easiest to find by searching the file for the element ID or endpoint.

<details>
<summary>Dashboard scripts, inline functions and creative extraction</summary>

| Source | Named functions |
| --- | --- |
| [ad_swipe/extract.js](ad_swipe/extract.js) | Inline or anonymous script |
| [dashboard/ads.html](dashboard/ads.html) | `api` · `run` · `options` · `card` · `render` · `refresh` · `capture` · `library` |
| [dashboard/antidetect.html](dashboard/antidetect.html) | `api` · `show` · `refresh` · `error` · `action` · `phones` |
| [dashboard/audit.html](dashboard/audit.html) | `addRule` · `rules` · `showDiff` · `loadDiff` · `switchTab` · `showError` · `request` · `inspect` · `pageRow` · `refresh` · `historyList` |
| [dashboard/autopilot.html](dashboard/autopilot.html) | `api` · `showActivity` · `logLines` · `stage` · `runTable` · `renderCheckClock` · `renderCampaign` · `anchor` · `metrics` · `display` · `controls` · `refresh` · `error` · `schedule` · `poll` |
| [dashboard/fleet.html](dashboard/fleet.html) | `tell` · `request` · `run` · `node` · `profileBadges` · `connectionDetails` · `rosterRow` · `roster` · `historyRow` · `warmProgress` · `renderWarmups` · `renderHistory` · `activity` · `showBrowser` · `routeOptions` · `createProfile` · `mainReady` · `selectedMain` · `mainPreview` · `mainPanel` · `sendMain` · `deviceControls` · `showDevice` · `taskView` · `preview` · `refresh` · `reload` · `navigate` |
| [dashboard/growth.html](dashboard/growth.html) | `showPinned` · `unpin` · `status` · `api` · `vpn` · `node` · `action` · `cell` · `link` · `rows` · `counts` · `progressBars` · `date` · `workspace` · `perform` · `submit` · `searchParams` · `searchMode` · `find` · `domainOverview` · `linkTable` · `resetDomainReport` · `plotRank` · `ranks` · `classifyIssue` · `crawl` · `outreach` · `funnel` · `showPipeline` · `indexing` · `manage` · `defaults` · `latestPublication` · `refresh` |
| [dashboard/intelligence.html](dashboard/intelligence.html) | `link` · `cell` · `request` · `campaign` · `cards` · `displayModule` · `reports` · `add` · `keysOf` · `drawTable` · `showEvidence` · `csvCell` · `download` · `paint` · `activate` · `refresh` · `run` · `submit` |
| [dashboard/research.js](dashboard/research.js) | `researchWorkbench` · `menu` · `search` · `suggestions` · `overview` · `bars` · `domains` · `draw` · `network` · `focusRow` · `filterRows` · `addRule` |
| [dashboard/writing.js](dashboard/writing.js) | `PureWriting` · `sync` · `changed` |
| [dashboard/perception.js](dashboard/perception.js) | `PurePerception` · `count` · `dirty` · `options` · `detail` · `draw` · `selectBrand` · `busy` · `load` |
| [dashboard/keywords.js](dashboard/keywords.js) | `PureKeywords` · `states` · `choose` · `showLists` · `read` · `change` · `fill` · `render` |
| [dashboard/enterprise.js](dashboard/enterprise.js) | `PureEnterprise` · `header` · `priorities` · `maps` · `social` · `release` · `audit` · `history` · `plot` · `render` |
| [dashboard/operations.js](dashboard/operations.js) | `PureOperations` · `editor` · `run` · `submit` · `index` · `prompts` · `tasks` · `experiments` · `delivery` · `paint` · `render` |
| [dashboard/positions.js](dashboard/positions.js) | `PurePositions` · `create` · `fill` · `reset` · `resetMappings` · `receipt` · `show` |
| [dashboard/portable.html](dashboard/portable.html) | `node` · `button` · `check` · `parseLine` · `add` · `loadData` · `delta` · `track` · `inspect` · `metric` · `bars` · `note` · `makeCard` · `reset` · `change` · `filterList` · `drawList` · `render` |
| [dashboard/trial.js](dashboard/trial.js) | `PureSnapshots` |
| [dashboard/reports.js](dashboard/reports.js) | `PureReports` · `sample` · `preview` · `exportHTML` · `apply` · `layout` |
| [dashboard/mobile.html](dashboard/mobile.html) | `api` · `updateNetwork` · `clones` · `selectDevice` · `refresh` · `logs` · `run` · `show` · `preview` · `clips` |
| [dashboard/outreach.html](dashboard/outreach.html) | `api` · `button` · `pipeline` · `select` · `historyForActive` · `diversity` · `refresh` · `bind` · `record` · `save` |
| [dashboard/seo.html](dashboard/seo.html) | `request` · `row` · `action` · `run` · `api` · `logs` · `configure` · `refresh` · `displayDraft` · `load` · `save` · `show` · `vpn` · `table` · `ranks` · `selectTool` · `analyzeDraft` · `lookup` · `harvest` · `seoRequest` · `showDrip` · `loadDrip` |
| [dashboard/settings.html](dashboard/settings.html) | `request` · `usingWordPressCom` · `needs` · `setup` · `connectionRows` · `probe` · `next` · `update` · `save` · `check` · `show` · `focus` · `getWP` · `mode` |
| [dashboard/shell.js](dashboard/shell.js) | `storageWarning` · `restore` · `read` · `status` · `focusTool` · `reveal` · `monitor` · `activity` · `renderFeed` · `pill` · `delta` · `drawer` · `chart` · `svg` · `highlight` · `table` · `draw` · `toggle` |
| [dashboard/studio.html](dashboard/studio.html) | `message` · `api` · `action` · `tool` · `link` · `perform` · `options` · `show` · `showAd` · `node` · `group` · `labels` · `adMedia` · `savedCard` · `useVideo` · `renderSaved` · `filters` · `clearSaved` · `library` · `saveCreative` · `dialogField` · `drawerFor` · `organize` · `creativeBrief` · `generate` · `jobLinks` · `inspectJob` · `historyRows` · `track` · `spyder` · `list` · `checkBrand` · `files` · `phones` · `infer` · `sourceChanged` · `buttonText` · `clip` · `selection` · `editor` · `previewSource` · `view` · `switchTo` · `transcribe` · `capture` · `showJob` · `render` |
| [dashboard/studio.js](dashboard/studio.js) | `api` · `bind` · `tick` · `video` · `files` · `workflows` · `graph` · `focus` · `batchProfiles` · `add` · `change` · `reload` · `mobile` · `options` · `load` · `seo` · `domains` · `render` · `guide` · `updateHint` |
| [dashboard/suite-bridge.js](dashboard/suite-bridge.js) | `disconnect` · `command` · `pair` |
| [dashboard/video.html](dashboard/video.html) | `refresh` · `update` · `add` · `load` |

</details>

## Backup and restore

A usable recovery point contains the code revision, the databases **and** their dependent files. Treat an archive as access to the accounts. Keep it on encrypted storage outside the checkout and out of general file sharing. Do not send it to support or attach it to an issue.

### Before a release or a move

1. Record the current commit, interpreter version, launch mode, site host and required network. Record any uncommitted changes privately and resolve them before changing branches. Check for external files referenced by Settings and confirm the intended backup location has enough free space.
2. Inspect [all eight workers](#what-runs-in-the-background), current browser sessions, manual tasks, crawls and renders. Pause only the work you intend to pause, record the prior configuration and wait for in-flight operations to finish. Confirm any remote schedules separately. Closing a page leaves the server running.
3. Quit the menu app and stop the engine with `/bin/bash ./restart_dashboard.command --stop`. Confirm the listener is gone and no independent CLI job still uses this checkout. A login can restart a configured agent. Use the disable option before moving the installation. Avoid copying an active SQLite database as a single file.
4. From the stopped checkout the following example creates a private snapshot. It includes all existing SQLite companion files by copying `data/` together. It does not include external Google credential files, referenced files in Downloads, device storage, the macOS service or locally installed models. Back up those dependencies separately where appropriate. The example protects permissions but does not encrypt files.

```bash
(
  set -eu
  umask 077
  test -d data
  if /usr/sbin/lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null; then
    echo "A listener is still active. Verify shutdown before copying." >&2
    exit 1
  fi
  base="$HOME/PureStudio-backups"
  mkdir -p "$base"
  snapshot=$(mktemp -d "$base/snapshot.XXXXXXXX")
  git rev-parse HEAD > "$snapshot/revision.txt"
  ./venv/bin/python --version > "$snapshot/python.txt"
  ./venv/bin/python -m pip freeze > "$snapshot/packages.txt"
  set -- data
  for item in .env seo_engine/config.json; do
    if [ -f "$item" ]; then set -- "$@" "$item"; fi
  done
  tar -cf "$snapshot/private.tar" "$@"
  (cd "$snapshot" && shasum -a 256 private.tar > private.sha256 && shasum -a 256 -c private.sha256)
  printf 'Snapshot saved to %s\n' "$snapshot"
)
```

### Restore without replaying work

1. In a new, **stopped** checkout at the recorded revision, recreate the virtual environment. Keep the old copy offline and intact. Confirm no second agent is attached. Before extracting, verify `shasum -a 256 -c private.sha256` in the snapshot folder and inspect the member paths with `tar -tf private.tar`. Use only your own verified archive. Restore into an empty staging directory first.
2. Check that `.env`, `seo_engine/config.json`, database paths and media match the snapshot. Protect both configuration files with mode 600, and restrict private directories to the owner. Review stored absolute paths, recovery of browser state, OAuth settings and any account authorizations invalidated by a machine change.
3. Run the following in the staging directory with a Python 3.11+ interpreter. It opens existing databases read-only and prints only their name and integrity result. Compare the files against the source inventory too. Passing this check cannot find missing files, expired credentials or an incorrect remote receipt.

```bash
python3 - <<'PY'
import sqlite3
from contextlib import closing
from pathlib import Path

files = sorted(Path("data").glob("*.sqlite"))
profile = Path("data/browser/profiles.sqlite")
if profile.exists():
    files.append(profile)
if not files:
    raise SystemExit("No databases found. Check the archive and directory.")
for path in files:
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"Inspect unexpected path {path}")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        ok = db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        print(path, "ok" if ok else "needs inspection")
        if not ok:
            raise SystemExit(1)
PY
```

4. Reconcile the snapshot date with newer Sent mail, remote posts, indexing receipts, Android history, claim rows and suppressions. Older databases can mark an already completed operation as due and can predate an opt-out. Keep workers stopped if anything is uncertain. Reconcile under maintenance with a tested migration before startup. Do not delete claims to clear an error.
5. Restore the verified files to their original relative locations, preserving names, sidecars and permissions. After checking every pending queue, start **one** engine. Run the page checks, inspect the first worker ticks, verify media and re-enable only intended schedules. Rebuild the menu app and reinstall the login agent at the final path if needed.

## Troubleshooting

| Symptom | First checks | Recovery and proof |
| --- | --- | --- |
| Dashboard offline or the wrong version appears | Inspect port 8000, the process working directory, the configured LaunchAgent and `data/dashboard-server.log`. Compare the copy being edited with the active copy. | Use `--check`, then `--start` if stopped. Restart when idle after a Python change. Verify the HTML and assets. Never stop a different service by port alone. |
| Quality shows unmeasured | Check for a completed HTTPS homepage audit after the markup upgrade. | Run a fresh audit. A partial resume can combine old and new measurements. |
| Analytics shows old dates | Check `failed` and the matching configured property. Inspect local credential file ownership and permissions without printing key contents. | Correct configuration or access and retry an explicit sync, or use CSV. |
| Link counts disagree | Compare verified publishers, restricted links, dated history events and source-index matches separately. | Verify exact source and destination, visibility, attribution and the latest successful check. A first observation alone gives no publication date. |
| Admin Studio cannot connect or a command times out | Check both client versions, the signed-in administrator, browser pop-up settings and the local page. Pairing expires after two minutes without a response. | Reconnect using `/suite connect` and test `/suite status`. A 30-second command timeout can occur after a job has started. Inspect Autopilot and Site Audit before retrying. |
| A button opens a blank panel | Open the full tool URL. Check its console, network response, frame policy and the anchor in `shell.js`. | Use the same host throughout. Reload the parent and child after changing markup. Test **Done**, navigation and the direct URL. |
| A request fails before any work appears | Compare the status, `detail`, field types and IDs with the model and handler. Check browser origin, live device selection and required confirmations. | Correct the precondition. Preserve origin checks. Confirm the actual network before using a VPN-dependent feature. |
| An integration appears configured but fails | Check the correct site or project, saved location, account access, allowed network, provider restrictions, response code and rate limits. | Use that service's check where available. A denial can have multiple causes. A zero metric, missing coverage and a denied key have different meanings. Redact all keys and cookies. |
| Work appears idle, duplicated or overdue | Compare enabled plans, deadlines, timestamps, worker locks and the last completed run. Check sleep, process health, current network and external schedules. | Wait for the current worker. Review whether another system already completed the step. Never run two engines on copies of the queue. |
| Database is locked or a table is missing | Identify all writers and the actual file. Check available disk space, installed revision and whether the feature ever initialized. | Wait for short transactions. Stop competing writers safely. Inspect a backup with the schema checklist. Preserve the original before any migration. |
| Crawl is empty or proposals are partial | Inspect robots permission, sitemap response, host, HTTP failures, page scope, size limits and individual run messages. | Compare a representative eligible page with the stored audit. Check again after the underlying issue is corrected. |
| A citation is absent from totals | Inspect the source and target pair, actual href, anchor, restriction, ownership, duplicate domain and verification date. | Recheck only public evidence. A discovery result, a sent email and a verified independent reference are different records. |
| Email, publishing or indexing stalled | Inspect the worker state, provider response and saved timestamp. Compare Sent, remote drafts, live URLs or discovery receipts where applicable. | Keep uncertain delivery in review. Cancel future attempts where appropriate. Retry only after excluding a prior successful effect and confirming continued eligibility. |
| Video is listed but cannot play | Inspect the job log and the actual input, output, audio and subtitle files. Check FFmpeg, fonts, model availability, duration and free disk. | Use a tiny authorized local fixture first. Confirm the output opens, audio is present and captions align before enqueueing a batch. |
| Browser launch returns 503 | Check the selected engine package and runtime in this checkout's venv, browser installation and the profile's existing session. | Use a fresh empty test profile in isolation. Installing a Python binding alone may leave its browser unavailable. |
| Android is missing or a handoff is uncertain | Check USB authorization, serial, Android user, foreground app, account, selected asset, network and local receipt. | Inspect the actual app before taking another action. Stop if the identity or screen is ambiguous. A local handoff is insufficient evidence of publication. |
| A secret was exposed | Identify which account and logs, backups or files are affected. | Revoke or rotate at the provider, replace local values, recheck access and remove leaked material from shared artifacts. Never paste a credential in a test or commit. |

## Change recipes

### Follow one feature end to end

Example for a new optional audit field. Find the visible control in [audit.html](dashboard/audit.html), then the request in [site_auditor/api.py](site_auditor/api.py). Trace the parsed value into [crawler.py](site_auditor/crawler.py) and [extractors.py](site_auditor/extractors.py). Check persistence and report aggregation in [report.py](site_auditor/report.py), CSV exports, the focused Growth view, and [Autopilot proposals](autopilot/proposals.py). Decide explicitly whether a daily run should collect the field and whether it is safe to display or export.

```bash
git grep -n -F '/api/audit' -- dashboard test_audit.py
git grep -n -F 'extracted' -- site_auditor dashboard/audit.html test_audit.py
git grep -n -F 'include_router' -- dashboard/app.py
```

| Change | Implementation sequence | Regression cases |
| --- | --- | --- |
| New input or output | Add a Pydantic field with an explicit compatibility default. Validate ranges, lengths and cross-field constraints. Thread it through the handler, storage, response and both UIs. Use text-safe rendering for third-party content. | Old payload, missing value, boundary values, invalid type, hostile markup, failed save and reload. |
| New page, panel or endpoint | Register its router or page in `dashboard/app.py`. Update sidebar, Quick jump, shell panel map and CSS as needed. Preserve host, origin, frame and cache behavior. Add page checks to the launcher where appropriate. | Direct navigation, embedded mode, back, reload, keyboard, narrow view, 4xx paths and success coverage. |
| New setting or provider | Update the example, typed defaults, server allowlist, redaction, persistence and test dispatch. Add the Settings form and service status. Trace all consumers. Make charges and remote data transfers explicit. | Blank, unchanged, invalid, clear, denied, offline, timeout, malformed result and no secret in responses or logs. Mock the service. |
| New database field or constraint | Update fresh creation and add a repeatable upgrade for prior files. Use short transactions and bound values. Preserve IDs and uniqueness. Update readers, writers, reports, backup checks and the DDL here. | Empty store, populated upgrade, repeated initialization, competing claims, rollback and recovery with actual fixture IDs. |
| New worker or externally visible action | Register start and teardown in the lifespan. Record durable authorization, due time, target identity and a single claim. Separate local preparation from external submission and reconciliation. | Disabled default, concurrent attempts, restart before and after submission, ambiguous timeout, pause, cancellation and suppression. |
| New media or device action | Validate filenames against the local inventory, check identity and consent, use an isolated temporary workspace, and clean up partial outputs. | Tiny fixture, absent tool, unsupported input, wrong device/user, lost focus, missing receipt and interrupted render. |

### Extend an Intelligence report

1. Add a local snapshot function to the appropriate module. Return `summary`, scalar `metrics`, `notes`, ordered `opportunities` and named tables of flat records. Limit every read, handle legacy schemas and separate failed checks from measured zero. Keep credentials, headers, raw response bodies and private URLs out of the response.
2. Register the report in [dashboard/intelligence.py](dashboard/intelligence.py) and its label, tables and import actions in [dashboard/intelligence.html](dashboard/intelligence.html). Check [the operations editor](dashboard/operations.js) for custom controls. Review the [batch export](seo_engine/export_reports.py) and [scheduled report](seo_engine/report_schedule.py) allowlists separately. Verify the hash route, filtering, paging, CSV quoting and JSON export. A dashboard load should never initiate a provider sync or submission.
3. If the report belongs in a paired command, update the summary grouping and test the existing command. Keep the local browser protocol and the separately deployed Admin client aligned. Only the summary should cross tabs.
4. Exercise empty storage, duplicate inputs, invalid permissions, incomplete crawls, stale or contradictory evidence and a valid fixture. Compare a fresh database with an upgraded fixture. Update the HTTP, schema and function inventories together with the [capability map](SEO_CAPABILITY_MAP.md).

### Release or roll back

1. Check `git status --short --branch` and `git rev-parse HEAD` in the intended checkout. Compare the proposed changes and test them in isolation first. Save a recovery point. Avoid overwriting local edits.
2. On a clean deployment tracking `main`, stop when idle and use `git pull --ff-only origin main`. If histories diverge, inspect them separately. Review changes to requirements, migrations, background actions and launch paths before running the new version. Reinstall requirements only as needed and run `./venv/bin/python -m pip check`.
3. For application changes, run the normal start and readiness checks. Rebuild the viewer only if its source, icons, interpreter or checkout path changed. Verify existing settings without displaying values. Inspect queue deadlines and the first worker results. A documentation-only update needs no restart.
4. If verification fails, stop the new engine and keep the failed state for diagnosis. Use the recorded revision in a separate checkout with a compatible environment. Check whether the previous code can read the current schema before moving data. If a restore is necessary, reconcile any later actions first. Keep the inactive engine stopped.
5. Update this handbook alongside behavioral changes. Check method and path counts, required fields, key names, migrations, data paths, worker intervals, links and the actual sidebar labels. Record which external effects were intentionally omitted from tests.

## Testing

Use a disposable copy of committed source. **Do not run the suite from an operator's populated checkout.** Tests can create databases, browser profiles, files and jobs. An archive excludes uncommitted edits and most machine-local state. For a proposed patch, test a local commit containing the changes. Use a dedicated test identity, no production environment variables, no connected devices or real account sessions, and locally installed test dependencies. Test fixtures may still require installed browser or font assets. Review new integration tests before running them.

```bash
(
  set -eu
  set -o pipefail
  base=$(pwd -P)
  test -x "$base/venv/bin/python"
  qa=$(mktemp -d)
  echo "Disposable checkout $qa"
  git archive HEAD | tar -xf - -C "$qa"
  ln -s "$base/venv" "$qa/venv"
  cd "$qa"
  mkdir -p qa-home
  export HOME="$qa/qa-home"
  export PYTHONDONTWRITEBYTECODE=1
  ./venv/bin/python -m unittest test_dashboard test_startup test_private_qa
  ./venv/bin/python verify_routes.py
)
```

This Bash example shares the interpreter only. It redirects the home directory, so a browser cached in the operator's home may be unavailable. For a dedicated QA environment, install the browser into that environment or point `PLAYWRIGHT_BROWSERS_PATH` at a clean test browser installation. Clear any inherited credentials before running the commands. Keep fixtures, test logs and generated assets outside Git. Review the printed scratch path before removing the disposable directory.

[verify_routes.py](verify_routes.py) runs unittest discovery and records actual response codes. It fails if **either** a test fails or an OpenAPI operation lacks an expected success. An endpoint with a successful fixture response can still have a failing runtime-specific test. OAuth callback, background recovery, visibility of actual placements and external delivery require separate checks.

| Area | Targeted tests in the repository root |
| --- | --- |
| Server, launch, UI and isolation | `test_market_answers`, `test_governance`, `test_private_audit`, `test_large_audit`, `test_render_retry`, `test_render_assets`, `test_audit_progress`, `test_provider_index`, `test_google_inspections`, `test_public_rank`, `test_open_graph`, `test_archive_index`, `test_dashboard`, `test_startup`, `test_launchagent`, `test_private_qa`, `test_turnkey`, `test_visual_kit`, `test_hardening` |
| Autopilot and evidence | `test_autopilot`, `test_growth_schedule`, `test_authority_watch`, `test_campaigns`, `test_link_watch`, `test_link_history`, `test_source_index`, `test_publisher_research`, `test_referral_search`, `test_earned`, `test_page_changes`, `test_bot_access`, `test_private_drafts`, `test_proposals`, `test_resource_rotation` |
| Research operations | `test_work_queue`, `test_web_index`, `test_prompt_tracking`, `test_experiments`, `test_report_schedule`, `test_export_reports`, `test_operations_routes` |
| Local report extensions | `test_channel_intel`, `test_pulse`, `test_opportunity_engine`, `test_release_review`, `test_link_audit`, `test_positions_adapter`, `test_portable`, `test_release_check`, `test_enterprise_ui` |
| SEO Intelligence and commands | `test_intelligence`, `test_citation_coverage`, `test_crawl_compare`, `test_serp_share`, `test_ai_visibility`, `test_content_planner`, `test_link_intersect`, `test_search_console`, `test_search_gaps`, `test_site_graph`, `test_technical_quality`, `test_resume`, `test_organic_intel`, `test_first_party` |
| Competitive research and editorial decisions | `test_competitive`, `test_market_trends`, `test_backlink_explorer`, `test_publisher_register`, `test_keyword_explorer`, `test_writing` |
| Portfolio, extraction and traffic | `test_portfolio`, `test_extraction`, `test_log_analytics`, `test_forecast` |
| Answer and brand comparisons | `test_answer_competition`, `test_perception` |
| SEO, Growth and audits | `test_seo`, `test_growth`, `test_growth_visuals`, `test_free_search`, `test_free_stack`, `test_opr_account`, `test_opr_route`, `test_optimizer`, `test_audit`, `test_crawler_privacy` |
| Settings, mail, publishing and discovery | `test_settings_checks`, `test_wordpress`, `test_wp_oauth`, `test_wp_calendar`, `test_distribution`, `test_syndication`, `test_indexing`, `test_publish_indexing`, `test_outreach`, `test_delivery_status` |
| Creative, media and browser | `test_ads`, `test_ingest`, `test_timeline`, `test_studio_visuals`, `test_research_shorts`, `test_antidetect`, `test_adapters`, `test_phase1`, `test_phase5` |
| Android | `test_mobile`, `test_brand_share`, `test_main_controls`, `test_tiktok` |

For offline report browser coverage, set `PURE_TEST_CHROMIUM` to a trusted Chromium executable and run `./venv/bin/python -m unittest test_portable` inside the isolated tree. The browser check skips if Playwright or Chromium is unavailable.

For a focused check, run `./venv/bin/python -m unittest test_audit test_crawler_privacy` inside the isolated tree. For full workstation verification, use the supported macOS target. Browser isolation and flow tests require a usable Camoucat or compatible runtime, visual checks require Chromium or Chrome and the real OCR fixture expects the macOS Arial Black font. A missing runtime leaves that path unverified.

**Manual acceptance pass** · Start the isolated dashboard with empty storage and stubbed services. Visit the six workspaces, all seven detailed tools and each focused panel. In SEO Intelligence, exercise synthetic CSV imports, a mock observation, filtered exports and a paired test tab with network operations stubbed. Verify disconnect and refused commands. Test keyboard navigation, narrow screens, empty states and error handling. Use synthetic media and simulated devices. Verify a harmless local edit survives reload and inspect the matching database row. Stop and restart with test jobs in different states and confirm recovery. Treat a real message, remote upload, provider charge, account change or public post as a separate authorized operation.
