
## 2026-08-16 — Thesis change: MP WATCH→BUY (conviction MEDIUM→MEDIUM)
**Believed (prior variant perception):** Market was focused on 2028 magnet scale, but we were waiting for evidence of separated heavy-rare-earth production or a pullback to $42–$45.
**Happened:** Second-quarter 2026 revenue jumped 89% year over year on record neodymium-praseodymium production of 840 metric tons. First commercial gadolinium oxide supply announced. General Motors magnet shipments remained on track for the fourth quarter.
**Lesson (transferable):** When a capital-intensive manufacturing buildout proves its intermediate separation step, the multiple re-rates before finished-magnet production is fully online, because execution risk drops materially.
**Surviving edge / re-upgrade triggers:** Fourth-quarter 2026 magnet shipments are the next catalyst. The thesis breaks if magnet yields or specifications fail customer requirements.

## 2026-08-18 — Insider snapshot backfill implementation

Added `scripts/backfill_insider_snapshots.py`, which reconstructs one as-of-date insider signal for each ticker and open-market Form 4 transaction date. It writes to the dedicated `insider_signal_history` table so the backfill does not invent mandatory valuation scores in `scanner_score_history`. The dashboard API reads this table and retains a fallback to scanner-captured snapshots.

The configured PostgreSQL tunnel at `127.0.0.1:5433` accepted connections to `postgres`, but the configured `invest` database did not exist. The live backfill and dashboard regeneration remain pending until that database is restored or the connection file is corrected.

## 2026-08-19 — Database location clarified

The missing `invest` database was a tunnel-target error, not data loss. `hetzner-db` reaches the Hetzner Partle server, whose PostgreSQL cluster contains `partle` but not `invest`. The investment database is on `y540-ubuntu` at PostgreSQL `localhost:5432`; it is online and contains 422 MB, 109,085 insider transactions, and 120,497 scanner score-history rows as of this check. The correct local tunnel is `ssh -fN -L 5433:localhost:5432 y540-ubuntu`.

Root cause of the wrong diagnosis: the real `hetzner-db` alias was copied from the separate Partle workflow, where it is used to reach Partle's PostgreSQL server. The invest repository already names `y540-ubuntu` as its tunnel alias in `scripts/update_all.py:27` (commit `f5bf756`). The two projects share a machine and port convention, but not the database host.

## 2026-08-19 — Investment dashboard deployment gap

The invest repository's `.github/workflows/ci.yml` contains only a test job. It does not pull code or restart the dashboard on `y540-ubuntu`. The running dashboard server there was started on 2026-08-17 from commit `7e292f3`, while `origin/main` had advanced to `d2e0237`. Partle auto-deploys through its separate `.github/workflows/deploy.yml` and `scripts/ship.sh`; that deployment mechanism is not shared with invest.

## 2026-08-21 — Candidates for deeper insider-signal research

The live dashboard screen ranked TSM, ASGN, SPG, VITL, and GEHC among the strongest current insider-buying signals by cluster score. TSM had the highest cluster score (21), but its net-buy percentage was negative and its valuation models disagreed sharply, so it needs verification rather than automatic promotion. ASGN had a strong all-buy signal but the latest activity was 114 days old. GEHC had eight buys, no sells, and about $6.4 million of dollar conviction, while its valuation models also disagreed; GE HealthCare's Q2 2026 release reported 5.7% revenue growth, 11.1% organic orders growth, a $23.9 billion backlog, reaffirmed 2026 guidance, and a CFO transition. Sources: https://investor.tsmc.com/english/quarterly-results/2026/q2 and https://investor.gehealthcare.com/news-releases/news-release-details/ge-healthcare-reports-second-quarter-2026-financial-results.

## 2026-08-21 — Independent four-company research run

Four workers researched TSM, GEHC, ASGN, and SPG independently. Each wrote only its company folder under `~/vault/finance/notes/companies/{TICKER}/` and saved its ticker-specific `llm_deep_analysis` database row. The coordinator committed the outputs after the workers finished; shared watchlists, task boards, and history were unchanged. The research skill now requires this commit boundary because separate file paths do not make concurrent git-index operations safe.

## 2026-08-21 — Main-push deployment verified

The GitHub Actions deployment job was already present and functional, but the workflow ignored root Markdown-only pushes. It now runs for every push to `main`, passes the expected commit SHA to the remote deploy script, and verifies that y540 checked out that exact revision before regenerating and restarting the dashboard. Commit `d6783f8` deployed successfully; the service health endpoint returned `{"ok":true}`.
## 2026-08-28 — Gemini is suitable for first-pass investment research

Gemini 3.1 Pro is good enough for broad first-pass company and industry research when the prompt requires source links, explicit assumptions, and a provenance block. Do not use a single Gemini report as the investment decision. The preferred workflow is Gemini high-thinking for coverage, Gemini low-thinking for an independent second pass, and GPT Luna high-reasoning to rebuild and verify the valuation from source figures. Reject any target that has no traceable calculation.

## 2026-09-01 — The dashboard's LLM order is an opportunity score, not a quality rank

The live dashboard placed VST fifteenth because `llm_risk_adjusted_score` correctly ranks buying opportunities using verdict, whether the current price is at or below the research entry, expected value divided by bear-case loss, and conviction. The displayed 19/25 company-quality score is supporting research rather than the object being ranked. VST scored 150.9208 at $137.37; DECK immediately above it scored 150.9405, so they were effectively tied. Research freshness remains a separate limitation because several rows combine old LLM conclusions with newly refreshed prices.

The portfolio recommendation that preceded this check did not use that opportunity order. It selected VST from the power thesis and its entry band without comparing the higher-ranked names. A first pass excluded several higher rows because of stale or contradictory research, existing exposure, or triggered thesis breaks, but DECK, TSM, and KER.PA remained credible higher-ranked alternatives. The VST order was therefore withdrawn pending a proper portfolio comparison.

## 2026-09-01 — Portfolio-aware comparison of the PTON proceeds

Fresh fundamental reviews reduced TSM from BUY to WATCH at $415.32, with 11% expected value before a Taiwan tail-risk allowance, and KER.PA from BUY to WATCH at €247.10, with 6% expected value. DECK remained BUY at $87.08 after rebuilding its earnings valuation, with 24% expected value and a 33% bear-case loss. VST's 2026-08-15 fundamental targets remained supported by the 2026-08-07 results; rebasing its $220/$180/$112 scenarios from $148.13 to $137.37 raised expected value from 17% to about 26% and reduced the modeled bear loss to about 18%. VST therefore ranked first and DECK second in the personal risk-adjusted selection, not in the independent dashboard order. The personal allocation pairs six VST shares with five VWCE shares, using the global fund to start correcting the portfolio's lack of a broad equity core.

This comparison exposed a dashboard consistency bug: its latest price changes while the stored scenario returns and expected value remain anchored to the research-date price. The displayed LLM order is therefore independent research output, but it is not a fully current ranking until the scenarios are rebased or the entire snapshot is frozen consistently.

## 2026-09-02 — Policy rhetoric is not a valuation input without signed economics

The MP and USAR comparison showed that a presidential industry endorsement can confirm policy direction without changing company cash flows. Both shares declined after the 2026-07-15 magnet remark and rallied around later financing and operating evidence. Future policy monitoring must identify the recipient, amount, binding terms, milestones, shareholder consideration, and per-share cash-flow effect before changing a company valuation.

## 2026-09-04 — Hetzner access to the y540 investment database

The investment PostgreSQL database remains private on y540 at `127.0.0.1:5432`. The enabled y540 user service `invest-y540-db-reverse-tunnel.service` now maintains an `autossh` reverse tunnel to Hetzner at `127.0.0.1:15432`; y540 user lingering is enabled, so the service does not depend on an interactive login. Hetzner stores the connection URL once in `/home/rubenayla/.invest_db_url`, owned by `rubenayla` with mode `600`. The URL was copied through SSH and was not committed or printed.

The Hetzner checkout successfully used `invest.data.db.get_connection()` through that tunnel and returned database `invest` and role `invest`. The role has read access to `assets` and read, insert, and update access to `valuation_results`, which covers the research skill's database reads and `llm_deep_analysis` saves. PostgreSQL on Hetzner port `5432` is the separate Partle service and remains unchanged.

Hetzner does not hold a copy of the investment database. Its invest checkout retains code, models, and the Python environment; only small stock-cache JSON files remain under `data/`. Disk cleanup removed three stale investment transfer archives from `/tmp`, the regenerable uv cache, and nine unused Codex releases after confirming that all running Codex processes used release `0.153.2`. Free space increased from 16 MB to 3.4 GB, with root usage falling from 100% to 91%. The removed Codex releases and uv cache can be downloaded again; the stale transfer archives can be recreated from the y540 source database and backups.

Database configuration is resolved centrally by `src/invest/data/db.py`: a process-level `DB_URL` override takes precedence over the per-host `~/.invest_db_url`. Runtime scripts import this helper; documentation and tests may still name `DB_URL` without defining another source of truth.

## 2026-09-07 — Rare-earth research needs stage-labelled valuations

A 20-company Western rare-earth and permanent-magnet screen showed that one opportunity ranking cannot treat whole-company earnings values, ownership-adjusted project values and capital-cost proxies as interchangeable upside estimates. Each saved verdict now identifies the valuation type in its company note, uses a frozen 2026-09-04 price and distinguishes commercial output from pilot results and target capacity. No company met its stated entry price at that close; Neo Performance Materials and Arafura were recorded as WATCH until C$28–30 and at or below A$0.18 respectively. The database contains 20 refreshed `llm_deep_analysis` rows; each stored fair value and expected return uses the exact probability-weighted scenario value rather than a return rounded to a whole percentage point. The source notes and synthesis live in the private vault under `finance/notes/companies/` and `finance/notes/theses/us-rare-earth-magnets.md`.

Two candidate tickers were no longer investable: Australian Strategic Materials was delisted after Energy Fuels acquired it, and Proterial was taken private in 2023. TDK and Rainbow Rare Earths restored the universe to 20 distinct listed securities. Duplicate replacement work on Energy Fuels and Neo was consolidated rather than counted as separate companies.

## 2026-09-07 — Rare-earth audit and Trump-event study

The follow-up audit replaced six weaker physical-chain constituents with Solvay, Lindian Resources, NioCorp, Pensana, Namibia Critical Metals and REalloys. A formula-level rebuild corrected material optimism in the first pass: MP Materials is PASS with US$12.51 weighted value, USA Rare Earth is PASS with US$8.66, Neo Performance Materials is WATCH with C$15.78 and Arafura Rare Earths is WATCH with A$0.34. No company in the revised 20-name universe is a current BUY.

The 39-event Trump study separated rhetoric, effective presidential action and named binding company economics. Rhetoric's one-day direction-adjusted hit rate was 70%, but the first executable open-to-close hit rate was 42.9% and the 20-day median excess return was −1.89 percentage points. The 2026-07-15 “do magnets” line occurred after the market close, so MP's and USAR's same-day declines preceded it. Political messages are now treated as research leads; valuation changes require enforceable price, volume, funding, ownership, procurement, permit or trade terms.

## 2026-09-15 — Scheduled-job monitor found a site method mismatch

At 03:07 CEST on y540, the 02:30 politician-data job completed with exit 0 and inserted 3 trades; the 04:00 backup and 05:00 update were still pending as expected. The database was reachable at localhost:5432, the latest backup was a 55M dump from 2026-09-14, the latest completed update exited 0 at 06:52, and the dashboard and cloudflared services were active. The public GET returned 200, but `POST /` returned 405 with `Allow: HEAD, GET`, not the required 401. The open follow-up is recorded in `tasks.md`.

## 2026-09-16 — Scheduled-job monitor found the same site method mismatch

At 03:08 CEST on y540, the 02:30 politician-data job logged a successful run with 3 documents processed, 8 trades parsed, 6 inserted, and 0 errors. The 04:00 backup and 05:00 update were still pending as expected. The latest completed update logged exit 0 at 06:57 on 2026-09-15; its database writes reached `current_stock_data` at 05:47, `valuation_results` at 06:57, and `scanner_score_history` at 2026-09-15. The latest backup was 57.6 MB from 2026-09-15, and the daily dumps increased in size across the previous eight runs. The database resolved to `localhost:5432/invest`, both services were active, GET returned 200, and POST returned 405 instead of the required 401. The follow-up remains in `tasks.md`.

## 2026-09-17 — Scheduled-job monitor found the same site method mismatch

At 03:08 CEST on y540, the 02:30 politician-data job logged a successful run with 2 documents processed, 3 trades parsed, 1 inserted, and 0 errors. The 04:00 backup and 05:00 update were still pending as expected. The database resolved to `localhost:5432/invest`; today's politician fetch log had 2 rows, and the latest completed update had written 16,104 valuation rows and 1,934 scanner rows on 2026-09-16. The latest backup was 57.7 MB from 2026-09-16, with dump sizes increasing across the preceding eight runs, and both services were active. GET returned 200, but POST returned 405 with `Allow: GET, HEAD`, not the required 401. The follow-up remains in `tasks.md`.
## 2026-09-18 — Scheduled-job monitor found the same site method mismatch

At 03:08 CEST on y540, the 02:30 politician-data job completed successfully and found no new PTRs. The 04:00 backup and 05:00 update were still pending as expected. The investment database resolved to `localhost:5432/invest`; the latest completed update exited 0 on 2026-09-17 and wrote 1,809 current-stock rows, 16,105 valuation rows, and 1,934 scanner rows. Backups through 2026-09-17 were present at 55–56 MB and increased in size across the recent runs. Both services were active. GET returned 200, but POST returned 405 with `Allow: HEAD, GET`, not the required 401. The follow-up remains in `tasks.md`.

## 2026-09-19 — Scheduled-job monitor found the same site method mismatch

At 03:08 CEST on y540, the 02:30 politician-data job completed with 2 documents processed, 10 trades parsed, 2 inserted, and 0 errors. The 04:00 backup and 05:00 update were still pending as expected. The investment database resolved to `localhost:5432/invest`; the latest completed update exited 0 on 2026-09-18 and wrote 1,809 current-stock rows, 16,104 valuation rows, and 1,934 scanner rows. The latest backup was 57.8 MB from 2026-09-18, and daily dump sizes increased from 57.4 MB to 57.8 MB across the recent runs. Both services were active. GET returned 200, but POST returned 405 with `Allow: HEAD, GET`, not the required 401. The follow-up remains in `tasks.md`.

## 2026-09-20 — Scheduled-job monitor found the same site method mismatch

At 03:08 CEST on y540, the 02:30 politician-data job completed with no new PTRs and no logged errors. The 04:00 backup and 05:00 update were still pending as expected. The database resolved to `localhost:5432/invest`; the latest completed update exited 0 on 2026-09-19, with 1,934 current-stock rows, 16,375 valuation rows, and 178,497 scanner-history rows. The latest backup was 57.8 MB from 2026-09-19, and the preceding eight dumps increased from 57.5 MB to 57.8 MB. Both services were active. GET returned 200, but POST returned 405 with `Allow: GET, HEAD`, not the required 401. The existing follow-up remains in `tasks.md`.

## 2026-09-21 — Scheduled-job monitor found the same site method mismatch

At 03:08 CEST on y540, the 02:30 politician-data job completed with no new PTRs and no logged errors. The 04:00 backup and 05:00 update were still pending as expected. The database resolved to `localhost:5432/invest`; the latest completed update exited 0 on 2026-09-20 and left 1,934 current-stock rows, 16,375 valuation rows, and 180,431 scanner-history rows. The latest backup was 57.9 MB from 2026-09-20, and recent dumps increased from 55 MB to 56 MB before reaching 57.9 MB. Both services were active. GET returned 200, but POST returned 405 with `Allow: HEAD, GET`, not the required 401. The existing follow-up remains in `tasks.md`.

## 2026-09-22 — Scheduled-job monitor found the same site method mismatch

At 03:08 CEST on y540, the 02:30 politician-data job completed with exit 0: 1 document processed, 2 trades parsed, and 2 inserted. The 04:00 backup and 05:00 update were still pending as expected. The investment database resolved to `localhost:5432/invest`; the latest completed update exited 0 on 2026-09-21 and left 1,934 current-stock rows, 16,375 valuation rows, and 182,365 scanner-history rows. The latest backup was 56 MB from 2026-09-21, and recent dumps were present and non-trivial through that date. Both services were active. GET returned 200, but POST returned 405, not the required 401. The existing follow-up remains in `tasks.md`.

## 2026-09-23 — Scheduled-job monitor found the same site method mismatch

At 03:08 CEST on y540, cron invoked the 02:30 politician-data job; its log completed with 1 document processed, 0 trades parsed, 0 inserted, and 0 errors. The 04:00 backup and 05:00 update were still pending as expected. The investment database resolved to `localhost:5432/invest`; the latest completed update exited 0 on 2026-09-22 and left 1,934 current-stock rows, 16,375 valuation rows, and 184,299 scanner-history rows. The latest backup was 56 MB from 2026-09-22, with recent dumps present and non-trivial. Both services were active. GET returned 200, but POST returned 405 instead of the required 401. The existing follow-up remains in `tasks.md`.

## 2026-09-24 — Scheduled-job monitor found the same site method mismatch

At 03:08 CEST on y540, the 02:30 politician-data job completed with exit 0: 3 documents processed, 4 trades parsed, 4 inserted, and 0 errors. The 04:00 backup and 05:00 update were still pending as expected. The investment database resolved to `localhost:5432/invest`; the latest completed update exited 0 on 2026-09-23 and wrote 1,809 current-stock rows, 16,110 valuation rows, and 1,934 scanner-history rows that day. The latest backup was 58.1 MB from 2026-09-23, and the preceding dumps increased from 57.7 MB to 58.1 MB. Both services were active. GET returned 200, but POST returned 405 instead of the required 401. The existing follow-up remains in `tasks.md`.

## 2026-09-26 — Visual briefs added to company research

The `research-company` skill now pairs each newly written or materially refreshed company thesis with a self-contained HTML visual report. The report consolidates dates and sources at the top, separates balance-sheet, revenue-and-profit, cash-flow and margin histories, and links brief risks and opportunities to their supporting detail. Existing theses are not batch-rendered because their underlying figures may be stale.

## 2026-09-26 — Skip dashboard deployment for non-runtime changes

A push containing only research-skill documentation ran the dashboard deployment job even though no application files had changed. The tests passed, but the Cloudflare SSH endpoint returned error 1033 before the remote deployment script ran. The CI workflow now checks the pushed file range and skips Cloudflare setup and deployment for changes outside the application, dashboard, models, infrastructure, scripts and runtime dependencies. The Y540 tunnel was unavailable from both its public endpoint and the documented LAN address during this check; application deployments remain dependent on restoring that host's connectivity.

## 2026-09-28 — Dashboard access boundary

The live dashboard server has no application authentication. Its unauthenticated routes return the complete live research universe, model outputs, insider history and company notes, and permit starting or cancelling data refreshes plus creating or deleting price alarms. The service defaults to binding on all IPv6 interfaces. The production hostname returned Cloudflare error 1033 during this check, so it was unavailable rather than safely protected.

The dashboard should remain a private authenticated service: bind it to loopback and enforce identity-aware proxy authentication before the tunnel forwards traffic. If a public site becomes useful, publish a separate deliberately limited static export, with no personal or proprietary research and no endpoints that change state.

## 2026-09-29 — Scheduled-job monitor blocked by y540 transport

The live health check could not reach y540: `ssh y540-ubuntu` failed in the configured Cloudflare SSH proxy with `websocket: bad handshake`. Because the host was unreachable, the three cron logs, PostgreSQL row counts, backup freshness, and both service states were unverified. The public site also returned HTTP 530 for both GET and POST, so the expected 200/401 access boundary could not be checked. The required notification was sent with the SSH, log, database, service, and curl commands to rerun after the proxy recovers.

## 2026-09-29 — Scheduled-job monitor found all three invest jobs stale

At 09:54 CEST on y540, the cron service was active and enabled and the user crontab still contained the 02:30 politician fetch, 04:00 backup, and 05:00 update entries, but no invest job had produced an artifact since 2026-09-24. The latest politician fetch at 02:30 logged 3 documents, 4 trades inserted, and 0 errors; the latest backup at 04:00 produced `backup_20260924_040001.sql.gz` at 56 MB; and the latest update log ended at 06:56 with exit 0. Database writes stopped on 2026-09-24 (`current_stock_data` at 05:47, `valuation_results` at 06:56, `scanner_score_history` on 2026-09-24). The database still resolved to `localhost:5432/invest`, `invest-dashboard` and `cloudflared` were active, GET returned 200, and POST returned 405 instead of the required 401. The live follow-up is in `tasks.md`.

## 2026-09-30 — Scheduled-job monitor confirmed missing backup and update invocations

At 03:08 CEST on y540, cron was active and enabled and the 02:30 politician fetch ran successfully with 3 documents, 80 trades parsed, 42 inserted, and 0 errors. The 04:00 backup and 05:00 update entries have not appeared in the cron journal since 2026-09-24; `backup.log` and dump files also stop at 2026-09-24, and the last `invest-cron` log ended at 06:56 with exit 0. The database connection resolved to `localhost:5432/invest`. `current_stock_data` and `valuation_results` had 2026-09-29 timestamps, but `scanner_score_history` remained dated 2026-09-24, so the later writes do not verify the scheduled update job. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The notification was sent with the cron-journal and exact-job commands to confirm after the invocation problem is fixed.
## 2026-09-30 — Scheduled-job monitor found a failed update and stale database

At 05:24 CEST on y540, the 02:30 politician-data job completed with 3 documents processed, 80 trades parsed, 42 inserted, and 0 errors. The 04:00 backup completed with `backup_20260930_040001.sql.gz` at 56M; its database URL resolved to `localhost:5432`. The 05:00 update started but failed immediately while flushing the pending LLM-verdict queue: `save_llm_verdict.py` raised `JSONDecodeError` on a queue line. `invest_cron.sh` then wrote `exit 0` because it does not propagate the child process status, so the log footer is misleading. The database confirmed no current update writes: `valuation_results` stopped at 2026-09-29, `scanner_score_history` at 2026-09-24, and `current_stock_data` remained at 1,934 rows. `invest-dashboard` and `cloudflared` were active. The public GET returned 200, while POST returned 405 instead of the required 401; the existing authentication follow-up remains open in `tasks.md`.
## 2026-10-01 — Scheduled-job monitor found update and network failures

At 03:07 CEST on y540, cron was active and enabled and invoked the 02:30 politician fetch, but the fetch logged a DNS resolution error and produced no new data. The 04:00 backup and 05:00 update for the current night were still pending as expected; the previous backup ran on 2026-09-30 and produced a 56 MB dump. The previous update ran on 2026-09-30 but failed while parsing an invalid JSON line in the pending LLM verdict queue; its wrapper nevertheless recorded exit 0. Database writes remained at `current_stock_data` and `valuation_results` on 2026-09-29 and `scanner_score_history` on 2026-09-24. PostgreSQL resolved to `localhost:5432`, both services were active, GET returned 200, and POST returned 405 instead of the required 401. The notification was sent with commands to inspect the malformed queue, fix exit-status propagation, and rerun the update after repair.

## 2026-10-01 — Scheduled-job monitor found the update still failing

At 05:31 CEST on y540, the 02:30 politician fetch was invoked but logged `Temporary failure in name resolution` while fetching the 2026 index, then reported no new PTRs; the log does not expose a reliable process exit status. The 04:00 backup completed successfully, resolved `DB_URL` to `localhost:5432`, and produced `backup_20261001_040001.sql.gz` at 58,206,316 bytes, up slightly from 58,206,268 bytes on 2026-09-30. The 05:00 update raised `JSONDecodeError` while flushing the pending LLM-verdict queue and ended with the known misleading `exit 0` footer. `current_stock_data` remained at 1,934 rows with its latest write on 2026-09-29; `scanner_score_history` remained at 188,167 rows with its latest write on 2026-09-24. `valuation_results` had only two rows on 2026-10-01, not a full update. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The queue/status repair, politician-fetch error handling, and authentication follow-ups remain open in `tasks.md`.

## 2026-10-02 — Scheduled-job monitor found the update still failing

At 03:07 CEST on y540, the 02:30 politician-data job completed with 1 document processed, 0 trades parsed, 0 inserted, and 0 errors. The 04:00 backup and 05:00 update were still pending for the current night. The latest completed backup was `backup_20261001_040001.sql.gz` at 56M; recent dumps changed from 58,206,268 to 58,206,316 bytes. The previous update on 2026-10-01 still failed on the malformed pending LLM-verdict JSON queue and its wrapper still recorded exit 0. PostgreSQL resolved to `localhost:5432/invest`; `current_stock_data` stopped at 2026-09-29, `scanner_score_history` at 2026-09-24, and `valuation_results` had a 2026-10-01 timestamp that does not prove the scheduled update completed because the failure occurred before its main stages. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The notification was sent with commands to inspect the queue, repair exit-status propagation, and rerun the update after repair.

At 05:24 CEST on y540, the 02:30 politician fetch ran and logged 1 document processed, 0 trades parsed, 0 inserted, and 0 errors; its cron pipeline still provides no reliable child exit status. The 04:00 backup completed and produced `backup_20261002_040002.sql.gz` at 58,206,331 bytes, after 58,206,268 bytes on 2026-09-30 and 58,206,316 bytes on 2026-10-01. The 05:00 update failed immediately in `save_llm_verdict.py --flush-queue` with `JSONDecodeError`; `invest_cron.sh` again recorded the misleading `exit 0`. The database resolved to `localhost:5432/invest`; `current_stock_data` remained at 1,934 rows with its latest write on 2026-09-29, `scanner_score_history` remained at 188,167 rows dated 2026-09-24, and `valuation_results` had only two rows dated 2026-10-01. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The malformed queue, wrapper exit-status handling, politician-fetch status handling, and authentication follow-ups remain open in `tasks.md`.
## 2026-10-03 — Scheduled-job monitor confirmed backup success and update failure

At 05:23 CEST on y540, the 02:30 politician-data job completed with 1 document processed, 7 trades parsed, 2 inserted, and 0 errors. The 04:00 backup completed successfully, resolved PostgreSQL to `localhost:5432`, and produced `backup_20261003_040001.sql.gz` at 58,206,405 bytes; the preceding three dumps increased from 58,206,268 to 58,206,316 to 58,206,331 bytes. The 05:00 update failed immediately while flushing the pending LLM-verdict queue with `JSONDecodeError`; `invest_cron.sh` again recorded the misleading `exit 0`. `current_stock_data` remained at 1,934 rows with its latest write on 2026-09-29, `scanner_score_history` remained at 188,167 rows dated 2026-09-24, and `valuation_results` had 16,375 rows with a 2026-10-03 timestamp but no evidence of a complete scheduled update because the failure occurred before the main stages. Both services were active. The public GET returned 200, while POST returned 405 instead of the required 401. The malformed queue, wrapper exit-status handling, politician-fetch status handling, and authentication follow-ups remain open in `tasks.md`.

## 2026-10-04 — Scheduled-job monitor confirmed Sunday update failure

At 05:24 CEST on y540, the 02:30 politician-data job completed with no new PTRs and no errors. The 04:00 backup completed successfully and produced `backup_20261004_040002.sql.gz` at 56M; the recent daily dumps changed from 58,206,331 bytes on 2026-10-02 to 58,206,405 bytes on 2026-10-03 and a current 56M dump. The Sunday 05:00 full update failed immediately in `save_llm_verdict.py --flush-queue` with `JSONDecodeError`, while `invest_cron.sh` again recorded the misleading `exit 0`. The database resolved to `localhost:5432/invest`; `current_stock_data` remained at 1,934 rows with latest `last_updated` on 2026-09-29, `valuation_results` had 16,375 rows with latest `timestamp` on 2026-10-03, and `scanner_score_history` remained at 188,167 rows dated 2026-09-24. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The required notification was sent; the malformed queue, wrapper exit-status handling, and authentication follow-ups remain open in `tasks.md`.
## 2026-10-05 — Scheduled-job monitor found the update still failing

At 05:24 CEST on y540, the 02:30 politician-data job ran and logged no new PTRs without fetch errors. The 04:00 backup completed and produced `backup_20261005_040001.sql.gz` at 58,206,437 bytes; the database URL resolved to `localhost:5432`. The 05:00 lite update failed immediately while flushing the pending LLM-verdict queue with `JSONDecodeError`; `invest_cron.sh` again recorded the misleading `exit 0`. `current_stock_data` remained at 1,934 rows with latest `last_updated` on 2026-09-29, `scanner_score_history` remained at 188,167 rows dated 2026-09-24, and `valuation_results` had 16,375 rows with a 2026-10-05 timestamp that does not prove the scheduled update completed. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The required notification was sent with the queue-flush and rerun commands; the owner must repair the queue and wrapper before the next update can succeed.

## 2026-10-08 — Scheduled-job monitor found the update still failing

At 05:24 CEST on y540, the 02:30 politician-data job completed with 4 documents processed, 0 trades parsed, 0 inserted, and 0 errors. The 04:00 backup completed successfully, resolved PostgreSQL to `localhost:5432`, and produced `backup_20261008_040001.sql.gz` at 56M; the recent daily dumps are all present and remain about 56M. The 05:00 lite update failed immediately while flushing the pending LLM-verdict queue with `JSONDecodeError`, while `invest_cron.sh` again recorded the misleading `exit 0`. `current_stock_data` remained at 1,934 rows with latest `fetch_timestamp` on 2026-09-29, `scanner_score_history` remained at 188,167 rows dated 2026-09-24, and `valuation_results` had a 2026-10-07 timestamp that does not prove the scheduled update completed. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The required notification was sent; the malformed queue, wrapper exit-status handling, and authentication follow-ups remain open in `tasks.md`.

## 2026-10-13 — Scheduled-job monitor confirmed update failure

At 06:01 CEST on y540, the 02:30 politician fetch ran and logged no new PTRs. The 04:00 backup completed successfully with `DB_URL` resolving to `localhost:5432` and produced `backup_20261013_040001.sql.gz` at 58,206,917 bytes; recent daily dumps increased slightly from 58,206,808 to 58,206,917 bytes. The 05:00 lite update failed immediately in `save_llm_verdict.py --flush-queue` with `JSONDecodeError`, while `/home/rubenayla/invest_cron.sh` still recorded the misleading `exit 0`. `current_stock_data` remained at 1,934 rows with its latest write on 2026-09-29, `scanner_score_history` remained at 188,167 rows dated 2026-09-24, and `valuation_results` had only 16,376 rows with a 03:13 timestamp, not evidence of a complete update. PostgreSQL was reachable on localhost:5432; `invest-dashboard` and `cloudflared` were active. GET returned 200, while POST returned 405 instead of the required 401. The existing queue, wrapper-status, and authentication follow-ups remain open in `tasks.md`.

## 2026-10-09 — Scheduled-job monitor found the update still failing

At 05:24 CEST on y540, the 02:30 politician-data job completed with 2 documents processed, 39 trades parsed, 9 inserted, and 0 errors. The 04:00 backup completed successfully, resolved PostgreSQL to `localhost:5432`, and produced `backup_20261009_040001.sql.gz` at 56M. The 05:00 lite update failed in `save_llm_verdict.py --flush-queue` with `JSONDecodeError`; `invest_cron.sh` again recorded the misleading `exit 0`. `current_stock_data` remained at 1,934 rows with latest `fetch_timestamp` on 2026-09-29, `scanner_score_history` remained at 188,167 rows dated 2026-09-24, and only 3 `valuation_results` rows were written in the last two days, so the update did not complete. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The required notification was sent; the malformed queue, wrapper exit-status, and authentication follow-ups remain open in `tasks.md`.

## 2026-10-10 — Retired unused Grafana infrastructure

Removed the five tracked files under `infra/grafana/`: the SQLite-based Compose setup, its instructions and datasource/dashboard provisioning. Rubén no longer uses Grafana and authorized removal. Removed the obsolete infrastructure entries from the root README and organization reference. The current PostgreSQL analysis pipeline and HTML dashboard do not reference Grafana. Verified no remaining tracked Grafana references outside this historical entry. No application code or database files were changed.

## 2026-10-14 — Scheduled-job monitor confirmed the update remains broken

At 05:24 CEST on y540, the 02:30 politician fetch completed with 3 documents processed, 66 trades parsed, 17 inserted, and 0 errors. The 04:00 backup resolved the database to `localhost:5432`, completed, transferred successfully, and produced `backup_20261014_040001.sql.gz` at 58,207,361 bytes; the preceding daily dumps were all about 58.2 million bytes and changed slightly. The 05:00 lite update failed immediately in `save_llm_verdict.py --flush-queue` with `JSONDecodeError`; `invest_cron.sh` still recorded the misleading `exit 0`. `current_stock_data` and `price_history` had zero rows updated in the last two days, confirming that the update did not write fresh data; `valuation_results` had one recent row, not a complete update. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The required notification was sent; the malformed queue, wrapper exit-status, and authentication follow-ups remain open in `tasks.md`.

## 2026-10-15 — Scheduled-job monitor confirmed update failure and stale writes

At 05:23 CEST on y540, the 02:30 politician fetch completed with 2 documents, 17 trades parsed, 13 inserted, and 0 errors. The 04:00 backup resolved PostgreSQL to `localhost:5432`, completed, transferred successfully, and produced `backup_20261015_040001.sql.gz` at 58,208,463 bytes; the previous seven daily dumps were present and changed slightly over time. The 05:00 lite update failed immediately in `save_llm_verdict.py --flush-queue` with `JSONDecodeError`; the six-line queue begins with a Git merge-conflict marker, and `invest_cron.sh` again recorded the misleading `exit 0`. PostgreSQL was reachable on `localhost:5432`; `current_stock_data` had 1,934 rows with one row timestamped today, `valuation_results` had one row timestamped today, but `price_history` had no rows dated 2026-10-14 or 2026-10-15 and `scanner_score_history` remained at 188,167 rows dated 2026-09-24, so the scheduled update did not complete. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The malformed queue, wrapper-status, and authentication follow-ups remain open in `tasks.md`.

## 2026-10-16 — Scheduled-job monitor confirmed update failure and stale writes

At 05:23 CEST on y540, the 02:30 politician fetch completed with 4 documents, 3 trades parsed, 2 inserted, and 0 errors. The 04:00 backup resolved the database to `localhost:5432`, completed, transferred successfully, and produced `backup_20261016_040001.sql.gz` at 56M; eight recent daily dumps were present at about 56M. The 05:00 lite update failed immediately in `save_llm_verdict.py --flush-queue` with `JSONDecodeError`; the queue still begins with a Git merge-conflict marker, and `invest_cron.sh` again recorded the misleading `exit 0`. PostgreSQL was reachable; `current_stock_data` had 1,934 rows with latest `last_updated` on 2026-10-15, while `fundamental_history` and `price_history` both had latest dates of 2026-06-30, so the scheduled update did not complete. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The malformed queue, wrapper-status, and authentication follow-ups remain open in `tasks.md`.

## 2026-10-22 — Scheduled-job monitor blocked by y540 transport

At 07:33 CEST, the configured SSH path to y540 (`y540-ubuntu` through the Cloudflare SSH proxy) failed with `websocket: bad handshake`. A direct SSH attempt to `ssh.rubenayla.xyz:22` failed with `No route to host`. Consequently, the three cron logs, exit statuses, backup freshness, PostgreSQL row growth, and both service states were unverified. From the Mac, `https://invest.rubenayla.xyz/` returned HTTP 530 for both GET and POST, so the expected 200/401 access boundary was also unavailable. The required notification was sent with the exact SSH, log, database, service, and curl checks to rerun after y540 connectivity is restored.

## 2026-10-25 — Scheduled-job monitor blocked by y540 transport

The configured `y540-ubuntu` SSH route failed before any remote command ran with `websocket: bad handshake`. From the Mac, `https://invest.rubenayla.xyz/` returned HTTP 530 for both GET and POST. Therefore the three cron logs and exit statuses, backup freshness, PostgreSQL row growth, and `invest-dashboard` and `cloudflared` service states were unverified. The required notification was sent with the transport failure and the SSH and curl checks to rerun after connectivity is restored.

## 2026-10-29 — Scheduled-job monitor confirmed the update still failing

At 11:36 CEST on y540, the 02:30 politician fetch completed with exit 0: 5 documents processed, 30 trades parsed, 20 inserted, and 0 errors. The 04:00 backup completed and produced `backup_20261029_040002.sql.gz` at 56M; the database URL resolved to `localhost:5432/invest`. The 05:00 lite update failed in `save_llm_verdict.py --flush-queue` with `JSONDecodeError`, while `/home/rubenayla/invest-cron-20261029.log` ended with the misleading `exit 0`. `current_stock_data` had 1,934 rows with writes at 03:12, and `valuation_results` had 16,381 rows with a 03:14 timestamp, but `price_history` remained dated 2026-06-30 and `scanner_score_history` remained dated 2026-09-24, so the update did not complete. Both services were active. GET returned 200, while POST returned 405 instead of the required 401. The required notification was sent; the malformed queue, wrapper-status, and authentication follow-ups remain open in `tasks.md`.

## 2026-11-02 — Scheduled-job monitor blocked by y540 transport

At 12:54 CET, the configured `y540-ubuntu` SSH route failed before any remote command ran with `websocket: bad handshake`. The public site returned HTTP 530 for both GET and POST, so the three cron logs and exit statuses, backup freshness, PostgreSQL row growth, and `invest-dashboard` and `cloudflared` service states were unverified. The required notification was sent with the SSH, log, database, service, and curl checks to rerun after y540 and Cloudflare connectivity recover.

## 2026-12-25 — Classic models used the oldest fiscal year and mixed currencies

PostgreSQL JSONB does not keep key order, so stored statements came back oldest year first, while the models (and live yfinance data) assume newest first. `dcf`, `dcf_enhanced`, `multi_stage_dcf`, `growth_dcf`, `rim` and the cash-flow part of `simple_ratios` therefore valued companies on figures from about 2022. `StockDataReader` now restores newest-first order. The revenue growth rate had the opposite assumption, so it was inverted for live data; it now uses the same order.

Fair values were also in USD while prices were in the trading currency: all 31 yen and 22 London listings showed upside below -90%. For ADRs, `trailingEps` and `bookValue` were converted although yfinance already gives them in the trading currency. `express_in_price_currency` corrects both when the data is loaded, so stored rows keep their units. Classic-model rows saved before this fix are unreliable until re-run.

Still open: ADRs whose Yahoo per-share figures refer to ordinary shares (for example TSM revenue per share) remain wrong in `simple_ratios`.

## 2026-12-26 — Models looked for cash-flow labels Yahoo no longer uses

Yahoo's rows are now "Capital Expenditure" and "Operating Cash Flow", but several models only looked for "Capital Expenditures" and "Total Cash From Operating Activities". `growth_dcf` therefore skipped its historical spending estimate and overstated fair values: in a 50-stock sample, 11 of the 23 stocks it valued fell after the fix, by 1% to 45%. The registry and ensemble selectors never saw positive cash flow, so they never picked a DCF model. `dcf`, `dcf_enhanced` and `multi_stage_dcf` values did not change, because they already fell back to Yahoo's free cash flow or used the current labels.

`standard_dcf` and `dividend_aware_dcf` also added capital spending back instead of subtracting it when Yahoo gave no free cash flow row, because Yahoo reports the spending as a negative number. Labels now live in `src/invest/data/statement_labels.py`. `growth_dcf` rows saved before this fix may be too high.

## 2026-12-26 — Follow-up: mixed fiscal years, and tests writing to the live database

The label fix above (commit `7043a19`) made the basic DCF combine the newest operating cash flow with the newest *reported* capital spending. Yahoo often omits the latter for the latest year, so about 25 stocks were valued on two different years. A 50-stock sample missed it; comparing all 1,722 stored results caught it. The DCF now uses Yahoo's free cash flow first and otherwise derives it within one year, and `growth_dcf` matches spending to revenue by year. **Lesson:** compare the full universe in a dry run before storing.

Running the test suite had also been writing fixtures to whichever database `~/.invest_db_url` named: fake AAPL and GOOGL prices without statements, plus rows in `assets` and `fundamental_history`. `tests/conftest.py` now refuses every connection unless `TEST_DB_URL` names a disposable database. A fetch that returns empty statements no longer overwrites stored ones.

## 2026-12-27 — Insider, 13D/13G, 13F and House trade pipelines repaired

The four signal tables were empty after a database rebuild that only ran `--lite-fetch`, and the full fetchers would mostly have stored wrong or missing data:

- **13D/13G:** SEC renamed the forms from "SC 13D" to "SCHEDULE 13D" in December 2024 and moved them to structured XML, so nothing newer was found. Filings a bank made about *other* companies were attributed to the bank. The signal counted amendments as extra holders and kept holders who had sold out.
- **Form 4:** only the latest 20 filings per company were read. The unique key dropped the sale in an exercise-and-sell of equal size, and all rows for a second share class (GOOG/GOOGL). Purchases a company made in another company counted as its own insider buying. History now comes from SEC's quarterly data sets, and later runs only fetch new filings.
- **13F:** two of six fund identifiers were wrong, most holdings tables were missed because filers choose the file name, there was no CUSIP-to-ticker map, values were 1000 times too high for filings since 2023, and put options counted as shares held. Amendments are now applied.
- **House trades:** the parser could combine one row's ticker with the next row's date or type. Failed downloads were recorded as done and never retried.
- **Dashboard:** it never loaded the 13D/13G and 13F signals, the insider history query used column names that do not exist, and health omitted politician trades.

Databases filled by an earlier version need one `--force-refresh` run of the insider, activist, holdings and politician fetchers; the unique keys migrate automatically. Remaining limits: House filings made on paper cannot be read, Senate trades are not covered, and joint filers who each report the same sale are counted twice in sell counts.
