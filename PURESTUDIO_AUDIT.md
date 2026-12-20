# PureStudio verification · 20 December 2026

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
