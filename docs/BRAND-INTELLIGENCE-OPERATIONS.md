# Brand Intelligence operations

## Release

Install backend/requirements.lock on both the API and worker hosts. The active migration is backend/alembic_revision13/versions/r13_0016_brand_intelligence.py after r13_0015. Include both predecessor revisions in the release. Follow README-MISA.md and the backup and restore procedure in hostinger-postgresql-operations.md. Use a confirmed target and migration account from backend.

    .\venv\Scripts\python.exe -m app.cli db doctor
    .\venv\Scripts\python.exe -m app.cli db migrate --confirm-main-misa
    .\venv\Scripts\python.exe -m app.cli db doctor

PostgreSQL is the primary deployment target. For a separately approved legacy SQL Server installation, follow local-phase1-databases.md with ODBC Driver 18 and validated TLS before using the same commands. No live database acceptance is inferred from SQL compilation. Never migrate a customer database for testing.

## Runtime

Set GEMINI_API_KEY and the configured Gemini model on both hosts. The existing independent claim reviewer also requires GEMINI_API_KEY. Analysis and generation can incur charges. Model credentials stay server-side. No silent fake fallback is provided. The three versioned prompts and template are deployed from backend/app/modules/brand_intelligence/prompts.

RESEARCH_TASK_MODE defaults to background. Celery uses app.modules.research.worker and REDIS_URL. Restart workers after deployment. Each delivery handles at most eight video samples or PDF pages, one other source, or synthesis with bounded validation retries. Waiting for human review uses no worker. Cancellation is cooperative during bounded operations. Retry failed or interrupted analysis from history. Active jobs must lack a heartbeat for five minutes before retry. Retry restarts extraction. An interrupted generation may require a fresh request. Check Saved ideas first.

Use the same persistent private STORAGE_LOCAL_DIR on API and workers. Back up the application database and files together. Source files, versions and retained frames are under the owner's brands directory. Normal completion, failure and cancellation remove staged frames. Force-killed processes can leave temporary bytes until retry. Removing an original removes its associated evidence and retained frame bytes. Historical profile and idea snapshots remain. Do not store customer Markdown in Git.

## Defaults

See .env.example for BRAND_ settings. Limits in MiB are 10 for images, 25 for PDFs, 2 for text, 250 for videos and 500 per batch. Maximums include 30 files, 50 pages per PDF, 600 seconds per video, 60 distinct frames per video and 120 per job. The interval is three seconds. Pasted text is limited to 50,000 characters, extracted text to 200,000 and profile context to 60,000. Decoded still images are limited to 24 megapixels. Prepared JPEGs share a 12 MiB model budget. Split large material. Set reverse proxy upload and request timeouts accordingly.

BRAND_FFMPEG accepts an executable path. Otherwise PATH and imageio-ffmpeg are checked. FFmpeg also probes duration, so a separate FFprobe install is unnecessary. The model validation retry default is two. A failed external request does not authorize bypassing review.

Permissions are defined in backend/app/api/v1/deps.py. Administrative reads of another owner's profile or idea set require an active brand_profile:read or brand_idea:read grant, respectively. These grants do not permit editing or generating on that owner's behalf. Company navigation and optional source selection still require the existing feature permissions.

## Recommendation refinement

BRAND_REFINEMENT_ENABLED defaults to true. Set it to false and restart the API to disable new concept generation, format control and scoring. Deploy the updated frontend and API together. The backend accepts earlier requests with no stage and defaults those requests to complete drafts. Use the updated reader for saved concepts even if refinement is turned off.

The existing brand tables store both generations of records. Older source references are lists. The new JSON envelope stores source IDs, brief, revision links, action, omissions and usage. Quality checks are stored per idea. No schema migration is required. The UI keeps a request ID and digest in session storage to retry the same submission after an uncertain network response. A changed brief or intentional new generation uses another ID.

Usage comes from Gemini response metadata. Input, generated, thinking and cached counts may overlap provider totals. Missing totals remain unknown. Generation attempts include validation retries. The creative assessment and evidence checks share a batched review request. Manual scoring retries are displayed separately. Avoid estimating savings from a single run. Monitor token totals per usable approved draft including failed and abandoned requests.

## Style Guides and Our Posts · r13_0019

The additive publication schema uses four private tables. Run the normal migration preflight and restore rehearsal before upgrading another deployment. The app requires SELECT, INSERT, UPDATE and DELETE on misa_brand_publications, misa_brand_post_media, misa_brand_observations and misa_brand_post_records. No hosted guide or published post is created by migration.

Manual entry, imports, comparisons and saved company research work without platform grants. For optional read-only sync, an operator provisions a Fernet key in MISA_SOCIAL_KEY and the Fernet-encrypted UTF-8 JSON array of grant objects in MISA_SOCIAL_GRANTS through separate runtime secret settings. Each entry supplies key (unique alphanumeric alias), owner (user UUID), company (context UUID), platform (instagram or linkedin), account_id (numeric ID string), version (approved API version, vN.N for Instagram Login or YYYYMM for LinkedIn) and token (authorised OAuth access token). Never paste a token into a guide or log it. Grant only the required post and insight read scopes. Validate provider access and a sample before enabling. Use Accounts to connect, fetch a page or disconnect. Revoke at the provider and remove the grant to withdraw access permanently.

A scheduler can call python -m app.modules.brand_intelligence.sync_connected from backend to refresh the latest page for active grants. No schedule is installed automatically. Older pages are requested manually. Each transaction commits a page and its cursor together. Changed existing captions require manual reconciliation. Instagram distribution is unknown unless independently established. LinkedIn share statistics cover organic activity. Sync does not download original media binaries. Use Add images or videos for those. Missing statistics remain absent. Automated tests use provider fixtures and do not establish live account eligibility.

The production frontend build has existing initial bundle and stylesheet budget warnings. Performance summaries are descriptive. No new analytical model has been calibrated against customer outcomes.
