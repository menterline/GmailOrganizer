# Multi-Agent Gmail Organizer Plan

## Summary

Build a local-first Python FastAPI web app with a server-rendered browser UI and two main agents:

- **Organizer Agent**: classifies emails and proposes Gmail labels.
- **Triage Agent**: answers "did I miss anything?" by finding unread or ignored emails that likely need attention.

The app connects to Gmail through built-in OAuth routes, runs against a user-selected time range, shows review-first results, and only applies labels/archive changes after approval. This is not a hosted AI-billing SaaS app: developers clone and run it locally, the app provides the Google OAuth integration, and users supply only their own AI provider API keys/billing. The UI should start as regular Jinja2-rendered HTML, then use HTMX for partial state updates once user actions begin calling local APIs or background jobs. Work should proceed in small testable slices so each step can be verified before moving on.

## Incremental Task Ladder

- [x] **1. Scaffold the Local Web App**
   - Create a FastAPI app with routes, Jinja2 templates, static assets, config loading, and a health check.
   - Add a first-page UI with Gmail connection status, a login button placeholder, and disabled options for organizer and triage runs.
   - Include HTMX as a static/vendor asset or CDN-backed script, but keep the first page usable as regular HTML.
   - Test that the app starts, the health route succeeds, and the home page renders the expected status/actions.

- [x] **2. Add Google OAuth Login And Status**
   - Implement Google OAuth start, callback, and logout.
   - Configure the app-owned Google OAuth client settings for local redirect-based login.
   - Start with the narrowest practical read scope for the first feature: `https://www.googleapis.com/auth/gmail.metadata` for metadata-only organizer scanning.
   - Keep OAuth tokens in server memory only, keyed by an HttpOnly browser session cookie; do not persist Gmail OAuth tokens to disk by default.
   - Treat browser refreshes as connected while the local server process is alive, but require reconnecting Gmail after the app restarts.
   - Show connection states in the UI: disconnected, connected, and auth error.
   - Use an HTMX-refreshable status fragment so the dashboard can update connection state without rebuilding the whole page after auth-related actions.
   - Test OAuth URL generation, callback success/failure, in-memory token lookup, reconnect-after-restart behavior, and logout.

- [x] **3. Add Gmail Metadata Client**
   - [x] Add a first metadata-only UI action that reports the current number of unread emails.
   - [x] Add Gmail API client methods for profile lookup, message search by time range, metadata fetch, and pagination.
   - [x] Keep this phase metadata-only.
   - [x] Add a simple UI action to run a metadata-only inbox scan and show count/sample results.
   - [x] Use HTMX for scan start, loading state, job status polling, and replacing the scan result area with returned HTML fragments.
   - [x] Test Gmail client behavior with mocks, expired-token reconnect handling, and UI scan rendering.

- [x] **3b. Refactor App Entrypoint And Workflows**
   - [x] Move scan and organize job state/workflow code out of `main.py` into smaller focused classes or modules.
   - [x] Move Gmail dashboard/context-building helpers out of `main.py` so route handlers stay thin.
   - [x] Keep `main.py` focused on app creation, route wiring, template responses, and starting the local app loop.
   - [x] Preserve the existing FastAPI routes, HTMX fragments, and in-memory local-first behavior during the refactor.
   - [x] Add or update focused tests for the extracted workflow classes without running the full hanging test suite.

- [ ] **4. Add Organizer / Labeling Agent**
   - [x] Implement metadata-only label proposal logic.
   - [x] Load AI provider settings from local config, such as `AI_PROVIDER`, provider API key, and model name; do not provide hosted AI billing or shared provider credentials.
   - [x] Inputs: sender, subject, date, headers, existing labels, and Gmail categories.
   - [x] Outputs: proposed labels, confidence, and reason.
   - [x] Add an "Organize inbox" form with time range selection and a review table of proposals.
   - [x] Use HTMX to submit the organizer run form, show progress, and update the proposal table when the run completes.
   - Test representative label classification, low-confidence `Needs Review`, and that snippets/body text never enter the organizer path.

- [x] **5. Add Ephemeral Review State**
   - [x] Keep current-run proposals and approval selections in memory or short-lived session state instead of a durable run history database.
   - [x] Do not store email bodies, snippets, or historical scan results locally by default.
   - [x] Add default-approved review state for proposed message labels.
   - [x] Add per-message controls to approve/unapprove proposed labels before they are applied.
   - [x] Add a per-message dropdown for choosing an existing Gmail label instead of the agent-proposed label.
   - [x] Add a per-message textbox for entering a new label when none of the existing labels fit.
   - [x] Add proposal detail views for the active run only.
   - [x] Use HTMX fragments for proposal detail panels, label selection changes, new-label entry, and approval-state changes.
   - [x] Test current-run proposal state, default-approved labels, existing-label selection, new-label entry, approval selection changes, and clearing state when the run/session ends.

- [ ] **6. Add Gmail Label Write Flow**
   - [x] Expand OAuth scopes only when this task begins to allow Gmail label changes.
   - [x] Use `https://www.googleapis.com/auth/gmail.modify` for approved label mutations.
   - [x] Add label creation and label application methods.
   - [x] Keep all Gmail mutations approval-only.
   - [x] Add UI controls to apply approved labels.
   - [x] Use HTMX for approve/apply actions, inline success/error states, and partial failure updates without losing the review table state.
   - Test dry-run behavior, mocked Gmail writes, partial failures, and audit logging.

- [ ] **7. Add Triage Agent**
   - Implement "Did I miss anything?" scans.
   - Triage may read body text because importance is often not visible from metadata alone.
   - Add `https://www.googleapis.com/auth/gmail.readonly` if needed for body-reading triage runs, or continue using `gmail.modify` if the approved write flow is already enabled and covers the read requirements.
   - Inputs: selected time range, unread/all scope, sender, subject, metadata, and body text.
   - Outputs: ranked digest with sender, date, urgency, reason, evidence, and suggested next action.
   - Add triage form and ranked digest page.
   - Use HTMX for triage scan start, polling, digest replacement, and expanding individual digest items for more detail.
   - Test ranking for deadlines, personal messages, payment risks, required replies, newsletters, promotions, and empty scans.

- [ ] **8. Tie Everything Together**
   - Add a dashboard showing Gmail status, organizer action, triage action, current job status, and pending approvals for the active run.
   - Share Gmail client, ephemeral review state, and job workflow patterns across organizer and triage runs.
   - Add clear UI states for auth expiry, Gmail API failures, no matching messages, and partial writes.
   - Test mocked end-to-end organizer flow, mocked end-to-end triage flow, and a manual checklist for a dedicated Gmail test account.

## Stretch Goals

- **Inbox Chat Agent**
  - Add a read-only chat interface for asking arbitrary natural-language questions about the connected inbox.
  - Let the chat agent search Gmail, inspect metadata, and, only with the appropriate read scope, fetch message bodies needed to answer the user's question.
  - Keep chat answers source-grounded by linking or listing the specific messages used as evidence.
  - Do not allow chat to delete, send, archive, label, mark read, or otherwise mutate Gmail state.
  - Keep chat history ephemeral by default and avoid storing message bodies or derived inbox summaries unless the user explicitly opts into persistence.
  - Add tests for query planning, Gmail search constraints, source citation, refusal when required scopes are missing, and read-only enforcement.

## Agent Behavior

- **Organizer Agent**
  - Uses metadata only: sender, subject, date, headers, existing labels, Gmail categories.
  - Does not use snippets or body text.
  - Proposes labels with confidence and reason.
  - Suggests archive only after labeling.
  - Never auto-archives.

- **Triage Agent**
  - May read body text.
  - Prioritizes action needed, risks, deadlines, and messages from real personal connections.
  - Produces a ranked digest with suggested next actions.
  - Does not modify Gmail unless the user separately approves a write action.

## Interfaces

- Backend modules:
  - `gmail_auth`: OAuth, token refresh, logout/revoke.
  - `gmail_client`: message search, metadata fetch, body fetch for triage only, labels, archive.
  - `ai_client`: provider abstraction for user-supplied AI API keys and model settings.
  - `organizer_agent`: label proposal logic.
  - `triage_agent`: missed-important ranking and digest generation.
  - `review_state`: ephemeral current-run proposal, digest, approval, and job state.
  - `jobs`: background scan/classify/triage workflows.

- Local configuration:
  - `.env.example` documents required AI provider settings and any development-only override knobs.
  - `.env` remains local and gitignored.
  - Each developer/user supplies their own AI provider key.
  - The app must fail closed with clear UI/setup errors when required AI credentials are missing for agent calls.

- UI views:
  - Gmail connection status.
  - Start organizer run.
  - Review label/archive proposals.
  - Start "Did I miss anything?" scan.
  - Ranked missed-important digest.

- UI rendering:
  - Jinja2 renders full pages and shared layouts.
  - HTMX updates stateful fragments for OAuth status, scan progress, proposal review, approvals, and job results.
  - FastAPI endpoints may return either full-page templates or fragment templates depending on whether the request is a normal browser navigation or an HTMX request.

## Test Plan

- Unit tests with fake Gmail metadata for Organizer Agent labels.
- Unit tests with fake full emails for Triage Agent importance ranking.
- Tests proving Organizer Agent never receives snippets or body text.
- Tests proving active-run state is cleared when the run/session ends and historical scan results are not persisted.
- Config tests for missing AI provider keys where agent calls require them.
- Mock Gmail API tests for OAuth, profile lookup, message search, label creation, label application, archive approval, and partial API failures.
- End-to-end mocked tests for organizer and triage workflows.
- HTMX fragment tests for status refresh, scan polling, proposal updates, approval actions, and triage digest replacement.
- Manual dry-run mode before any Gmail write operation.
- Integration test against a dedicated Gmail test account seeded with fake invoices, newsletters, personal messages, deadlines, receipts, and account alerts.

## Assumptions

- V1 is local-first and single-user.
- The app is distributed as clone-and-run developer software, not as a hosted public app.
- The UI uses FastAPI server-rendered templates plus HTMX for partial updates, not React.
- Google OAuth flow and app-level OAuth client configuration are built into the app.
- AI agent calls use each user's own AI provider API key and billing; the project does not host shared AI credentials.
- OAuth starts with Gmail metadata-only access.
- Gmail write scopes are added later when approval-based label application is implemented.
- The app is review-first for all Gmail modifications.
- Organizer Agent stays metadata-only.
- Triage Agent may read body text for missed-important scans.
- No email deletion, sending, or mark-read behavior in v1.
- Hosted deployment is out of scope for v1 and would require production OAuth setup, stronger token storage, HTTPS, user accounts, AI billing decisions, and privacy review.
