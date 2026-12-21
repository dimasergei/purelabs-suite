# PureStudio SEO capability map

**What counts as progress?** A publisher adds a relevant citation, a page becomes easier for readers and crawlers to find, or an observed search or AI result changes. A scheduled check, a generated draft and a delivery receipt each describe work done. None establishes those outcomes.

## Release scope

The comparison uses the deployed [five-minute worker revision](https://github.com/dimasergei/purelabs-suite/commit/ede0ed7bd04554f46d9a85c7c92a2b5dd2471128) as the baseline on December 21, 2026. Treat later capabilities separately from this baseline. The [operator handbook](README.md) covers setup, API contracts, storage and recovery.

### Current release · SEO Intelligence

Open [SEO Intelligence](http://localhost:8000/intelligence) in the sidebar. **Overview** combines the campaign clock, verified-site goal, six report cards and available opportunities. Use **Refresh** to reread local reports. Select a table, filter it, then choose **Export CSV** or **Export JSON**. Exports cover the matching rows on every page of that table. A limited report remains limited in the export.

| Control and implementation | What the current release adds | What remains outside the evidence |
| --- | --- | --- |
| [Backlinks](http://localhost:8000/intelligence#links) · [link_intersect.py](seo_engine/link_intersect.py) | Compares referring publishers across imported target domains. Ranks gaps by review eligibility and competitor overlap. Separates verified direct sites, restricted links, owned sources, directories and WordPress referrals. Displays up to 300 gap examples, 100 competitors and 30 import receipts. | Imported rows never create verified links. A missing row in a later export leaves prior status unchanged. This is bounded competitor research, with no Semrush or Ahrefs index subscription. |
| [Site structure](http://localhost:8000/intelligence#graph) · [site_graph.py](seo_engine/site_graph.py) | Reads the latest completed homepage audit. Flags internal links to observed 404s, 410s and redirects, possible orphans, disconnected groups, single incoming paths and pages at least four clicks deep. Compares links among pages shared by two compatible crawls. | The highest internal weight in this crawl is scaled to 100. It measures navigation structure only. Coverage is bounded at 5,000 pages and 50,000 links. Partial graphs with overflow withhold depth, weight and comparisons. |
| [Keywords](http://localhost:8000/intelligence#keywords) · [search_gaps.py](seo_engine/search_gaps.py) | Compares active tracker observations, URL switches, competing hosts and title or heading coverage. Reads up to 200 trackers, 200 saved reports, 1,000 ideas and 1,000 audited pages. Use **Open Growth** to collect a missing baseline. | A top-ten gap needs ten distinct organic results. Partial searches remain separate. A heading mismatch or two ranking pages raises an editorial question. No search volume or loss of traffic follows from it. |
| [Search Console](http://localhost:8000/intelligence#console) · [search_console.py](seo_engine/search_console.py) | Calculates clicks, impressions and CTR from supplied rows. Flags positions above 10 through 20 and top-ten rows with at least 20 impressions plus zero clicks or below-report CTR. Supports paired periods in one file. | No automatic account access. Query and page reports overlap. Never sum them, infer query-to-page relationships or compare independent uploads as two periods. |
| [AI citations](http://localhost:8000/intelligence#ai) · [ai_visibility.py](seo_engine/ai_visibility.py) | Summarizes the latest 1,000 distinct manually reviewed public answers by provider, question, Toronto date and branded or unbranded segment. Separates mentions, direct citations and the owned WordPress site. | No autonomous model requests, web validation or proprietary prompt panel. Citation rate uses observed answers as the denominator. Share of citations counts each cited host once per answer. An empty denominator is unmeasured. |
| [Briefs](http://localhost:8000/intelligence#briefs) · [content_planner.py](seo_engine/content_planner.py) | Maps available evidence from the other reports to ten educational topic templates. Each matched brief lists a proposed exercise, fields to verify, evidence, existing pages and possible internal links. | The planner does not edit pages, commission articles, publish drafts or secure placements. Verify content overlap, reuse terms and educational value before drafting. |

**How this changes the comparisons below.** Backlinks, Keywords, Search Console, AI citations and Briefs bring part of the Semrush and Ahrefs analysis workflow into the local workspace. Site structure adds a crawl-based diagnostic layer relevant to the SEO Spider comparison. The Admin Studio commands can request checks and read summaries. They leave publisher accounts, campaign diagram design, third-party posting and the managed services described under RankerX, GSA and FATJOE outside the bridge.

### Input checklist

- **Backlinks → Import backlink CSV → Import file.** Use an authorized UTF-8 comma, semicolon or tab-separated export with at most 2,000,000 bytes, 10,000 data rows and 160 columns. A minimal header is `source,target`. Optional columns include `rel`, `nofollow`, `ugc`, `sponsored`, `follow`, `status` and `lost`. Use plain external HTTPS URL pairs without credentials, query strings, fragments or encoded paths. Missing rel information stays unknown. Use an explicit status such as `lost` or `recovered` when supported by the source. Repeated pairs merge, conflicting statuses in one file fail and the local database accepts 100,000 distinct pairs. Check the skipped and duplicate counts.
- **Search Console → Import Search Console CSV · getpurelabs.com only → Import file.** Use only an authorized export for this property. The public-only monitoring workflow requires no account access or private upload. The optional import accepts UTF-8 up to 2 MiB with the header `Top pages,Clicks,Impressions,CTR,Position` or `Top queries,Clicks,Impressions,CTR,Position`. Give each page or query one row. Use percentages such as `5%` for five clicks in 100 impressions. A comparison needs the same four measures under two consistent period labels. Confirm replacement of the matching local report before importing. Invalid data leaves the previous report intact.
- **AI citations → Record a public AI answer → Save observation.** Record an already public answer only. Select the provider, supply the matching HTTPS answer URL and enter the exact question in 5–400 characters. Include all cited public HTTPS URLs, one per line, up to 40. Leave the sources blank only if the answer cited none. Omit credentials, query strings, fragments and encoded paths. Mark the name mention separately and confirm the answer and full source list. If an answer or its sources cannot be represented accurately, skip it. Reusing the same answer URL cannot add another observation.

The AI form accepts ChatGPT and Claude share paths at `chatgpt.com/share/` and `claude.ai/share/` with a complete UUID, Gemini at `gemini.google.com/share/` or `g.co/gemini/share/`, Copilot at `copilot.microsoft.com/shares/` and Perplexity at `www.perplexity.ai/search/` or `perplexity.ai/search/`. A URL matching those forms still needs human verification. Never publish a private chat merely to populate a metric.

### Admin Studio commands

Both the local suite and [Admin Studio](https://getpurelabs.com/admin-studio.html) need the matching bridge code. In the same browser on the Mac, use a signed-in administrator with Studio access and no impersonation. Finish active work and remove attachments. Enter `/suite connect`, then select **Connect Admin Studio** on the local page and confirm access for the intended tab. Keep both tabs open. Enter commands after the connected confirmation. Commands entered before pairing do not replay.

| Commands | Behavior |
| --- | --- |
| `/suite status`, `/suite analyze`, `/suite leads` | Return the campaign summary, the combined local report summaries or the count of unverified publishers, respectively. Review records in the local dashboard. |
| `/suite links`, `/suite graph`, `/suite keywords`, `/suite console`, `/suite ai`, `/suite briefs` | Read the matching report summary. For example, `/suite show my keyword gaps` is an alias for `/suite keywords`. |
| `/suite audit` or **Run audit** | Request a public homepage and sitemap crawl for getpurelabs.com with up to 500 URLs and depth 6. Check [Site Audit](http://localhost:8000/audit) for completion before refreshing the graph. |
| `/suite discover` or **Find links** | Request a due check on the enabled Pure backlink plan. The existing five-minute clock, daily budgets and search cooldown still apply. Check [Autopilot](http://localhost:8000/autopilot#citations) for the outcome. |
| `/suite grow` | Request both the audit and the due link check. The linked campaign must be enabled. If another audit is active, check the dashboard before retrying. |
| `/suite disconnect` or **Disconnect Admin Studio** | Close the current command channel. Already requested work has its own lifecycle. |

Before using `/suite audit`, `/suite discover` or `/suite grow`, connect the Mac to Proton VPN and confirm **System health → Proton VPN** locally. The [bridge](dashboard/suite-bridge.js) handles only supported command names through a paired tab. The [local handler](dashboard/intelligence.py) returns summaries and receipts. It cannot run arbitrary shell commands, buy links, send pitches or publish changes. The interface offers bounded local actions in the chat composer. An open-ended AI instruction cannot unlock additional actions.

## Start with the decision

| Question | Where to look | What supports a decision |
| --- | --- | --- |
| Which resources need outside citations? | [Link campaigns](http://localhost:8000/autopilot#citations) and the [crawl inventory](http://localhost:8000/audit) | Match final source and destination URLs, including path and trailing slash. Separate resources with no observation from a confirmed removal. |
| Which editor could use this material? | **Publishers to review** in Link campaigns | A current invitation on the publisher's own page, an exact topic fit and an eligible sender. The 0–3 score only checks wording in a search result title and path. |
| Has someone already contacted them? | Connected personal Gmail, including Sent | Check parent institutions, aliases, replies, failures, commitments and declines. An existing send closes the opportunity even when delivery failed. |
| Is a page losing search visibility? | [Growth](http://localhost:8000/growth#seo) → tracker history and [Site Audit](http://localhost:8000/audit) → crawl comparison | Match the same query, device, country, engine, date range and URL. Compare completed crawls with similar scope. |
| Did an AI answer use Pure? | Actual dated answer, prompt, product, locale, source link and cited passage | Separate a brand mention, a source citation and a referral visit. Mark missing evidence **unmeasured**. |

Vendor links below point to public feature descriptions. Products sell different combinations of software, data access, optional add-ons and managed labor. The comparison covers those product families, without assuming that the highest subscription bundles every item. It makes no claim about a connected account's entitlements. No trial, paid API call or order is needed to read this map.

## Semrush

Compare [toolkits](https://www.semrush.com/features/), [Enterprise](https://enterprise.semrush.com/), [Enterprise AIO](https://www.semrush.com/pricing/enterprise/), [AI visibility](https://enterprise.semrush.com/discover-enterprise/ai-visibility-platform/) and [API catalog](https://developer.semrush.com/api/v3/).

| Capability | PureStudio baseline | Remaining gap or dependency |
| --- | --- | --- |
| Keyword demand, intent and opportunity | [Topic research](seo_engine/keyword_research.py) stores suggestions, questions and sitemap discoveries. [Keyword reports](seo_engine/intel.py) separate live and stored results. | Autocomplete provides ideas. Volume, difficulty, pricing and market-wide intent require actual measurements or licensed data. The live DataForSEO option can spend credit. |
| Position tracking and search changes | [Tracker](seo_engine/intel.py) records US or Canadian desktop or mobile observations. Free DuckDuckGo and Bing reports inspect up to ten organic results. | City and map-level tracking, deep Google results, SERP feature histories and large national keyword panels require other coverage. A failed lookup records no position. |
| Domain, keyword and backlink gaps | [Growth reports](dashboard/seo.html) offer Keyword Gap and Link Intersect for up to three competing sites via DataForSEO. [Domain research](seo_engine/domain_research.py) checks specific targets. | The live commercial reports fall outside free mode. Comparing a supplied sample cannot establish all of a competitor's ranking terms or linking domains. |
| Technical and content optimization | [Site Audit](site_auditor/crawler.py), [fix proposals](autopilot/proposals.py) and [content profiles](seo_engine/intel.py) compare measured pages and drafts. | Topic planning, content overlap and historical performance attribution require larger samples, change records and matched outcomes. Word counts alone cannot establish quality. |
| Market traffic, paid search and audience research | [Swipe File](ad_swipe/api.py) stores observed creative. [Growth](dashboard/growth.html) displays locally recorded search observations. | Competitor visits, spend, geographic demand, channel shares and conversion estimates require independently collected panels or authorized analytics. |
| Local listings and reputation | [Outreach](outreach_crm/research.py) checks supplied business details against a public listing. | Map-grid ranking, profile publishing, review monitoring and listings distribution require location-specific observations and permission from each platform. |
| AI share, source analysis and attribution | [Crawler access](autopilot/bot_access.py) evaluates Googlebot, Bingbot and OAI-SearchBot rules against eligible audited URLs. | Prompt universes, sentiment by product, repeated answer capture, funnel attribution and forecasts need observed answers and a defined denominator. Robots permissions cannot establish citations. |
| Enterprise workflows and reporting | [Autopilot](autopilot/engine.py) provides a local plan, jobs, status and run history. The [dashboard](dashboard/app.py) trusts local hosts. | Cross-brand portfolios, tenant isolation, role approval, shared audit trails, service guarantees and a commercial data license require separate infrastructure. |

## Ahrefs

Compare [plans and add-ons](https://ahrefs.com/pricing), [Site Explorer](https://ahrefs.com/site-explorer), [Keywords Explorer](https://ahrefs.com/keywords-explorer), [Content Explorer](https://ahrefs.com/content-explorer) and [Brand Radar](https://ahrefs.com/brand-radar).

| Capability | PureStudio baseline | Remaining gap or dependency |
| --- | --- | --- |
| Backlink and referring-domain index | [Citation graph](autopilot/earned.py) checks known source–target pairs and up to three hops. [Link checks](autopilot/link_watch.py) retain anchor, rel and robots evidence when available. | A local watch list cannot enumerate the web or reconstruct unseen historical links. Proprietary domain and URL ratings require the provider's index. [Open PageRank](seo_engine/authority.py) is a separate score. |
| New, lost, broken and reclaimed links | [Campaigns](autopilot/campaigns.py) snapshot prior domains. [Bulk checks](seo_engine/domain_research.py) inspect known destinations. | The current row can replace an earlier check. A full change log needs a sequence of observations, redirect history and confirmation before treating a failure as a removal. |
| Competing pages and content discovery | [Resource rotation](autopilot/resource_rotation.py) identifies eligible Pure resources. [Referral search](autopilot/referral_search.py) finds potential sources and publishers. | Broad discovery by author, traffic, language, publishing date and link growth depends on an independent content corpus. A ranked candidate remains unverified. |
| Keyword grouping and ranking potential | [On-page optimizer](seo_engine/intel.py) measures readable results and common terms. Saved rank checks support comparisons over time. | Traffic potential, search clicks, difficulty and parent topics based on a large keyword index need separate evidence. An engine-specific top-ten sample has limited coverage. |
| AI mentions and cited competitors | [Daily checks](autopilot/engine.py) include traditional search sampling and a conditional robots check. | Brand Radar's indexed prompts and additional prompt runs are provider products. A local observation can cover only the prompts and answers captured. |
| Team controls, reports and historical exports | [Report CSV](site_auditor/report.py), [placement exports](outreach_crm/placements.py) and local SQLite snapshots cover operator data. | Enterprise account management, SSO, customized data feeds, report distribution and vendor history are separate. Use each export's date, filters and scope. |

## Screaming Frog SEO Spider

Compare [licensed features and limits](https://www.screamingfrog.co.uk/seo-spider/pricing/) and [crawler capabilities](https://www.screamingfrog.co.uk/seo-spider/).

| Capability | PureStudio baseline | Remaining gap or dependency |
| --- | --- | --- |
| Crawl scope and scheduling | [Options](site_auditor/api.py) accept 1–5,000 URLs, depth 0–30 and a same-host sitemap. One manual crawl can run at once. [Autopilot](autopilot/engine.py) has its own smaller crawl budgets. | The licensed Spider's crawl size depends on machine resources. Increasing a field limit alone would leave queue persistence, recovery, disk usage, crawl scope and per-host load unresolved. |
| HTTP, redirects and metadata | [Crawler](site_auditor/crawler.py) reads status, redirects, canonical, robot directives, heading and image fields. [Report](site_auditor/report.py) stores issues, inlinks, sitemap membership and exact text duplicates. | A sitemap-only discovery, a shallow sample and a full internal crawl answer different questions. Treat orphan and duplicate findings as scoped to the observed graph. |
| Rendering, extraction and restricted environments | [Extractor rules](site_auditor/extractors.py) support CSS, XPath and regular expressions, up to ten named rules per audit. Optional Playwright rendering restricts network access. | Authenticated crawls, custom JavaScript programs and unconstrained browser rendering are outside the public crawler. Compare rendered and static results for representative pages before relying on either. |
| Semantics, internationalization and accessibility | [HTML extraction](site_auditor/crawler.py) checks JSON-LD syntax and missing alt attributes. Text hashes identify exact matches. | Syntax checks do not establish rich-result eligibility. Dedicated rules are needed for schema semantics, reciprocal hreflang, accessible interactions, mobile layout, spelling and near-duplicate clusters. |
| Change analysis, reporting and integrations | [Saved reports](site_auditor/report.py) compare selected changes such as new 404s, changed titles and changed canonicals. CSV and individual page detail are available. | Full staging-to-production mapping, analytics joins, field performance, external dashboards, custom crawl segments and data warehouse delivery require additional inputs and engineering. |

## RankerX and GSA Search Engine Ranker

Compare [RankerX features](https://rankerx.com/homepage/features/), [campaign model](https://rankerx.com/homepage/campaigns/), [strategy designer](https://rankerx.com/homepage/strategy-designer/) and [GSA product specification](https://www.gsa-online.de/en/product/search_engine_ranker/).

| Capability | PureStudio baseline | Remaining gap or dependency |
| --- | --- | --- |
| RankerX project diagrams and campaign organization | [Publishing plans](seo_engine/tiered_campaign.py) represent primary articles and dependent summaries. [Growth](dashboard/seo.html) displays their graph and schedules. | Fixed two-level publishing differs from a general drag-and-drop project designer, reusable dependency templates and multi-account project management. |
| RankerX content and destination adapters | [Draft generation](seo_engine/content_generator.py) and [syndication](seo_engine/syndicator.py) cover owned or authorized channels, including WordPress, Blogger and Ghost. | The software does not supply an external inventory of accounts, a publisher network or permission to post. An owned post stays in the owned category. |
| GSA project filters and target discovery | [Domain tools](seo_engine/domain_research.py) check individual sources. [Publisher ranking](autopilot/referral_search.py) selects candidate reading by invitation, teaching material and topic signals. | A short list requires editorial review. Generic public submissions, account creation and automatic placements on unrelated sites are outside this campaign. |
| GSA verification and performance statistics | [Link campaigns](autopilot/campaigns.py) and [publisher records](outreach_crm/api.py) keep candidate sites, placement checks, restrictions and delivery state separate. | Submission volume cannot establish useful coverage. Verify the rendered page, attribution and exact destination before reporting an earned citation. |
| Delivery and indexing | [IndexNow](seo_engine/indexnow.py) and [public page changes](autopilot/page_changes.py) can notify participating engines of eligible changes to the configured site. | Only eligible URLs on the approved host belong in this workflow. Acceptance of a notification leaves search inclusion and rank unknown. |

Google's [link spam policy](https://developers.google.com/search/docs/essentials/spam-policies#link-spam) identifies automated link creation aimed at manipulating rankings as spam. Its [link qualification guidance](https://developers.google.com/search/docs/crawling-indexing/qualify-outbound-links) explains how publishers label paid and user-generated links. Keep purchased placements, automated account networks and fabricated referral chains out of the independent editorial goal.

## FATJOE

Compare [service catalog](https://fatjoe.com/services/), [link building](https://fatjoe.com/link-building/), [blogger outreach](https://fatjoe.com/blogger-outreach/) and [digital PR](https://fatjoe.com/digital-pr/).

| Capability | PureStudio baseline | Remaining gap or dependency |
| --- | --- | --- |
| Managed outreach, editorial relationships and multilingual fulfillment | [Review queue](autopilot/campaigns.py) discovers possible invitations. [CRM](outreach_crm/api.py) holds notes, drafts and stages. | Selecting outlets, localizing original work, securing permission and supplying editorial labor require qualified people. No vendor inventory transfers with this code. |
| Data-led PR, mentions and media coverage | [Private drafts](autopilot/private_drafts.py) and [publication calendar](autopilot/wp_calendar.py) can support the brand's own editorial process. | A publisher decides what it covers. Independent acceptance, original reporting, fact-checking, research permissions and editorial review remain external. |
| Agency reports and fulfillment checks | [Placement exports](outreach_crm/placements.py) produce CSV and HTML from local records. [Evidence](autopilot/earned.py) separately tests actual links. | A branded delivery portal, order billing, replacement commitments, customer support and third-party service levels require a managed operation. A CRM stage alone cannot support a delivery claim. |

## Verify before reporting

1. **Direct links.** In Link campaigns, inspect the exact source and target. Open the public source, verify the visible context, final destination, attribution, restrictions and observation date. The 300-site counter uses current HTML evidence against a baseline. Grouping by domain is a heuristic. Reconcile common parent publishers manually.
2. **Indirect links.** Verify every intermediate URL. Keep links to the owned WordPress site, known directories, sponsored placements, restricted anchors and repeated links on existing domains separate. An inaccessible source remains unresolved.
3. **Outreach.** Apply the [campaign-specific Gmail rules](README.md#mail-consent-and-replies). Keep the local SMTP sequence worker out of this campaign. The Mac's five-minute cadence controls discovery and verification only. It does not change the cap of one invited submission per run or twelve per Toronto day, including manual sends.
4. **AI visibility.** Compare the same prompt and locale over time. Require a dated observed answer for each claim. [Google's AI search guidance](https://developers.google.com/search/docs/fundamentals/ai-optimization-guide) describes eligibility. A permissive robots file, an indexed URL and an actual answer citation are separate observations.
5. **Traffic and outcomes.** A change in rank is a search observation. A visit requires traffic data. An attributed conversion requires a defined event and attribution method. Report unmeasured fields as such. Avoid assigning revenue to a new link solely because the dates are close.

## Maintainer checks

Use a disposable checkout and an isolated home directory as described in [Testing](README.md#testing). Use fixtures for network responses, provider accounts and publication receipts.

| Change area | Tests and acceptance conditions |
| --- | --- |
| SEO Intelligence | `test_intelligence.py`, `test_link_intersect.py`, `test_site_graph.py`, `test_search_gaps.py`, `test_search_console.py`, `test_ai_visibility.py`, `test_content_planner.py`. Verify missing data, bounded imports, consistent denominators and summaries without private rows. Check pairing, disconnection and refusal of unsupported actions separately in the browser. |
| Link verification and discovery | `test_campaigns.py`, `test_earned.py`, `test_link_watch.py`, `test_referral_search.py`. Confirm stable deduplication, visibility checks, no credit for an unavailable parent, cooldown persistence and separation of owned links. |
| Search and optimization | `test_free_search.py`, `test_growth.py`, `test_optimizer.py`, `test_opr_account.py`. Distinguish unavailable, incomplete and measured reports. A free run must never fall back to paid data. |
| Crawling and discovery notifications | `test_audit.py`, `test_crawler_privacy.py`, `test_page_changes.py`, `test_bot_access.py`. Exercise blocked, redirected, duplicate, private and changed pages. A provider receipt cannot count as an indexed page. |
| Publication and outreach | `test_outreach.py`, `test_distribution.py`, `test_publish_indexing.py`, `test_wp_calendar.py`. Check duplicate delivery protection and ensure read-only work cannot publish, schedule messages or change a remote site. |
