# Using Neon (serverless Postgres) with SupportPilot

Neon is managed PostgreSQL - no Docker. Facts below were read from neon.com's pricing page (updated 2026-11-03): the Free plan has **1 GB per project,
100 compute-unit-hours per month, and the compute suspends after 5 minutes idle** (first query after idle takes a moment to wake it). Check the page for current limits.

## Steps
1. Sign up at https://neon.com → **Create project** (any region near you; Postgres 16/17).
2. On the project dashboard click **Connect** → choose the **pooled** connection string. It looks like
   `postgresql://USER:PASSWORD@ep-xxxx-pooler.REGION.aws.neon.tech/neondb?sslmode=require`
3. Put it in `.env` (never commit `.env`):
   ```
   DATABASE_URL=postgresql://USER:PASSWORD@ep-xxxx-pooler.REGION.aws.neon.tech/neondb?sslmode=require
   ```
   SupportPilot rewrites the scheme to `postgresql+psycopg://` itself.
4. Verify and seed:
   ```powershell
   python scripts/verify_database.py
   ```
   Expect six `[PASS]` lines (connect, schema, seed, latency, 20 parallel ids, human-approval workflow). The first line shows the cold-start time.
5. Run the app as usual (`uvicorn …`, `streamlit run …`). The sidebar badge shows **DB · Neon Postgres**; conversation memory is stored in Neon too
   (`CHECKPOINT_BACKEND=auto`). Set `CHECKPOINT_BACKEND=sqlite` to keep memory in a local file instead.
6. Optional: run the whole test-suite against Neon (use a **separate branch/database**, tests reseed data):
   ```powershell
   $env:SUPPORTPILOT_TEST_DATABASE_URL = "postgresql://…"; pytest -q
   ```

## Notes
* If you see `SSL`/`connection closed` errors right after idle time: that's the suspended compute waking; the pool pre-pings and retries. `DB_POOL_RECYCLE_S` (300) controls recycling.
* The pooled endpoint (PgBouncer) is why checkpointer connections use `prepare_threshold=0`.
* Rotate the password in the Neon console if it is ever pasted somewhere public.

## What was and wasn't verified
All Postgres code paths (schema, counters under 8 parallel workers, API flows, PostgresSaver checkpointer, 233-test suite) were run against a **local
PostgreSQL 16** server. They were **not** run against Neon itself (no network route to it from the build environment) - `scripts/verify_database.py` is the
one-command check for your project.
