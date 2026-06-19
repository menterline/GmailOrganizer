#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [[ ! -f ".venv/bin/activate" ]]; then
  echo "Missing .venv. Create it first with: python3 -m venv .venv"
  exit 1
fi

if [[ ! -f ".local-env" ]]; then
  echo "Missing .local-env. Add local environment variables before starting the app."
  exit 1
fi

source ".venv/bin/activate"
source ".local-env"

exec uvicorn app.main:app --reload
