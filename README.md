# Gmail Organizer

Local-first Gmail organizer built with FastAPI, Jinja2, and HTMX.

## Quick Start

From the project root:

```bash
source .venv/bin/activate
source .local-env
uvicorn app.main:app --reload
```

Then open http://localhost:8000.

## First-Time Setup

If `.venv` does not exist yet, create it and install the project dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Local Environment

Runtime configuration is loaded from environment variables. If you keep local
values in `.local-env`, source that file before starting the app:

```bash
source .local-env
```

Expected variables:

```bash
export GOOGLE_OAUTH_CLIENT_ID="your-google-oauth-client-id"
export GOOGLE_OAUTH_CLIENT_SECRET="your-google-oauth-client-secret"
export GOOGLE_OAUTH_REDIRECT_URI="http://localhost:8000/auth/google/callback"
export ANTHROPIC_API_KEY="your-anthropic-api-key"
```

Optional variable:

```bash
export SESSION_COOKIE_NAME="gmail_organizer_session"
export AI_PROVIDER="anthropic"
export ANTHROPIC_MODEL="claude-sonnet-4-6"
export ORGANIZER_SAMPLE_LIMIT="5"
```

`.local-env` is intentionally ignored by git because it contains local secrets.

## Google OAuth Setup

In the Google Cloud console, configure the OAuth client to allow this redirect URI:

```text
http://localhost:8000/auth/google/callback
```

That URI should match `GOOGLE_OAUTH_REDIRECT_URI` in `.local-env`.

## Common Commands

Run the app:

```bash
source .venv/bin/activate
source .local-env
uvicorn app.main:app --reload
```

Run the app with mock label generation instead of calling Claude:

```bash
./start_app.sh --mock
```

This still pulls metadata from Gmail, but proposed labels are assigned locally
with mock data so you do not spend AI provider credits while debugging.

If you start uvicorn manually, use either:

```bash
export MOCK_LABELER="1"
```

or:

```bash
export AI_PROVIDER="mock"
```

Run tests:

```bash
source .venv/bin/activate
pytest
```

Check the health endpoint while the app is running:

```bash
curl http://localhost:8000/health
```
