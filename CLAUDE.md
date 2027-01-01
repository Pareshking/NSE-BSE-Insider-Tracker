# CLAUDE.md

Standing instructions for agents. Read `docs/PRODUCT.md` (purpose and every
decision) and `docs/TODO.md` (where things stand, what is next) first.

## Repo map
- `scripts/`: collectors and R2 writers (nightly), backfill, price backfill, precompute.
- `insiders_clean/`: cleaning, archive, raw store, signals, prices, Ideas cards (`cards.py`).
- `collectors/nse_events/`: SAST, corporate actions, board meetings, shareholding.
- `streamlit_app/`: the site (`app.py`, `screens/` pages (`screens/plain/`: the main pages from 27 Dec 2026; the older ones at `-full` addresses), `ui/` design kit (`plain.py` for the main pages), `data/store.py` reads R2). Deployed from `main` to insiders.streamlit.app.
- `docs/`: `PRODUCT.md`, `DATA_TO_PAGES.md`, `SIGNALS.md`, `CLEAN_LAYER.md`, `DATA_DICTIONARY.md`, `TODO.md` (history: `TODO_DONE.md`), `WORKAROUNDS.md` (ways round a blocked or short source: read before calling anything blocked), `ANNOUNCEMENT_READER.md` (model reader: state, decisions, plan).

## Commands
- Setup: `pip install -r requirements.txt -r streamlit_app/requirements.txt pytest`
- Test: `python -m pytest tests -q`
- Site locally: `python scripts/dev_ui.py FOLDER` (a local copy of `clean/current/`); R2 secrets live only in GitHub Actions and Streamlit Cloud.
- Workflows (GitHub Actions): R2 Storage Write (nightly), Clean only, NSE History Backfill, Price backfill, Precompute slim assets, Announcement collection (nightly, no AI, any date range by hand), Site preview (screenshots on real data, runs on PRs), Industry classification (nightly), Mutual fund portfolios (11th-16th of the month; GitHub's runners only, no self-hosted runner), Filing text cache (by hand), Raw coverage audit (read-only, by hand), Blind sample (the 3rd of the month: random rows against the original filings, red when too many differ), Site keep-alive (every 2 h: opens the site in a browser and wakes it from Streamlit's 12-hour sleep).

## Rules
1. Data correctness first; the site never cleans, it reads the clean tables.
2. Pages follow the data (`docs/DATA_TO_PAGES.md`); a section waits for its data rather than being faked.
3. The repo is public: nothing personal (holdings, watchlists) committed.
4. Every signal shows its evidence status (`docs/PRODUCT.md`).
5. Raw is write-once (`raw_v2/`); filtering happens in the clean layer with counted reasons.
6. Product window: transactions from 8 Oct 2025 (`insiders_clean/pipeline.py`). Earlier years (2016 on) are in their own files (`research/`, `artifacts/past_*`), never mixed into the live tables.
7. Never invent data, columns, endpoints or results; say what is missing.
8. Never half a document: a filing is read in full or marked not read with the reason; a day of announcements is complete (the exchange's own count) or named short.
9. Clean data is the first priority (owner, 27 Dec 2026). When stuck, find a way round and keep going: every figure comes from an exchange or a regulator and can be checked again by case or by day. Write each workaround that works in `docs/WORKAROUNDS.md` the same day. Rule 7 still holds.
