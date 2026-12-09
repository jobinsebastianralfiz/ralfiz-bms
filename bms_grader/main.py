"""Ralfiz BMS Grader Service.

A separate service (its own Railway service) that runs intern code against a
project's pytest suite and returns a JSON score. BMS never runs intern code itself.

POST /grade   (multipart form, header X-Grader-Token)
  package:    the project package zip (manifest.json, tests/, ...)
  submission: the intern's .py file (must be named like manifest["module"])
-> {"status": "done", "passed": 12, "total": 14, "percentage": 85.7, "result": "PASS",
    "tests": [{"name": ..., "passed": bool, "message": "..."}], "log": "..."}

Trust: intern code runs inside the pytest process, so it could write its own
report. BMS therefore checks every report against the package's test names and
shows the mentor a warning for suspicious code; mentor approval is the real gate.

Isolation: each grading runs in a fresh temp dir, in a child process with CPU, memory,
file-size and process limits, a stripped environment (no secrets), and a wall-clock timeout.
This service must hold NO database credentials or other secrets except GRADER_TOKEN.
"""
import io
import json
import os
import resource
import secrets
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, Header, HTTPException, UploadFile

GRADER_TOKEN = os.environ.get("GRADER_TOKEN", "")
MAX_SUBMISSION_BYTES = 200 * 1024
MAX_PACKAGE_BYTES = 5 * 1024 * 1024
MAX_LOG_CHARS = 20000

app = FastAPI(title="Ralfiz BMS Grader")


def _limits(cpu_seconds: int):
    def apply():
        os.setsid()
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        if sys.platform.startswith("linux"):  # macOS refuses RLIMIT_AS; Railway is Linux
            resource.setrlimit(resource.RLIMIT_AS, (1024 * 1024 * 1024,) * 2)  # 1 GB memory
        resource.setrlimit(resource.RLIMIT_FSIZE, (10 * 1024 * 1024,) * 2)     # 10 MB per file
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
    return apply


def _safe_extract_tests(package: bytes, dest: Path) -> dict:
    try:
        zf = zipfile.ZipFile(io.BytesIO(package))
    except zipfile.BadZipFile:
        raise HTTPException(400, "package is not a zip file")
    names = zf.namelist()
    if "manifest.json" not in names:
        raise HTTPException(400, "manifest.json missing in package")
    manifest = json.loads(zf.read("manifest.json"))
    tests_dir = dest / "tests"
    tests_dir.mkdir()
    for n in names:
        # only tests/*.py or tests/**/fixtures; never solution/
        if not n.startswith("tests/") or n.endswith("/") or ".." in n or n.startswith("/"):
            continue
        target = (dest / n).resolve()
        if not str(target).startswith(str(dest.resolve())):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(zf.read(n))
    if not any(tests_dir.rglob("test_*.py")):
        raise HTTPException(400, "package has no tests/test_*.py")
    return manifest


def _parse_junit(xml_path: Path) -> list:
    if not xml_path.exists():
        return []
    root = ET.parse(xml_path).getroot()
    tests = []
    for case in root.iter("testcase"):
        bad = case.find("failure") if case.find("failure") is not None else case.find("error")
        skipped = case.find("skipped") is not None
        msg = ""
        if bad is not None:
            msg = (bad.get("message") or "").strip().splitlines()[0][:300] if bad.get("message") else ""
        tests.append({"name": case.get("name"), "passed": bad is None and not skipped, "message": msg})
    return tests


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/grade")
def grade(package: UploadFile = File(...), submission: UploadFile = File(...),
          x_grader_token: str = Header(default="")):
    # Plain def: FastAPI runs it in a worker thread, so a long grading doesn't block /health.
    if not GRADER_TOKEN or not secrets.compare_digest(x_grader_token.encode(), GRADER_TOKEN.encode()):
        raise HTTPException(401, "bad token")
    pkg = package.file.read()
    sub = submission.file.read()
    if len(pkg) > MAX_PACKAGE_BYTES:
        raise HTTPException(413, "package too large")
    if len(sub) > MAX_SUBMISSION_BYTES:
        raise HTTPException(413, "submission too large (max 200 KB)")
    try:
        sub.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(400, "submission must be a UTF-8 text .py file")

    work = Path(tempfile.mkdtemp(prefix="grade_"))
    try:
        manifest = _safe_extract_tests(pkg, work)
        module = manifest["module"]
        code_dir = work / "code"
        code_dir.mkdir()
        (code_dir / module).write_bytes(sub)
        timeout = int(manifest.get("timeout_seconds", 120))
        report = work / "report.xml"
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "PYTHONPATH": str(code_dir),
               "HOME": str(work), "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
        try:
            p = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                 f"--junitxml={report}", "tests"],
                cwd=work, env=env, capture_output=True, text=True,
                timeout=timeout, preexec_fn=_limits(timeout))
            log = (p.stdout + "\n" + p.stderr)[-MAX_LOG_CHARS:]
        except subprocess.TimeoutExpired:
            return {"status": "done", "passed": 0, "total": 0, "percentage": 0.0, "result": "FAIL",
                    "tests": [], "log": f"Time limit exceeded ({timeout}s). Check for infinite loops."}
        tests = _parse_junit(report)
        total = len(tests)
        passed = sum(t["passed"] for t in tests)
        pct = round(100 * passed / total, 1) if total else 0.0
        if total == 0 or (passed == 0 and "ERROR collecting" in log):
            log = "Your file could not be loaded by the tests (syntax error or wrong file name?).\n\n" + log
        return {"status": "done", "passed": passed, "total": total, "percentage": pct,
                "result": "PASS" if pct >= manifest.get("pass_percentage", 70) else "FAIL",
                "tests": tests, "log": log}
    finally:
        shutil.rmtree(work, ignore_errors=True)
