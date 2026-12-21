# PureStudio verification · 20 December 2026

The initial build of the five workbenches passed all 112 isolated tests in `./venv/bin/python verify_routes.py`. The verifier observed the expected success status for each of the 113 registered HTTP operations, including all 112 previous operations. Some operations share a parameterized route. Passing a route check does not establish live provider compatibility.

## Three-tier campaigns

With the saved getpurelabs.com plan enabled, the backlink switch runs a separate hourly worker. The first check starts when the dashboard loads the update. The dashboard must be running, with the Mac awake, online and on the confirmed VPN. Turning this switch off pauses local discovery and verification. It does not change separate publishing or Gmail schedules.

- Tier 1 counts domains with a verified link directly to the site. Tier 2 must link to a verified Tier 1 page. Tier 3 must link to a verified Tier 2 page.
- Each publisher counts at its closest level. Owned WordPress pages and known directory paths are shown separately and excluded from independent totals. A restricted step makes the downstream path restricted. The evidence list shows both endpoints and check times, including multiple pages from the same site. Results expire after seven days. A failed fetch is unavailable, not a confirmed removal.
- Each pass checks up to three saved placement pages, capped at 50 per UTC day. The worker searches up to three public page addresses per pass using free DuckDuckGo results. It stops on an empty result or provider block. Each pass checks up to eight additional pages, with a maximum of 192 per UTC day. There is room for 960 candidate URL pairs. New candidates cannot displace previously verified links. Known directory paths are excluded from further discovery queries. The published exercises and invited resource collections seed the search. Search results, invitations and CRM stages alone count for zero.
- The local process never sends mail, posts articles or starts a platform drip. The editorial calendar stays separate from private drafts. Autopilot shows unused private topics for the selected keywords.
- IndexNow keeps pending public changes after an unsuccessful key check and revalidates them on the next comparable audit. Existing failed or cancelled deliveries stay under manual control. Audit recommendations consider every page returning an HTTP response and display up to twelve proposed edits.

## Hourly verification and Android Main

With the existing getpurelabs.com plan enabled and the Mac on its confirmed VPN, run `/bin/bash ./enable_autopilot.command --boost` to enable hourly checks and restart the supervised dashboard. The installer stops if it detects work in progress. The daily audit, article calendar and separate email limits stay unchanged. A directory count indicates a live reference, never an endorsement.

The Autopilot panel counts direct third-party referring domains separately for getpurelabs.com and purelabsresearch.wordpress.com. A publisher that links to both appears once under each destination. Each publisher still counts only once at its closest tier. Directory paths including ViralGo stay outside the independent counts.

Open the signed-in @getpurelabs profile on Android Main. In Fleet → Devices select the emulator, Main and TikTok. Choose one unused research video and read its caption. **Open for review** hands off the video once for manual completion. **Post to @getpurelabs** requests one public submission with the account, caption, disclosure and audience checks below. The buttons share the same one-use record as the Terminal commands. A warning after handoff requires checking the emulator directly.

For the Terminal interface, run `./venv/bin/python -m autopilot.tiktok` to list the local receipts. A missing receipt says nothing about manual uploads. Check your public profile first.

- Choose one unused number. Clips 1–4 use existing Studio renders. Clip 5 requires the exact original `PURE-Record-ID.mp4` in the Mac user's Downloads folder.
- `./venv/bin/python -m autopilot.tiktok --prepare 5` opens one share for manual completion. Check your audience, disclosure and caption before posting.
- For one public submission use `./venv/bin/python -m autopilot.tiktok --post 5` in place of prepare. It can tap Post only in the same verified Main session, with the expected caption, public audience and visible Promotional content label. Missing disclosure or an unexpected prompt leaves completion to you on the emulator. No login, disclosure or agreement is accepted automatically.
- Both actions reserve the same clip before dispatch. Never run both for one video. Verify any uncertain outcome directly in TikTok. A local app success message does not verify a public URL. No background social replays are scheduled.

## Free editorial distribution

After updating and restarting the dashboard with no active jobs, use the switches individually or together.

- `./venv/bin/python -m autopilot.distribution --links` enables periodic checks on placements saved in Outreach for the active getpurelabs.com plan. Add confirmed publisher URLs to Outreach. The queue rotates through up to 50 distinct placement URLs per day. Owned links are reported separately. The same option checks robots.txt permissions for Googlebot, Bingbot and OAI-SearchBot against eligible audited URLs. This measures crawl permissions only. The dashboard displays actual IndexNow delivery states for the latest automatic batch. Disable link and crawler checks in Autopilot.
- `./venv/bin/python -m autopilot.distribution --calendar` checks the public first story and reconciles the three native WordPress entries for Dec 27, Jan 3 and Jan 10 at 8 p.m. Toronto time. Leave default newsletter sends off. For this series a missing scheduled story pauses reconciliation and requires review in WordPress. A separate fresh series under a different first URL would schedule three posts at seven-day intervals. Never use this switch to retry an uncertain submission. It does not publish local draft queues.
- `./venv/bin/python -m autopilot.distribution --clips --main` renders four silent videos and caption files in `data/processed_videos`, registers previews and copies the videos to Main in a single connected emulator. Omit `--main` for Mac only. Append `--share 1` to open the first verified clip with TikTok's Android share flow for review. Choose numbers 2 through 4 for later clips. Each clip is handed off once, even if confirmation fails. If a handoff is uncertain, check TikTok before using the Main gallery. Verify @getpurelabs, the caption and applicable brand disclosure in TikTok. Do not also schedule the same video through another publisher. No social posts or email are sent by these commands.

## Local update and private verification

From the PureStudio checkout on the Mac, finish any active jobs. Run these commands on the main branch.

```bash
git pull --ff-only origin main
/bin/bash ./restart_dashboard.command
```

Run `/bin/bash ./restart_dashboard.command --check` to test an existing instance without restarting it. The engine writes to `data/dashboard-server.log`. Keep that file and the ignored local settings private.

- In Settings, select **Set up** for a missing connection. **Test All** checks saved accounts and local tools. IMAP opens the inbox read-only and SMTP authenticates without sending a message. A confirmation domain is only needed to review links.
- Use the HTTPS WordPress.com site address and the registered application’s client ID and secret. Register the exact callback shown in Settings. Select **Connect WordPress.com** and authorize the intended site. The authorization check verifies the site role without creating a post. Self-hosted WordPress uses a username and an application password.
- **5sim**, **CapSolver** and **2Captcha** verify saved credentials with read-only provider calls. No orders or challenges are submitted. The workflow editor keeps SMS entry manual and limits image review to local and PureLabs test pages.
- Growth passes the selected keyword into an empty article editor. **Done** saves valid edits locally. Post-publication IndexNow is opt-in. It requires a matching key file and only queues an HTTPS URL returned by the publisher on your configured host. Review the queue if submission fails. Do not republish to retry indexing.
- Autopilot runs one job at a time, records partial results and waits for the crawl it started. A provider HTTP 429 stops further keyword checks in that run. After a restart, inspect interrupted jobs before retrying them.
- Fleet requires a device and confirmation for live work. The Android emulator cannot publish video or run the 14-day plan. A browser workflow requires a desktop profile, independent of the Android device list.

The private integration tests in `test_private_qa.py`, `test_publish_indexing.py`, `test_wordpress.py`, `test_wp_oauth.py` and `test_settings_checks.py` use isolated storage and simulated services. The route inventory below describes the original build.

## Background growth on macOS

Use `/bin/bash ./enable_autopilot.command` to install a per-user LaunchAgent. It starts the local dashboard at login, prevents idle sleep while running and restarts it after a crash. Keep the Mac plugged in, logged in, awake, online and connected to Proton VPN. The VPN checkbox records your confirmation. It cannot detect a disconnected VPN. A changed public IPv4 address may require updating Open PageRank.

Use `/bin/bash ./enable_autopilot.command --growth` to also enable all three daily options and queue an initial run on the active getpurelabs.com plan. The website must match Settings → Indexing. Existing keywords, trackers and due time are preserved. Repeating the install with all options enabled does not queue another run.

- Open PageRank checks once per UTC day. Missing coverage produces a status in the run log. A score is saved to Growth when available.
- Private drafts use local Ollama for up to one new documentation topic per UTC day while eligible topics remain. Review drafts in Growth. Nothing is published.
- IndexNow scans the homepage and advertised sitemap, up to 500 URLs. Only new or changed public, canonical pages with a valid site key are queued. The first comparable scan establishes a baseline. Check delivery in Growth. IndexNow cannot request an Open PageRank listing.

Turn off the 24/7 switch to stop future daily runs. Existing queued notifications and independent keyword trackers have their own controls in Growth. Quit pauses the engine until the next login or launch. To remove automatic startup and stop the engine, run `/bin/bash ./enable_autopilot.command --disable` while idle.

## Workbenches

- [Autopilot](http://localhost:8000/autopilot) is also the home screen. Edit the site and keywords, then save. The optional 24/7 switch starts the free Daily Growth Loop immediately and schedules it every 24 hours. Leave the Mac awake, PureStudio running and Proton VPN connected. The schedule survives restarts and runs once if overdue. Turning it off prevents future runs.
- The growth loop checks DuckDuckGo visibility, saves search suggestions and audits ten pages by default. SEO Fixer runs just the audit and proposes edits for review. Neither action modifies the live site. Link → 5 Videos uses one authorized source and returns five separate MP4 downloads. Select a recent run to see its output or switch to All activity.
- [Growth](http://localhost:8000/growth) combines search, audits, outreach and indexing. Open a linked keyword or crawl from Autopilot to review its saved results.
- [Studio](http://localhost:8000/studio) accepts an ad link, a direct video link or a local file. Check the transcript and clip order before rendering. If speech recognition is unavailable, edit the script and use the Mac voice.
- [Fleet](http://localhost:8000/fleet) manages browser profiles and Android devices. The original tool URLs remain available. Detailed controls open inline and Done returns to the workbench.
- [Settings](http://localhost:8000/settings) saves edits across services. Each service test uses the saved configuration or offers to save that service’s changes first.

## Visual reports and verification

The metrics, charts and progress indicators use local records. Empty datasets stay empty. Tables keep the current filter, sort and page while the data refreshes.

| Area | Verified behavior | Live dependencies |
| --- | --- | --- |
| Autopilot | The overview counts unique active keywords, distinct placement URLs marked Live and unfinished video jobs. The sparkline compares two seven-day UTC windows. Expand a history row for the full output. | The audit score is the percentage of checked URLs with HTTP 200 and no reported issues in the latest completed HTTPS home page crawl. The delta compares the last two crawls of the saved site. |
| Profile connectivity | The IP check uses the selected profile. Credentials stay out of responses. Latency and IP badges reflect the most recent manual check on this page. Sticky session shows the saved preference. | No external proxy or USB tether was tested. |
| Android fleet | A mixed USB and emulator fixture verified independent network, work profile and Airplane Mode reporting. The 14-day bar separates completed days from pending sessions. | ADB detected no authorized devices. No real phone or emulator actions ran. |
| Browser workflows | Branching, forward jumps, bounded retries, CSV mapping and manual verification waits were exercised locally. | Test-image OCR runs locally. Complete challenges and submit SMS codes in the browser. |
| Email and prospect research | Fixtures cover IMAP recipient and host checks, search targets, duplicates, indexing retries and queue actions. | No live inbox or index submissions. |
| Video production | FFmpeg rendered five distinct clips. The system voice and local Whisper produced a timed transcript. Tests cover the optional cloning and GPU hooks with fixtures. | A real voice clone, lip-sync CLI and remote rendering were not exercised. |
| Site audit | SQLite reports, extraction, comparisons, issue categorization and CSV export were checked with fixtures. | No customer website was crawled. |
| Search intelligence | Rank visibility is the share of recorded checks in the top ten each UTC day. Missing checks are excluded. The domain report uses [DataForSEO backlink fields](https://docs.dataforseo.com/v3/backlinks/backlinks/live/) for domain and page ranks, and [summary data](https://docs.dataforseo.com/v3/backlinks/summary/live/) for follow counts. | Paid reports and Open PageRank used recorded response shapes. No credits were spent. |
| Outreach | The pipeline, contact table, reports and live-link checker were verified with local responses. | No mail, follow-up or publication was sent. |
| Saved ads | Offline browser checks exercised board and tag filters, creative briefs, Spyder, transcription handoff and rendering progress. | No live ad library requests. |
| Settings | Test All probes local tools and services with saved credentials. The status grid reports elapsed server time for each completed check. Local checks launched Chromium and Camoufox and contacted Ollama. | Third-party checks used fixtures. The initial build measured only website availability. The current account checks require valid credentials. |

Set `WHISPER_ENGINE` to `faster-whisper` to use an installed CTranslate2 model with cached weights. The default is `openai-whisper`. `WHISPER_MODEL` selects the model. `QWEN_TTS_MODEL` overrides the voice model. Set `LIPSYNC_API_KEY` in Settings only if the selected HTTPS processor requires a bearer token.

## Getting started

1. Open [Settings](http://localhost:8000/settings) and run the system health check. Settings writes changes to the local .env file. Environment variables override .env, followed by data/seo-config.json and seo_engine/config.json. Keep credentials in these ignored files. The server is designed for loopback access only.
2. For free SEO research, connect this Mac to Proton VPN, confirm in the sidebar and use DuckDuckGo or Bing. Keep the VPN connected for scheduled searches and publishing. Saved VPN confirmation is a user declaration. Search HTML and availability can change. Missing results do not establish a rank.
3. Try Fleet in simulation before using a live phone. Check the selected work profile and signed-in account before scheduling posts. A new app installation uses Android’s existing package and does not duplicate sign-in data.

## Integration limits

- In Growth → SEO → Domain overview, choose **Open PageRank** for authority and weighted referring domains. A live lookup uses one domain. **Saved domain** reloads that provider’s report without using quota. Settings tests the account through the [usage endpoint](https://keywordseverywhere.com/openpagerank/docs) without looking up a domain.
- Free keys work from the IPv4 address registered on the [Open PageRank account](https://keywordseverywhere.com/account/openpagerank). A VPN reconnect can change the outgoing address. For an address error, compare the test with recent account activity before changing anything. The address applies to every key in the account.
- Select **DataForSEO** separately for backlink details. Check [pricing](https://dataforseo.com/pricing) before approving a live report.
- The manual browser bridge needs USB tethering visible as an IPv4 network interface on macOS. It binds the web connection to that interface, uses the Mac resolver and listens only on 127.0.0.1:8888. Restore the profile connection to disconnect. After a restart, explicitly reconnect the tether. Desktop workflows and publishing stay separate.
- Sign-ins remain in the original browser storage. Only theme, locale, language and currency are portable. Image OCR is for local tests. Browser challenges and SMS codes require manual completion.
- FFmpeg processed local fixtures. Supplied scripts and ad remix cuts use estimated timings. Install mlx-audio separately for local voice cloning. The fallback uses the macOS system voice. Local lip sync requires a trusted LIPSYNC_COMMAND wrapper accepting {video}, {audio} and {output}. Remote processing sends media to LIPSYNC_ENDPOINT only when selected.
- Live Android posting, external search and ad libraries, mail delivery, CMS publishing, indexing, voice models and GPU endpoints were not verified with real accounts. Check mail replies and opt-outs before follow-ups. Index notifications only indicate submission. Ad capture can fall back to still images. Automatic Meta watches require the page to stay open.
- Headless Chrome loaded all five workbenches at 390 and 1300 pixels. With temporary storage and service doubles, browser checks exercised all three run cards, scheduling, report links, key editing and seven inline tools. The five-video check downloaded five distinct MP4s from a real FFmpeg render of a local test clip.

## Route checks

```text
GET /jobs [200]
POST /jobs [202, 400, 422]
GET /videos/{key} [200]
GET /api/autopilot [200]
GET /api/autopilot/overview [200]
POST /api/autopilot/schedule [200, 400]
POST /api/autopilot/run [200, 400, 409]
GET /autopilot [200]
GET / [200]
GET /growth [200]
GET /studio [200]
GET /fleet [200]
GET /video [200]
GET /shell.js [200]
GET /style.css [200]
GET /mobile [200]
GET /antidetect [200]
GET /settings [200]
GET /api/settings [200]
POST /api/settings [200, 400]
POST /api/settings/test/{service} [200]
POST /api/video/batch-matrix [200, 400]
GET /api/video/raw/{name} [200]
GET /api/video/{key}/karaoke [200]
POST /api/video/ingest [200, 400, 404, 422]
GET /ads [200]
GET /api/ads [200]
POST /api/ads/watch [200]
DELETE /api/ads/watch/{key} [200]
POST /api/ads/capture [200, 400]
GET /api/ads/{key}/asset/{kind} [200]
PUT /api/ads/{key} [200]
POST /api/ads/{key}/brief [200]
POST /api/ads/{key}/remix [200]
GET /audit [200]
GET /outreach [200]
GET /api/audit [200]
POST /api/audit [200, 400, 409, 422]
POST /api/audit/{key}/stop [200]
GET /api/audit/{key} [200]
GET /api/audit/{key}/page [200]
GET /api/audit/{key}/export.csv [200]
GET /api/audit/{key}/diff [200]
GET /api/outreach [200]
POST /api/outreach/harvest [200, 400]
PUT /api/outreach/prospects/{key} [200]
POST /api/outreach/prospects/{key}/draft [200]
POST /api/outreach/prospects/{key}/sequence [200, 400, 409]
POST /api/outreach/prospects/{key}/stop [200]
POST /api/outreach/prospects/{key}/check [200]
POST /api/outreach/citations [200]
PUT /api/outreach/diversity [200, 422]
GET /api/outreach/diversity [200]
GET /api/outreach/placements.{kind} [200]
GET /api/mobile/queue [200]
POST /api/mobile/queue [200]
DELETE /api/mobile/queue/{key} [200]
POST /api/mobile/queue/{key}/resume [200]
GET /api/mobile/devices [200]
GET /api/mobile/devices/{serial}/network [200]
POST /api/mobile/devices/{serial}/clone-app [200]
GET /api/mobile/logs [200]
POST /api/mobile/{kind} [200, 400]
GET /api/workflows [200]
POST /api/workflows [200, 422]
POST /api/workflows/run [200, 400]
GET /api/workflows/screens/{profile}/{name} [200]
POST /api/antidetect/workflows/run-batch [200]
GET /api/domains [200]
POST /api/domains [200, 400]
POST /api/domains/check [200]
GET /api/domains/harvest [200]
POST /api/domains/harvest [200]
POST /api/domains/bulk [200, 400]
GET /api/campaigns [200]
POST /api/campaigns [200]
POST /api/campaigns/{key}/schedule [200, 409]
POST /api/campaigns/{key}/{action} [200]
GET /api/seo/indexing [200]
POST /api/seo/indexing [200, 400]
POST /api/seo/indexing/{key}/{action} [200, 400]
GET /studio.js [200]
GET /api/antidetect/profiles [200]
POST /api/antidetect/profiles [200, 409]
GET /api/antidetect/logs [200]
POST /api/antidetect/profiles/{key}/launch [200, 400]
POST /api/antidetect/profiles/{key}/close [200]
POST /api/antidetect/profiles/{key}/check-ip [200]
DELETE /api/antidetect/profiles/{key} [200, 409]
POST /api/antidetect/solve-captcha [200]
POST /api/antidetect/profiles/{key}/preferences [200]
POST /api/antidetect/profiles/{key}/cookies/export [200]
POST /api/antidetect/profiles/{key}/cookies/import [200, 400]
POST /api/antidetect/profiles/{key}/network [200]
GET /seo [200]
GET /api/seo/logs [200]
GET /api/seo/state [200]
GET /api/seo/research [200]
POST /api/seo/research [200, 400]
POST /api/seo/drafts [200]
GET /api/seo/drafts/{key} [200]
PUT /api/seo/drafts/{key} [200]
GET /api/seo/drafts/{key}/export/{kind} [200]
POST /api/seo/drafts/{key}/publish/{platform} [200, 400]
POST /api/seo/notify/{kind} [200, 400]
POST /api/seo/confirmation [200, 400]
POST /api/seo/intel [200, 400]
GET /api/seo/intel/ranks [200]
DELETE /api/seo/intel/ranks/{key} [200]
POST /api/seo/intel/optimizer [200, 400]
GET /api/video/files [200]
POST /api/video/compose [200, 400]
GET /videos/{key}/captions [200]
```

---

# Previous verification · before the suite expansion

**Release status — partial.** 35 of 38 tests passed. The existing dashboard process could not be restarted. It may still serve previous code.

Run `venv/bin/python verify_routes.py` from the project directory to repeat the isolated suite and print HTTP results. It exits unsuccessfully if tests fail or any registered operation lacks its expected success status. The route table below records in-process requests with fixtures, simulated devices and real local processing. A 200 on a queued task indicates acceptance only. A 200 for a parameterized route covers at least one parameter value.

## Video Factory

- Tested five FFmpeg renders of a synthetic landscape clip. The five MD5 filenames differed. A decoded frame measured 1080 × 1920 and both edge columns retained the source color. A test title tag was absent. The render uses a 1134 × 2016 minimum cover scale and centered crop. A 5% zoom cannot guarantee removal of every watermark, baked-in bar or duplicate perceptual hash. MP4 container fields can remain.
- Tested a supplied nine-word script, local audio and a looping music bed through the real encoder. Three subtitle cues were created. Script timing is estimated. A single word stays a single cue.
- Native PyTorch failed during library initialization in the sandbox. The Whisper worker isolates this failure from FastAPI. Automatic transcription and batch transcription remain unverified. Network downloads and Edge TTS were tested with doubles. URL variants and caption composition are separate controls.

## Mobile Bot

- Simulated user 0, 10 and 12 launches with both TikTok packages and Instagram. Tested compressed dump failure, invalid XML, double tap requests, swipe paths, queue pause and resume. Missing controls stop sensitive actions. A straight swipe is logged explicitly if the curved path cannot be used.
- Android Studio's emulator port and ADB listener were present. The sandbox denied ADB access. No real gestures, messages, likes, comments or airplane-mode changes were verified. The 10-second test option disables likes and starts its timer after launch and tab selection. The simulator used a virtual clock. Actual timing depends on device latency.
- The latest-post selector depends on visible accessibility labels. It cannot verify recency on every grid. Profile and account checks stop actions when the target cannot be confirmed.

## Browser Profiles

- The real offline OCR endpoint read 2748 from a generated PNG. The builder's image step returns text for review on local or PureLabs pages. The preference transfer covers storefront theme, language, locale and currency only. Authentication cookies stay in each browser profile.
- Camoufox uses the installed Camoucat runtime. Playwright 1.62.0 resolves the previous dependency conflict. GeoIP lookup is opt-in. The browser process aborted during macOS application registration. The real isolation, browser routes and workflow tests failed. Canvas, WebGL, audio behavior, location, viewport, session persistence and rendered UI remain unverified.
- Website review and Medium draft templates are available. Instagram and TikTok stay on Android. No desktop social templates or TikTok upload workflow were added.

## SEO and traffic

- Tested suggestions, questions, draft fallback, campaign transitions, notifications and status checks with local fixtures. Long-form output depends on an installed Ollama model. The offline fallback is a short template. Tier 2 uses the published parent URL. Existing destinations are Medium, Blogger, WordPress and Telegraph. Dedicated social-bookmark integrations are absent.
- Ollama had a listener but refused sandbox connections. No live search, publication, proxy check or ping was verified. INDEXNOW_KEY, RSS_FEED, XMLRPC_ENDPOINTS and CHECK_PROXIES were unset. See seo_engine/config.example.json. IndexNow submissions are restricted to the configured site. Feed notifications and XML-RPC pings do not prove indexing.

## Dashboard

The restart script could not inspect the listener with ps and left it running. All five pages and shared assets returned 200 in process. JavaScript syntax checks and pip check passed. The logo viewBox was adjusted, but visual clipping was not verified. POST /jobs returns 202 by design. Expected rejection cases include invalid parameters, missing confirmation and duplicate profiles. The browser launch 503 was a real failure.

## In-process method and route results

```text
GET /jobs [200]
POST /jobs [202, 400, 422]
GET /videos/{key} [200]
GET / [200]
GET /video [200]
GET /shell.js [200]
GET /style.css [200]
GET /mobile [200]
GET /antidetect [200]
GET /api/mobile/queue [200]
POST /api/mobile/queue [200]
DELETE /api/mobile/queue/{key} [200]
POST /api/mobile/queue/{key}/resume [200]
GET /api/mobile/devices [200]
GET /api/mobile/logs [200]
POST /api/mobile/{kind} [200, 400]
GET /api/workflows [200]
POST /api/workflows [200]
POST /api/workflows/run [200]
GET /api/workflows/screens/{profile}/{name} [200]
GET /api/domains [200]
POST /api/domains [200, 400]
POST /api/domains/check [200]
GET /api/campaigns [200]
POST /api/campaigns [200]
POST /api/campaigns/{key}/{action} [200]
GET /studio.js [200]
GET /api/antidetect/profiles [200]
POST /api/antidetect/profiles [200, 409]
GET /api/antidetect/logs [200]
POST /api/antidetect/profiles/{key}/launch [200, 400, 503]
POST /api/antidetect/profiles/{key}/close [200]
DELETE /api/antidetect/profiles/{key} [200]
POST /api/antidetect/solve-captcha [200]
POST /api/antidetect/profiles/{key}/preferences [200]
GET /seo [200]
GET /api/seo/logs [200]
GET /api/seo/state [200]
GET /api/seo/research [200]
POST /api/seo/research [200, 400]
POST /api/seo/drafts [200]
GET /api/seo/drafts/{key} [200]
PUT /api/seo/drafts/{key} [200]
GET /api/seo/drafts/{key}/export/{kind} [200]
POST /api/seo/drafts/{key}/publish/{platform} [200, 400]
POST /api/seo/notify/{kind} [200, 400]
GET /api/video/files [200]
POST /api/video/compose [200]
GET /videos/{key}/captions [200]
```
