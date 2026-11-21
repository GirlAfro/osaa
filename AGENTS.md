AGENTS.md: Rules for Codex in this repository
Project: AI-based PCI DSS Audit Process Management Information System
(bachelor's thesis). Stack: FastAPI, SQLAlchemy, Alembic, PostgreSQL 16,
React/Vite, Docker Compose. The developer reviews every diff by hand, so
code must be easy to read and explain in a thesis defence.

1. Hard limits (never do these)
   Never commit, push, merge, rebase, reset or create branches. The
   developer does all Git operations.

Never apply migrations (alembic upgrade/downgrade). Write the
migration file only.

Never run Docker or docker compose commands, and never ask to run
commands outside the sandbox. If something needs Docker, stop and
tell the developer which command to run.

Never read, print or edit .env. Use .env.example for new variables.

Never connect to the live database or change any data in it.

Never modify test-data/ or the Synthetic PCI DSS Evidence Pack v1
folder or zip.

Never put a real or test PAN in logs, error messages or API responses.

2. Keep it simple
   Do only what the task asks. No extra features, no "while I was here"
   refactoring, no renaming of existing code.

Follow the existing structure: app/api/ (routers), app/services/
(logic), app/models.py, app/schemas.py. Do not add new layers,
base classes, plugin systems, factories or generic frameworks.

Reuse existing helpers (auth dependencies, audit event function,
membership checks, PAN detector) instead of writing new versions.

Prefer plain functions. Keep functions under about 40 lines. Use
clear names; no clever one-liners.

Do not add a dependency (pip or npm) without asking first. Explain why
the standard library or an existing dependency is not enough.

For background work, use FastAPI BackgroundTasks. Do not add Celery,
Redis, RQ or a message queue.

One Alembic migration per task, with a clear name.

Comments only where the reason is not obvious (the "why", not the
"what"). Reference the requirement ID, e.g. # FR-22: uploader cannot approve.

Size guide: if the change will exceed about 400 changed lines (excluding
tests), stop and propose how to split it before writing code.

3. Stop and ask instead of guessing
   Stop and ask the developer when:

a requirement is unclear or conflicts with existing code;

a change would alter existing API behaviour or response fields;

you would need to delete or rewrite more than 20 lines of existing code;

a test you did not write starts failing.

4. Tests
   Write tests for every change in backend/tests/, one test file per
   feature, using the existing fixtures in conftest.py.

Each test covers one behaviour and has a name that says what it checks,
e.g. test_uploader_cannot_approve_returns_403.

Include positive, negative and boundary cases, and reference the
requirement ID in a comment.

Do NOT run the database test suite yourself; it needs Docker. The
developer runs it with the command in docs/testing.md.

You MAY run only these checks inside the sandbox:

git status and git diff --stat

python -m compileall -q backend/app

python -m pytest --collect-only -q (from backend/)

5. Report format (end every task with exactly this)
   Summary: 3 to 5 plain sentences on what changed and why.

Files changed: a list with one line per file.

New endpoints: method, path, who can call it.

Migration: the file name, or "none".

New tests: file names and the number of tests added.

Checks run: the exact commands from section 4 and their output.

For the developer to run: the commands from docs/testing.md.

Not done or uncertain: anything skipped, assumed or needing a decision.
