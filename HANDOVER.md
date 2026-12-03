# HANDOVER

## Status in one paragraph
Phases 0-3 are done and Phase 4 is nearly done. `exit-archive export` (CLI) and the FastAPI web app (pay → paste token → progress → download, archive deleted after 7 days) are built, hardened (T4.3/T4.3a/T4.3b), redesigned (T4.7, "Warm & friendly", approved by the user) and tested: 1234 passed, 98.92 %, ruff/mypy clean, CI green (run 47048181260 on 51a31a0). The app is **live in Stripe test mode at https://exit-archive.onrender.com** (Render Blueprint, Starter + 10 GB disk, `oregon`, deploys on every push to `main` once CI is green); real buyers cannot pay yet. Next is **T4.8** (executor, 0.75 h): show the support email the user chose (D6) from the `SUPPORT_EMAIL` env var (set only in Render, never in the public repo) plus two copy fixes. Then **T4.6** launch check. Nothing is posted publicly until the **Launch gate** in TODO.md is fully checked (T4.6, D5 privacy approval, D8 refund policy, Stripe activation and the live-mode switch). Hours: planned 32 of a ~28 h budget (overruns accepted), used ≈ 30.25 h.

## What exists
- `CLAUDE.md`, `docs/BRIEF.md`, `.claude/agents/*.md`, `.claude/commands/pipeline.md` — project rules, brief, agent roles, `/pipeline` loop
- `PLAN.md` (architecture, token security model, archive layout, decision log), `TODO.md` (tasks + acceptance), `HANDOVER.md` (this file)
- `pyproject.toml`, `uv.lock`, `.python-version` (3.12), `.env.example` (names only) — ruff, mypy strict, pytest with `-m 'not live'` and an 80 % coverage gate
- `src/exit_archive/secrets.py` — `HarvestToken` (slotted, immutable, masked repr/str/format, unpicklable, `reveal()`), `redact()`, `install_log_redaction(token|None) -> uninstall` over one process-wide, lock-guarded, refcounted registry (uninstall in any order; the last one restores the original factory only if ours is still current; malformed log calls never raise)
- `src/exit_archive/jobs/store.py` — `JobStore` (stdlib sqlite3 `$DATA_DIR/jobs.sqlite3`; no token or account column; statuses queued/running/done/failed/expired; partial unique index on `checkout_session_id` over non-failed rows → `SessionInUseError`)
- `src/exit_archive/jobs/runner.py` — `JobRunner(store, data_dir, max_concurrent=2, export=…)`: `submit(token, account_id, session_id) -> job_id`, `recover_on_startup()`, `wait_idle()`, `aclose()` (open jobs → failed/cancelled); exports into `$DATA_DIR/archives/<job_id>/`; stores only redacted `ExitArchiveError` text or a type name; nothing but `CancelledError` escapes a task; `ARCHIVE_TTL` 7 days
- `src/exit_archive/jobs/cleanup.py` — `sweep(store, data_dir, now)` (expire archives, orphan work dirs / `.zip.part` > 1 h, row-less dirs; never follows symlinks; re-reads status per entry), `run_cleanup_loop()`
- `src/exit_archive/errors.py` — `ExitArchiveError`, `SessionInUseError`, `AuthError` 401, `ForbiddenError` 403, `NotFoundError` 404, `RateLimitedError` 429, `HarvestUnavailableError` 5xx, `ExportError`; messages from safe fields only
- `src/exit_archive/harvest/http.py` — `HarvestClient`:
  - rate limiting: `RateLimiter`, 100 requests per 15 s
  - retries on 429 (`Retry-After`), 500/502/503/504 and transport errors; 3xx → error
  - same-origin guard on API URLs; `paginate()` with a loop guard and `MAX_PAGES`
  - `download()`: a separate header-less client; the token is added per hop only for https `*.harvestapp.com`; redirects followed by hand (≤ 5); writes `.part` then renames; 50 MB cap
  - `is_harvest_host_url()`, `DownloadError`
- `src/exit_archive/harvest/accounts.py` — `discover_accounts()` (keeps only `product == "harvest"`), `choose_account()`
- `src/exit_archive/harvest/resources.py` — `RESOURCES` (14), `fetch_company()` → `Company`, `skipped_resources()`, `iter_all(client, company, on_missing=)`, which streams `(name, record)` with payments right after their invoice. A 404/403 on payments goes to `missing[]`; invoice ids < 1 are rejected.
- `src/exit_archive/harvest/files.py` — `download_files(...)` → `FilesResult(files, missing)`. Receipts are fetched with the token, PDFs without. Validates `base_uri`; Semaphore(4).
- `src/exit_archive/archive/writer.py` — `ArchiveWriter`:
  - first pass writes JSON plus a temp JSONL; the second pass writes the CSV (UTF-8 BOM, formula-injection guard)
  - `safe_name()`, `resolve_inside()`, `flatten()`
- `src/exit_archive/archive/manifest.py` — `write_manifest(...)`: counts, sha256 + bytes per file, `missing[]`, `skipped[]`
- `src/exit_archive/archive/zipper.py` — `zip_archive(...)`: refuses symlinks, writes `.zip.part` then renames, removes the work dir
- `src/exit_archive/exporter.py` — `export_account(token, out_dir, account_id=None, progress=None) -> ExportResult`:
  - stages: accounts → company → records → files → archive
  - keeps only slim projections in memory
  - on any failure, the work dir is removed and no zip is left
- `src/exit_archive/archive/paths.py` — `receipt_file_name()`, `pdf_file_name()`, `RECEIPT_DIR`, `MAX_NUMBER_LEN`: one place for downloaded-file names (used by `harvest/files.py` and the viewer)
- `src/exit_archive/viewer/bundle.py` — `build_viewer_data(work_dir, company_name=None)` → `data/viewer-data.js` (`window.EXIT_ARCHIVE_DATA = {...};`, flat slim schema in the module docstring, `<>&` U+2028/9 escaped, paths only for files that exist); reads JSON via `archive.writer.iter_json_records()` one record at a time. Not yet wired into the exporter (T2.2.3)
- `src/exit_archive/viewer/__init__.py` + `viewer/index.html` — `build_viewer(work_dir, company_name)` writes `index.html` + `data/viewer-data.js`; called in `_export_into()` after `writer.close()`, before `write_manifest()`. Vanilla JS, `textContent` only, CSP by sha256 hash (+ `'self' file:` for the data script), hrefs only for `^(receipts|invoices|estimates)/[A-Za-z0-9._-]+$`
- `src/exit_archive/web/` — `app.py` (`create_app(settings, export, payments)`, module-level `app`; routes `/`, `/start`, `POST /jobs`, `/jobs/{id}`, `/jobs/{id}/download`, `/healthz`, `/privacy`; custom 4xx/5xx handlers that never echo input; lifespan wires redaction, store, recovery, one sweep, cleanup loop), `settings.py` (`Settings.from_env`), `forms.py` (token ≤ 512, account id digits, session id), `payments.py` (`PaymentVerifier` protocol, `AllowAllVerifier`, `StripeVerifier` with format + mode checks before any call, 10 s timeout, no redirects/retries; `MalformedSessionError` → 400, `PaymentProviderError` → 503); `/start` verifies before showing the token form, `POST /jobs` re-verifies, `templates/`, `static/app.css` (no inline script/style)
- `src/exit_archive/web/security.py` — pure-ASGI middlewares, outermost first: SecurityHeaders (CSP `'self'`, HSTS, nosniff, DENY, no-referrer, Permissions-Policy; `no-store` on `/start`, `/jobs/*`, POSTs), then (after AccessLog and ServerError) BodyLimit (16 KB, chunked counted; non-numeric Content-Length → 400), OriginCheck (Origin/Referer vs `PUBLIC_BASE_URL` or Host; absent → allowed; `null` → 403), RateLimit (POST /jobs 5 per 10 min, LRU 10 k keys, `client_key()` = socket peer or the N-th XFF entry from the right)
- `src/exit_archive/web/accesslog.py` — `AccessLogMiddleware` logs `METHOD path status Nms` on `exit_archive.access` (no query, headers, IP; `mask_path` rewrites `/jobs/<id>…` and then replaces every `[A-Za-z0-9_-]{20,}` run anywhere with `<x>`, before %XX-encoding and the 120-char cap); `access_logging()` silences `uvicorn.access` for the lifespan
- `src/exit_archive/cli.py` — `exit-archive export --out DIR [--account-id ID]`:
  - exit codes: 0 ok, 2 usage, 3 auth, 4 other error, 130 interrupted
  - installs log redaction and pins httpx/httpcore to WARNING
  - never prints a traceback
- `Dockerfile`, `.dockerignore` — multi-stage uv build on `python:3.12-slim@sha256:…`, uv 0.12.11 pinned, non-root uid 10001 owning `/data`, `CMD sh -c "exec uvicorn … --port ${PORT:-8000} --workers 1 --proxy-headers"`
- `docs/DEPLOY.md` — env table (10 names), local docker run, Stripe key rotation, logs, rollback, expiry and disk sizing; Render section: Blueprint click steps (need the user's yes), D7 options, Stripe test steps 1-4, first-deploy checks (headers, redirect, `/healthz`, `/data` ownership, rate-limit keying)
- `render.yaml` — Render Blueprint: one Docker web service `exit-archive`, `starter`, 1 instance, `healthCheckPath: /healthz`, `autoDeployTrigger: checksPass`, disk `archives` 10 GB at `/data`, `PAYMENT_REQUIRED="true"`, `DATA_DIR=/data`, `MAX_CONCURRENT_JOBS="2"`, `TRUSTED_PROXY_HOPS="1"`, `STRIPE_SECRET_KEY` / `STRIPE_PAYMENT_LINK_URL` / `PUBLIC_BASE_URL` `sync: false`; region commented (default `oregon`)
- `.github/workflows/ci.yml` — on push to main and PRs: `test` job (ruff, format, mypy, pytest with the coverage gate, `.reveal()` allow-list over `*.py`) and `docker` job (build, `/healthz` smoke, non-root check); actions pinned by SHA; no secrets
- `tests/` — unit, respx and adversarial suites per module (`tests/harvest/`, `tests/archive/`, `tests/test_*.py`). `tests/live/test_live_export.py` is marked `live`; it uses the `harvest_live_credentials` fixture in `tests/conftest.py` and copies the zip to `./tmp/live/` only when `EXIT_ARCHIVE_KEEP_LIVE_ZIP=1`.

## How to run, test, deploy
- Install: `uv sync` (only when dependencies change; Python 3.12 via `uv python install 3.12` if missing)
- Test: `uv run --offline pytest -q -W error::pytest.PytestDeprecationWarning` (1156 passed, 98.91 % at dcdfe73, coverage gate 80 %; `e2e` and `live` deselected by default)
- Lint/types: `uv run --offline ruff check . && uv run --offline ruff format --check . && uv run --offline mypy src`
- Token grep: `grep -rln "\.reveal()" src/` must list only `secrets.py` and `harvest/http.py` and `web/payments.py` (Stripe key header)
- Viewer e2e (optional): `uv sync --group e2e` once (network), `uv run --offline --group e2e playwright install chromium`, then `uv run --offline --group e2e pytest -m e2e -q`. Skips cleanly without Playwright/Chromium
- Live test (**only with the user's yes**): `uv run --offline pytest -m live -q`
- CLI (**only with the user's yes for the live token**): `set -a; . ~/.harvest_test; set +a; uv run --offline exit-archive export --out ./tmp/out`
- Web: `PAYMENT_REQUIRED=false DATA_DIR=./tmp/web uv run --offline uvicorn exit_archive.web.app:app --port 8765`, then open `http://localhost:8765/`
- CI: `curl -s "https://api.github.com/repos/Soham-1827/exit_archive/actions/runs?per_page=1"` → check `conclusion` (repo is public)
- Deploy: Render Blueprint `render.yaml`, steps and checks in `docs/DEPLOY.md`. Live at https://exit-archive.onrender.com. `autoDeployTrigger: checksPass`, so **every push to `main` deploys** once CI is green. Never push while a live export is running (a deploy fails running jobs).
- Web page e2e and screenshots (after T4.7): `EXIT_ARCHIVE_E2E_SCREENSHOT=<scratchpad dir> uv run --offline --group e2e pytest -m e2e -q tests/web/test_pages_e2e.py` (needs the local Chromium libs, see Gotchas)
- Stripe CLI (sandbox `acct_1UiNVFRpECoNXQgI`, test mode): `stripe` 1.55.17 from npm `@stripe/cli`, logged in. It prints a hint line and a "▸ Running in" banner before its JSON; strip everything before the first `{` before parsing. Every Stripe write needs the user's yes.
- Push: plain `git push` over HTTPS (`gh` is not installed)

## Decisions made
- CLI and core library before the web app: prove the complete export on the live account first; the web app reuses `export_account()`.
- Stack: Python 3.12, uv, httpx async, FastAPI + Jinja2 server-rendered. This is the brief's stack, with no frontend build.
- Jobs: in-process asyncio, single uvicorn worker, SQLite for job metadata only (no token column). Restarts fail running jobs.
- Archives live on local persistent disk and are deleted 7 days after finishing.
- Offline viewer: a static `index.html` plus a `data/viewer-data.js` script, because `file://` cannot `fetch()` JSON.
- Token handling:
  - memory only, in the redacted `HarvestToken` type
  - `.reveal()` only in `secrets.py`, `harvest/http.py` and `web/payments.py` (Stripe key)
  - sent only to https `*.harvestapp.com`
  - every export test asserts the token is absent from the zip and the logs
- PDF URLs (permanent `client_key`) and signed receipt redirect URLs count as secrets in logs, so httpx/httpcore are pinned to WARNING.
- A per-file failure (receipt, PDF, one invoice's payments) goes into `MANIFEST.missing[]`. Auth, rate-limit and outage errors abort the export.
- CSV formula-injection guard is on; the JSON keeps original values.
- 2026-11-24, user: the live token may be used for T1.7's single run, with a copy kept in `./tmp/live/`. Any further live use needs a new yes.
- Web hardening (T4.3): rate-limit client key from `TRUSTED_PROXY_HOPS` (N-th `X-Forwarded-For` entry from the right; never uvicorn `--forwarded-allow-ips='*'`); Origin check only when Origin/Referer is present; our own path-only access log, `uvicorn.access` silenced; no HEAD support (GET-only routes answer HEAD with 405; checks use GET).
- `render.yaml` fixes `PAYMENT_REQUIRED=true`: the repo config never ships a free mode. Deploys only after CI passes.
- A1 fix (T4.3a): any `[A-Za-z0-9_-]{20,}` run in a logged path is masked, rather than normalising paths, which is brittle.
- `TRUSTED_PROXY_HOPS=1` on Render: Render's docs do not describe its `X-Forwarded-For`; 1 (right-most) cannot be forged by a client and at worst over-limits; verified at T4.6.1a.
- `/data` ownership is pre-empted before the first paid deploy (T4.5.1a): a root entrypoint chowns only the data directory itself, then `setpriv` drops to uid 10001 with no capabilities before uvicorn starts. The app process never runs as root; CI proves it on a simulated root-owned mount.
- 2026-11-26, user: T4.5.2 yes (Render Starter + 10 GB disk, ≈ $10/mo), D7 = A (Stripe test mode first), region `oregon`, Render GitHub App has repo access.
- Stripe test objects (2026-12-02, with the user's OK): product `prod_Vjv0s4EFGxhtHU`, price `price_1UiRB2RpECoNXQgIzWn1gGA3` ($49 USD one-time), Payment Link `plink_1UiRBQRpECoNXQgI5uttIMpP` at https://buy.stripe.com/test_cNi5kFbnIe7AaKLeqY9R600 (quantity 1, no promotion codes, still Stripe's hosted confirmation page, dynamic payment methods). The app's key is a restricted `rk_test_` key, Checkout Sessions: Read only, created by the user in the Dashboard (the API cannot create restricted keys).
- Stripe review 2026-12-02 (PLAN.md decision log): F1 pin the verifier to our Payment Link (T4.3b; id in `render.yaml` as a plain value, not secret, applied on every Blueprint sync); F2 immediate-only payment methods on the link, set together with the redirect (needs the user's yes); F3 no webhooks, accepted risk (a buyer who pays but loses the redirect gets help via the D6 support email; the session id stays usable until a job exists).
- 2026-12-02, with the user's yes: the test Payment Link redirects to `https://exit-archive.onrender.com/start?session_id={CHECKOUT_SESSION_ID}` and has `payment_method_types = [card, link]` (F2 done).
- 2026-12-03, user: redesign the pages in the "Warm & friendly" direction (cream, coral primary button, deep teal accents, rounded cards, rounded type, how-it-works strip, archive layout block, token guide, progress steps). T4.7; design brief and the only allowed copy claims in PLAN.md §10. One self-hosted OFL font (system rounded fonts exist only on Apple), no JS, contrast tested on the CSS tokens. The user approves screenshots before the commit, because a push deploys.
- 2026-12-03: T4.7 shipped (51a31a0) after the user approved the screenshots. D6 decided by the user; the address lives only in Render → Environment as `SUPPORT_EMAIL` (`sync: false`), because the GitHub repo is public and git history is scraped. D8 refund policy added as a launch blocker. Launch gate recorded in TODO.md.
- Full list with reasons: PLAN.md §6, §10 and the decision log.

## Open decisions for the user
- **D1 Hosting — Render, Live** since 2026-12-02. **D2 Payments — Stripe Payment Link at $49**, test mode; live switch steps in TODO.md → Blocked → D2 step 6. **D7 = A** (test mode first; keep the URL unannounced until T4.6 passes).
- **T4.6 asks (one message to the user):** (1) confirm `PUBLIC_BASE_URL` = `https://exit-archive.onrender.com` in Render → Environment; (2) confirm `STRIPE_PAYMENT_LINK_ID` is listed there and Render → Events shows the dcdfe73 deploy live; (3) yes or no to one export with the trial token on the live site (T4.6.1); (4) yes or no to the rate-limit check from two networks (T4.6.1a, POSTs only, no export).
- **T4.7 look:** approved and live (2026-12-03). Still ask the user to open `id.getharvest.com/developers` once while signed in and confirm it shows "Create new personal access token" (the copy uses that address).
- **Roll the `sk_test_` key:** pasted into a chat transcript on 2026-12-02 (never written anywhere). Remind once; not yet confirmed.
- **D6 Support contact: DECIDED** (2026-12-03). After the T4.8 push (or before; either order works, unset just hides the line), the user adds `SUPPORT_EMAIL` in Render → Environment. Render does not prompt for a new `sync: false` key on an existing Blueprint.
- **D8 Refund policy (new, blocks launch):** recommendation: full refund on request within 14 days if the export fails or the buyer is not satisfied, by hand in the Stripe Dashboard; one sentence on the price line and on `/privacy`. Needs the user's wording and yes; becomes a small copy task.
- **Stripe live mode (blocks launch):** activate the Stripe account (the user's paperwork), then D2 step 6 (TODO.md → Blocked).
- **D5 Privacy page wording:** approve before launch (DRAFT note stays until then; T4.7 does not change the wording).
- **D3 Domain**: optional (~$12/yr). **D4 Tokens that see several accounts**: I recommend an optional Account ID field that fails with the account list when ambiguous (the form and CLI already do this).
- **Estimate PDF live check**: unverified, the trial account has no estimates. Add one estimate, then OK one more live run.
- **Trial token**: keep it until T4.6.1, then revoke it in Harvest → Developers.

## Next 3 tasks
1. **T4.8 Support email + copy fixes (executor, 0.75 h)** → tester → commit `feat: show the support email from SUPPORT_EMAIL and soften archive copy` → push (deploys) → the user adds `SUPPORT_EMAIL` in Render → Environment → check `/privacy` has ≥ 2 `href="mailto:` and `/` keeps the six headers (count only; do not print the address).
2. **In parallel, the user (no code):** the T4.6 asks under Open decisions (PUBLIC_BASE_URL, STRIPE_PAYMENT_LINK_ID, yes for the live export, yes for the rate-limit check), the Harvest Developers page wording, the `sk_test_` roll, D5 approval, D8 refund policy, start Stripe account activation (it can take days).
3. **T4.6 Launch readiness (deployer guides, user's yes per step)** after T4.8 is live; then the Launch gate (TODO.md) and only then public posting (see "Launch channels" in Gotchas).

## Gotchas
- **Agent rules**
  - Executors have twice edited tester-owned tests (both disclosed, both approved). From now on, each executor dispatch names the tester tests it may change; touching any other one means stop and report.
  - Testers must never run `-m live`, read `~/.harvest_test`, or open `tmp/live/*.zip`.
  - Subagents can't spawn subagents; the main session runs each dispatch.
- **Live token**
  - `~/.harvest_test` is `KEY=VALUE` with `HARVEST_TOKEN` and `HARVEST_ACCOUNT_ID`. Only the `live` fixture reads it. Never print it, copy it into the repo, or paste it into a prompt.
  - The live run needs the user's yes every time.
  - The kept zip with trial data is `tmp/live/exit-archive-personal-20261124.zip`, gitignored. Never stage `tmp/`.
- **Environment**
  - Use `uv run --offline …`; plain `uv run` stalled over 120 s re-resolving dependencies.
  - The Docker daemon is down locally (still on 2026-11-25); the CI `docker` job is the build proof.
  - `gh` is not installed; check CI with `curl` on the GitHub API.
  - WSL on `/mnt/d` (NTFS) shows permission bits as 777, so don't rely on chmod in tests.
- **Code ordering**
  - `write_manifest` hashes whatever is in the work dir, so the viewer (T2.2) must be written before it.
  - `install_log_redaction()` stacks one hook per token. That is fine for the CLI; the web app needs T3.1.5.
  - FastAPI's default 422 response echoes the submitted input, so T3.2 must replace it.
  - The web lifespan (T3.2.3) must install redaction and the httpx/httpcore WARNING pin once.
- **Viewer e2e on this WSL box** needs `libnss3`, `libnspr4`, `libasound2`, which are not installed system-wide. The T2.2 executor unpacked them into a session scratchpad and used `LD_LIBRARY_PATH`, which does not persist. To run e2e locally again, either repeat that or ask the user to `sudo apt install libnss3 libnspr4 libasound2` (never run sudo without asking). CI would use `playwright install --with-deps chromium`.
- **Deploy (T4.5):** Render does not document who owns a mounted disk. T4.5.1a makes the image chown `/data` itself at start and then drop to uid 10001; still confirm at first deploy with `ls -ln /data` and a test job landing in `/data/archives`. A Render Shell may run as root, so judge ownership by `ls -ln`, not by whether the shell can write. Never fix it by running the app as root.
- **uvicorn `--proxy-headers` does nothing on Render** (it trusts only 127.0.0.1). That is fine: the app builds no absolute URLs, and the rate limiter reads `X-Forwarded-For` itself via `TRUSTED_PROXY_HOPS`. A wrong `PUBLIC_BASE_URL` (anything but the exact `https://<host>` origin) makes every POST 403; leaving it unset falls back to the Host header.
- **Render `sync: false` env vars are prompted only at Blueprint creation**; adding one later to `render.yaml` does nothing for an existing service. Non-secret config therefore goes in `render.yaml` as a plain `value` (applied on every sync); secrets added later go in the service's Environment tab by hand.
- **Stripe secret keys must never pass through chat.** The user once pasted `pk_test_`/`sk_test_` into the transcript; they were not used or recorded. Only the user pastes keys, and only into Render's prompt or Environment tab.
- **Push = deploy.** `main` auto-deploys after CI. Commit UI changes only after the user's OK on screenshots, and never push during a live export.
- **Template tests constrain the design (T4.7):** templates may not contain `http://` or `https://` text, so inline SVG must omit `xmlns`; no `style` attribute on any tag (SVG included); exactly one `<link>` per page (`/static/app.css`, so no font preload); CSS may not contain `url(` except the ruled `url("/static/fonts/*.woff2")`; 413/400 error pages must stay under 5000 characters, so keep `base.html` lean (no inline SVG there); CSP `img-src 'self'` rules out `data:` textures.
- **Render's disk is setgid** (`/data` is drwxrwsr-x, 10001:10001). Harmless; do not "fix" it.
- **Two tester runs once overlapped on the same file** (T4.3). Run at most one tester per task at a time.
- **Unverified on real data:** the estimate PDF URL, rate limits on a large account, and pagination past page 1 (all under Later).
- **Tests**
  - `pytest -m live` alone switches the coverage gate off on purpose (it prints ~33 %); any other marker expression keeps the 80 % gate.
  - `tests/__init__.py` exists so tests can import from `tests.conftest` and `tests.test_exporter`.
- **Launch channels (after the Launch gate only; the user asked 2026-12-03).** Where the buyers already are: (1) the Hacker News "RIP, Harvest" thread and a later "Show HN" (the product is paid; say so plainly, give the privacy facts, answer questions yourself); (2) the replacement tools launched in that thread and other Harvest alternatives: offer their founders a link-swap or a discount code for their switchers, since none of them imports Harvest history (highest-leverage channel); (3) freelancer and agency communities (r/freelance, r/Entrepreneur, r/agency, Indie Hackers, design/consulting Slack and Discord groups), following each community's self-promotion rules; (4) a plain "How to export everything from Harvest" guide page that answers the search query and links to the tool. Do not cold-email Harvest customers or scrape lists. No posting while Stripe is in test mode: buyers would hit a test checkout.

## Secrets and where they live
- `HARVEST_TOKEN`, `HARVEST_ACCOUNT_ID`: the developer trial account, in `~/.harvest_test` outside the repo, mode 600.
- `STRIPE_SECRET_KEY` (restricted `rk_test_` key, Checkout Sessions: Read): only in the Render service environment (`sync: false`), pasted by the user. `STRIPE_PAYMENT_LINK_URL`: config, `sync: false` on Render. `STRIPE_PAYMENT_LINK_ID`: config, plain value in `render.yaml` (test link `plink_1UiRBQRpECoNXQgI5uttIMpP`; not secret).
- `PUBLIC_BASE_URL` (should be `https://exit-archive.onrender.com`; `sync: false`, not yet confirmed set), `DATA_DIR`, `MAX_CONCURRENT_JOBS`, `PAYMENT_REQUIRED`, `TRUSTED_PROXY_HOPS`: config, not secret; all listed by name in `.env.example`.
- `SUPPORT_EMAIL` (T4.8, D6): config, not secret, shown on the site; set only in Render → Environment (`sync: false`) so the personal address is not committed to the public repo. Never write the value into any repo file, test or report.

## Last updated
2026-12-03 (orchestrator review: T4.7 marked done, D6 ruled (`sync: false`), T4.8 planned, D8 and the Launch gate added). Last code commit and last commit: 51a31a0 (T4.7, CI run 47048181260 green); this docs update is uncommitted until the main session commits it with T4.8 or on its own.
