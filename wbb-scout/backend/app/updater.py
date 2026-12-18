"""App updates for staff copies, the role of this copy (admin or staff), and the one-click data load.

Updates: the admin publishes a release (push a tag; see .github/workflows/release.yml). A staff copy asks GitHub for
the latest release of the configured repository, and on "Update now" downloads that release's zip, checks it, swaps
the app's code for the new one and restarts. Data, sign-ins and logs live outside the app folder, so they are kept.

Only the configured repository on github.com is ever contacted, and only a release zip with the expected layout is
installed. A development checkout (a git clone) is never overwritten: update it with git.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import httpx

from app.config import ROOT, get_settings

# What a release may replace. Everything else in the app folder (and all of the data folder) is left alone.
REPLACE = ["backend", "frontend", "scripts", "VERSION", "UPDATE_REPO", "START-HERE.md", "README.md", ".env.example",
           "Start WBB Scout.command", "Stop WBB Scout.command", "WBB Scout Settings.command", "Load My Data.command"]
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class UpdateError(RuntimeError):
    pass


def version() -> str:
    f = ROOT / "VERSION"
    if f.is_file():
        return f.read_text().strip()
    try:
        return json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())["version"]
    except Exception:  # noqa: BLE001
        return "0.0.0"


def is_checkout() -> bool:
    """True for a git clone (the admin's development copy), false for an unpacked release."""
    return any((p / ".git").exists() for p in (ROOT, ROOT.parent))


def role() -> str:
    """'admin' sees setup, data-quality and model-tuning pages; 'staff' sees the scouting app. A development checkout is
    always admin; a release copy becomes admin with WBB_ADMIN=1 in its settings file."""
    return "admin" if is_checkout() or get_settings().wbb_admin else "staff"


def _key(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def _repo() -> str:
    repo = (get_settings().wbb_update_repo or "").strip()
    if not repo and (ROOT / "UPDATE_REPO").is_file():   # written into every release by scripts/build-release.sh
        repo = (ROOT / "UPDATE_REPO").read_text().strip()
    repo = repo.removeprefix("https://github.com/").removesuffix(".git").strip("/")
    if repo and not REPO_RE.match(repo):
        raise UpdateError("The update source must look like owner/repository.")
    return repo


def _client() -> httpx.Client:
    token = get_settings().wbb_update_token
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "wbb-scout-updater"}
    if token:  # only needed when the repository is private
        headers["Authorization"] = f"Bearer {token}"
    return httpx.Client(headers=headers, timeout=60, follow_redirects=True)


def check() -> dict:
    """Is a newer release published? Never raises: the reason goes in `note`."""
    out = {"current": version(), "latest": None, "available": False, "notes": "", "repo": "", "can_install": not is_checkout(), "note": ""}
    try:
        repo = out["repo"] = _repo()
    except UpdateError as e:
        return {**out, "note": str(e)}
    if not repo:
        return {**out, "note": "No update source is set for this copy."}
    try:
        with _client() as c:
            r = c.get(f"https://api.github.com/repos/{repo}/releases/latest")
        if r.status_code == 404:
            return {**out, "note": "No release has been published yet."}
        r.raise_for_status()
        rel = r.json()
    except Exception as e:  # noqa: BLE001
        return {**out, "note": f"Could not reach GitHub to check for updates ({type(e).__name__})."}
    latest = str(rel.get("tag_name") or "").lstrip("v")
    out.update(latest=latest, notes=(rel.get("body") or "")[:2000], published=rel.get("published_at"),
               available=bool(latest) and _key(latest) > _key(out["current"]))
    if is_checkout():
        out["note"] = "This is a development copy: update it with git, not from here."
    return out


def _safe_extract(zf: zipfile.ZipFile, dest: Path) -> Path:
    """Unpack a release zip, refusing any entry that would land outside `dest`. Returns the single top folder."""
    dest = dest.resolve()
    for info in zf.infolist():
        target = (dest / info.filename).resolve()
        if not target.is_relative_to(dest):
            raise UpdateError("The download contains a file outside its own folder. Nothing was installed.")
        zf.extract(info, dest)
        mode = (info.external_attr >> 16) & 0o777          # zipfile drops permissions: put the executable bits back
        if mode and not info.is_dir():
            target.chmod(mode)
    tops = [p for p in dest.iterdir() if p.is_dir()]
    if len(tops) != 1:
        raise UpdateError("The download is not a WBB Scout release. Nothing was installed.")
    top = tops[0]
    if not (top / "backend" / "app" / "__init__.py").is_file() or not (top / "frontend" / "dist" / "index.html").is_file():
        raise UpdateError("The download is not a complete WBB Scout release. Nothing was installed.")
    return top


def install() -> dict:
    """Download the latest release, verify it, replace the app's code, and restart. Data is not touched."""
    if is_checkout():
        raise UpdateError("This is a development copy: update it with git, not from here.")
    info = check()
    if not info["available"]:
        raise UpdateError(info["note"] or "This copy is already up to date.")
    repo, tag = info["repo"], info["latest"]
    work = get_settings().db_path.parent / "updates"
    shutil.rmtree(work, ignore_errors=True)
    (work / "new").mkdir(parents=True)
    with _client() as c:
        rel = c.get(f"https://api.github.com/repos/{repo}/releases/latest").json()
        assets = {a["name"]: a for a in rel.get("assets") or []}
        zips = [n for n in assets if n.endswith(".zip")]
        if len(zips) != 1:
            raise UpdateError("The release has no single download to install. Nothing was installed.")
        url = assets[zips[0]]["url"]                       # API URL: works for private repositories too
        blob = c.get(url, headers={"Accept": "application/octet-stream"})
        blob.raise_for_status()
        want = None
        if zips[0] + ".sha256" in assets:
            want = c.get(assets[zips[0] + ".sha256"]["url"], headers={"Accept": "application/octet-stream"}).text.split()[0].lower()
    if want and hashlib.sha256(blob.content).hexdigest() != want:
        raise UpdateError("The download did not match its checksum. Nothing was installed.")
    zpath = work / zips[0]
    zpath.write_bytes(blob.content)
    with zipfile.ZipFile(zpath) as zf:
        top = _safe_extract(zf, work / "new")
    old = work / "previous"
    old.mkdir()
    for name in REPLACE:                                    # move the old code aside, then the new code in
        src, cur = top / name, ROOT / name
        if not src.exists():
            continue
        if cur.exists():
            shutil.move(str(cur), str(old / name))
        shutil.move(str(src), str(cur))
    for f in list(ROOT.glob("*.command")) + list((ROOT / "scripts").glob("*.sh")):
        f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    restart()
    return {"installed": tag, "restarting": True}


def restart() -> None:
    """Start the new code: the start script stops this process and brings the app back up."""
    subprocess.Popen(["bash", str(ROOT / "scripts" / "start.sh"), "restart"], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, "WBB_NO_BROWSER": "1"})


# ---- one-click data load -------------------------------------------------------------------------------------------

def _load_paths() -> tuple[Path, Path]:
    d = get_settings().db_path.parent
    (d / "logs").mkdir(parents=True, exist_ok=True)
    return d / "load-data.pid", d / "logs" / "load-data.log"


def load_status() -> dict:
    pidfile, log = _load_paths()
    running = False
    if pidfile.is_file():
        try:
            os.kill(int(pidfile.read_text().strip()), 0)
            running = True
        except (OSError, ValueError):
            pidfile.unlink(missing_ok=True)
    tail = []
    if log.is_file():
        with log.open("rb") as f:
            f.seek(max(0, log.stat().st_size - 6000))
            tail = [ln for ln in f.read().decode("utf-8", "replace").splitlines() if ln.strip()][-12:]
    from app import api_watch
    from app.capabilities import BASIC, CAPABILITIES

    choices = [{"name": n, "label": CAPABILITIES[n]["label"], "what": CAPABILITIES[n]["what"]} for n in OPTIONAL]
    basic = [{"name": n, "label": CAPABILITIES[n]["label"], "what": CAPABILITIES[n]["what"]} for n in BASIC]
    return {"running": running, "log": tail, "started": log.is_file(), "synergy_configured": get_settings().synergy_configured,
            "prefs": prefs(), "basic": basic, "choices": choices, "api": api_watch.status()}


OPTIONAL = ["intl", "grassroots", "college", "pro"]     # what the picker offers on top of the basic set
SCOPES = {"full": "--full", "quick": "--quick", "update": "--update"}


def _prefs_path() -> Path:
    return get_settings().db_path.parent / "load-prefs.json"


def prefs() -> dict:
    """Which datasets this copy keeps, whether it updates itself, and when it last did."""
    from app.capabilities import BASIC

    try:
        p = json.loads(_prefs_path().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        p = {}
    extra = [d for d in p.get("datasets", OPTIONAL) if d in OPTIONAL]
    return {"datasets": [*BASIC, *extra], "optional": extra, "auto_days": int(p.get("auto_days", 7)),
            "last_update": p.get("last_update"), "last_scope": p.get("last_scope")}


def save_prefs(**changes) -> dict:
    cur = prefs()
    keep = {"datasets": cur["optional"], "auto_days": cur["auto_days"], "last_update": cur["last_update"], "last_scope": cur["last_scope"]}
    if "datasets" in changes:
        changes["datasets"] = [d for d in changes["datasets"] if d in OPTIONAL]
    _prefs_path().write_text(json.dumps({**keep, **changes}, indent=1))
    return prefs()


def start_load(scope: str = "full", datasets: list[str] | None = None) -> dict:
    """Start a download in the background. `full` and `quick` build seasons (resumable); `update` is the weekly check:
    the current season and anything with new games, with every finished season left as it is on disk."""
    if scope not in SCOPES:
        raise UpdateError("scope must be 'full', 'quick' or 'update'")
    if not get_settings().synergy_configured:
        raise UpdateError("Sign in to Synergy first.")
    st = load_status()
    if st["running"]:
        return st
    if datasets is not None:
        save_prefs(datasets=datasets)
    from datetime import datetime

    chosen = prefs()["datasets"]
    save_prefs(last_update=datetime.now().isoformat(timespec="seconds"), last_scope=scope)
    pidfile, log = _load_paths()
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": f"{backend}{os.pathsep}{os.environ.get('PYTHONPATH', '')}", "PYTHONUNBUFFERED": "1"}
    with log.open("w") as out:
        p = subprocess.Popen([sys.executable, "-m", "app.cli", "setup", SCOPES[scope], "--with", ",".join(chosen)], stdout=out,
                             stderr=subprocess.STDOUT, env=env, start_new_session=True)
    pidfile.write_text(str(p.pid))
    return load_status()


def auto_update_due(now=None) -> bool:
    """Has it been `auto_days` since the last download of any kind? (0 switches automatic updates off.)"""
    from datetime import datetime, timedelta

    p = prefs()
    if p["auto_days"] <= 0 or not get_settings().synergy_configured or not p["last_update"]:
        return False          # never before a first download: that one is the user's decision
    try:
        last = datetime.fromisoformat(p["last_update"])
    except ValueError:
        return False
    return (now or datetime.now()) - last >= timedelta(days=p["auto_days"])


def start_auto_updates(every_s: int = 1800) -> None:
    """While the app is running, check now and then whether the weekly update is due, and start it if so."""
    import threading
    import time

    def loop():
        time.sleep(120)        # let the app finish starting
        while True:
            try:
                if auto_update_due() and not load_status()["running"]:
                    start_load("update")
            except Exception as e:  # noqa: BLE001 - a failed check must never take the app down; the next one retries
                print(f"automatic update check failed: {type(e).__name__}: {e}")
            time.sleep(every_s)

    threading.Thread(target=loop, daemon=True, name="wbb-auto-update").start()
