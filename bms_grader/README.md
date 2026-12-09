# BMS grader service (Practice Projects)

Runs intern code from Practice Projects against the project's pytest tests and
returns a JSON score. It is a **separate Railway service**: BMS never runs intern code.

Deploy: Railway → New service → this repo, **Root directory `bms_grader`** (it builds
with this folder's Dockerfile). Variables: `GRADER_TOKEN` only (same value as BMS).
Add **no** database URL or other secrets. Prefer private networking; BMS then uses
`GRADER_URL=http://<service>.railway.internal:8080`.

A project that needs another library: add it to `requirements.txt` and redeploy.
