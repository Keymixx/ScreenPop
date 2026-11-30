"""One-click GitHub update checker and self-updater for ScreenPop.

Supports both `git clone` installations (`git pull --ff-only`) and GitHub ZIP downloads
(without Git installed, across Windows, Linux, and macOS) while preserving `.env` and `.venv/`.
"""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

from screenpop.bot import PROJECT_DIR

GITHUB_REPO = os.getenv("SCREENPOP_REPO", "Keymixx/ScreenPop").strip() or "Keymixx/ScreenPop"
GITHUB_BRANCH = os.getenv("SCREENPOP_BRANCH", "main").strip() or "main"
VERSION_FILE = PROJECT_DIR / ".screenpop_version"

# Local files and directories that must NEVER be overwritten during a ZIP update
PROTECTED_NAMES = {
    ".env",
    ".venv",
    "venv",
    ".git",
    "__pycache__",
    "cloudflared",
    "cloudflared.exe",
    ".screenpop_version",
}

# Legacy root files removed after restructuring into the `screenpop/` package
LEGACY_ROOT_FILES = {
    "bot.py",
    "pc_overlay.py",
    "updater.py",
    "test_shield.py",
    "start_bot.sh",
}

EXECUTABLE_SCRIPTS = {"start.sh", "install.sh"}


@dataclass
class UpdateInfo:
    available: bool
    remote_sha: str
    local_sha: str
    commit_message: str
    commit_date: str


def _no_window_kwargs() -> dict[str, object]:
    if sys.platform == "win32":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def get_local_sha() -> str:
    """Return the local commit SHA (from Git when available, otherwise from `.screenpop_version`)."""
    if (PROJECT_DIR / ".git").exists() and shutil.which("git"):
        try:
            res = subprocess.run(
                ["git", "-C", str(PROJECT_DIR), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                timeout=5,
                **_no_window_kwargs(),
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except Exception:
            pass

    if VERSION_FILE.exists():
        try:
            return VERSION_FILE.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return ""


def fetch_latest_commit() -> tuple[str, str, str]:
    """Query the public GitHub API and return `(sha, first_line_message, commit_date)`."""
    api_url = f"https://api.github.com/repos/{GITHUB_REPO}/commits/{GITHUB_BRANCH}"
    req = urllib.request.Request(
        api_url,
        headers={
            "User-Agent": "ScreenPop-Updater",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    sha = str(data.get("sha", "")).strip()
    commit = data.get("commit") or {}
    msg = str(commit.get("message", "")).splitlines()[0].strip() if commit.get("message") else ""
    date = str((commit.get("committer") or {}).get("date", ""))[:10]
    if not sha:
        raise RuntimeError("Invalid GitHub API response (missing commit SHA).")
    return sha, msg, date


def check_for_updates() -> UpdateInfo:
    """Compare the local revision against the latest commit on GitHub."""
    remote_sha, msg, date = fetch_latest_commit()
    local_sha = get_local_sha()
    available = (not local_sha) or (local_sha != remote_sha)
    return UpdateInfo(
        available=available,
        remote_sha=remote_sha,
        local_sha=local_sha,
        commit_message=msg,
        commit_date=date,
    )


def _update_via_git() -> bool:
    if not ((PROJECT_DIR / ".git").exists() and shutil.which("git")):
        return False
    res = subprocess.run(
        ["git", "-C", str(PROJECT_DIR), "pull", "--ff-only", "origin", GITHUB_BRANCH],
        capture_output=True,
        text=True,
        timeout=30,
        **_no_window_kwargs(),
    )
    return res.returncode == 0


def _update_via_zip(remote_sha: str) -> None:
    zip_url = f"https://github.com/{GITHUB_REPO}/archive/refs/heads/{GITHUB_BRANCH}.zip"
    tmp_dir = Path(tempfile.mkdtemp(prefix="screenpop-update-"))
    zip_path = tmp_dir / "update.zip"
    try:
        req = urllib.request.Request(zip_url, headers={"User-Agent": "ScreenPop-Updater"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            zip_path.write_bytes(resp.read())

        extract_dir = tmp_dir / "extracted"
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)

        roots = [p for p in extract_dir.iterdir() if p.is_dir()]
        if not roots:
            raise RuntimeError("Empty GitHub archive.")
        src_root = roots[0]

        for item in src_root.iterdir():
            if item.name in PROTECTED_NAMES:
                continue
            dest = PROJECT_DIR / item.name
            if item.is_dir():
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(item, dest)
            else:
                shutil.copy2(item, dest)
                if item.name in EXECUTABLE_SCRIPTS and sys.platform != "win32":
                    try:
                        dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                    except OSError:
                        pass

        # Clean up obsolete root files from older flat layouts
        for old_name in LEGACY_ROOT_FILES:
            old_path = PROJECT_DIR / old_name
            if old_path.is_file() and not (src_root / old_name).exists():
                try:
                    old_path.unlink()
                except OSError:
                    pass

        if remote_sha:
            VERSION_FILE.write_text(remote_sha + "\n", encoding="utf-8")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _sync_dependencies() -> None:
    """Install any newly added Python dependencies (e.g. yt-dlp) without overwriting system PySide6."""
    req_file = PROJECT_DIR / "requirements.txt"
    if not req_file.exists():
        return

    lines = [
        line.strip()
        for line in req_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not lines:
        return

    has_pyside = False
    try:
        import PySide6  # noqa: F401

        has_pyside = True
    except ImportError:
        pass

    packages = [p for p in lines if not (has_pyside and p.lower().startswith("pyside6"))]
    if not packages:
        return

    py_exe = Path(sys.executable)
    if sys.platform == "win32" and py_exe.name.lower() == "pythonw.exe":
        alt = py_exe.with_name("python.exe")
        if alt.exists():
            py_exe = alt

    res = subprocess.run(
        [str(py_exe), "-m", "pip", "install", "--quiet", *packages],
        capture_output=True,
        text=True,
        timeout=120,
        **_no_window_kwargs(),
    )
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()[-250:]
        raise RuntimeError(f"pip install failed: {err}")


def apply_update(log_cb=None) -> str:
    """Download the latest version from GitHub, synchronize Python dependencies, and return the installed SHA."""

    def emit(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    emit("Fetching latest version from GitHub...")
    remote_sha, commit_msg, _ = fetch_latest_commit()

    req_path = PROJECT_DIR / "requirements.txt"
    old_req = req_path.read_text(encoding="utf-8") if req_path.exists() else ""

    if _update_via_git():
        emit(f"Files updated via Git ({remote_sha[:7]}).")
    else:
        emit("Downloading GitHub archive...")
        _update_via_zip(remote_sha)
        emit(f"Files updated ({remote_sha[:7]}).")

    new_req = req_path.read_text(encoding="utf-8") if req_path.exists() else ""
    if new_req != old_req or not (PROJECT_DIR / ".venv").exists():
        emit("Updating Python dependencies...")
        _sync_dependencies()
    else:
        try:
            import yt_dlp  # noqa: F401
        except ImportError:
            emit("Installing new Python dependencies...")
            _sync_dependencies()

    if commit_msg:
        emit(f"Installed version: {remote_sha[:7]} — \"{commit_msg}\"")
    return remote_sha
