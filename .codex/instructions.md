# Project Instructions

- Do not run the full test suite, `pytest`, `tests/test_app.py`, or any FastAPI `TestClient` tests. They are known to hang in this repo.
- Do not run individual tests unless the user explicitly asks for that specific test command to be executed.
- If test verification is needed, describe the exact test command for the user to run instead.
- Lightweight non-test checks are allowed, such as `python -m py_compile` for edited Python files.
- Never start long-running dev servers unless explicitly asked.
