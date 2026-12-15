# Phase 3 — Read-only browser capture

The official REsimpli Open API v6 has **no endpoints for Transactions or
Automations**. Those two modules therefore reported `UNSUPPORTED` on every sync
cycle, and their pages stayed empty.

Phase 3 closes that gap without inventing endpoints and without any write
access: a headless browser opens the REsimpli web UI, records the JSON the UI
already fetches, and stores local snapshots. The normal sync pipeline then
ingests those snapshots.

## Safety model

| Layer | Guarantee |
|---|---|
| Network guard (`app/browser/guard.py`) | Every request is checked. `DELETE`/`PUT`/`PATCH` are **never** allowed. `POST` is allowed only for auth handshakes, read-shaped URLs (`/list`, `/search`, `/filter`, ...) or an explicit per-profile allowlist — and is blocked outright if the URL contains any write fragment (`create`, `update`, `delete`, `send`, `activate`, ...). Blocked requests are aborted before leaving the browser. |
| No form automation | The capture never clicks, types or submits anything inside the app. It navigates and listens. |
| Snapshot-only ingestion | `sync()` reads JSON files from disk (`BrowserReadClient`). It never talks to a browser, so ingestion is deterministic and testable. |
| Off by default | `browser_read_enabled: false`. Nothing runs until you opt in. |
| Permission gate | Triggering discovery/refresh through the API requires level 2 (Controlled Execution) and is audit-logged. |
| No secrets in code | Credentials live in `.env` only; the saved session state is stored under `data/browser/` (git-ignored). |

## Enabling it

1. **Install Playwright** (once):

   ```bash
   pip install playwright
   python -m playwright install chromium
   ```

2. **Copy the profile template** and keep it conservative:

   ```bash
   cp config/browser_capture.example.yaml config/browser_capture.yaml
   ```

3. **Save a browser session.** On a machine with a desktop:

   ```bash
   python -m app.browser.cli login
   ```

   A browser window opens at the REsimpli login page. Sign in manually, come
   back to the terminal and press Enter. Only the resulting cookie/localStorage
   state is saved to `data/browser/storage_state.json`.

   Alternatively set `RESIMPLI_AGENT_RESIMPLI_UI_EMAIL` and
   `RESIMPLI_AGENT_RESIMPLI_UI_PASSWORD` and fill the `login:` selectors in the
   profile for automated sign-in.

4. **Discover what the UI actually calls** (observation, no guessing):

   ```bash
   python -m app.browser.cli discover
   ```

   The result lands in `data/browser/discovery.json`: URL, method, status,
   top-level keys and record counts for every JSON response observed. Use it to
   fill `url_pattern`, `records_path` and `field_map` in your profile.

5. **Turn it on** in `.env`:

   ```dotenv
   RESIMPLI_AGENT_BROWSER_READ_ENABLED=true
   RESIMPLI_AGENT_BROWSER_CAPTURE_PROFILE=config/browser_capture.yaml
   ```

6. **Capture snapshots**:

   ```bash
   python -m app.browser.cli refresh
   ```

   Snapshots are written to `data/browser/snapshots/{entity}.json`. On the next
   sync cycle the scheduler routes the unsupported entities through
   `BrowserReadClient` instead of marking them `UNSUPPORTED`.

## Scheduling

The `browser_read` job is registered with the scheduler (default every 30
minutes, `browser_read_interval_minutes`). When the layer is disabled or not
configured it returns `UNAVAILABLE` immediately and costs nothing.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/automation/browser/status` | Enabled/ready state, profile, snapshot presence. Read-only. |
| `POST` | `/api/v1/automation/browser/discover` | Record observed UI JSON responses. Requires level 2. |
| `POST` | `/api/v1/automation/browser/refresh` | Re-capture entity snapshots. Requires level 2. |

The dashboard's **Automation** tab shows the same status with Discover and
Refresh buttons.

## Honest limitations

- **Live capture is unverified.** The capture code is unit-tested, but it has
  not been run against a signed-in REsimpli session from this environment —
  that needs your UI credentials. `discover` exists precisely so the profile is
  built from observation rather than assumption.
- **UI changes break capture.** If REsimpli changes its payload shape, update
  the profile; nothing silently writes wrong data because ingestion is snapshot
  based and fingerprint-guarded.
- **Still no writes.** Creating/editing transactions or automations remains
  unsupported, by design.
- **Playwright is an optional dependency.** Without it the layer reports
  `playwright is not installed` and the rest of the system is unaffected.
