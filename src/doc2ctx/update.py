"""Automatic updates from GitHub releases."""

from __future__ import annotations

import atexit
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from packaging.version import InvalidVersion, Version

from . import __version__

REPOSITORY = "Muhaiminurrashid/doc2ctx"
RELEASES_API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASE_DOWNLOAD_PREFIX = f"https://github.com/{REPOSITORY}/releases/download/"
RELEASES_PAGE_PREFIX = f"https://github.com/{REPOSITORY}/releases/tag/"
CHECK_INTERVAL = 24 * 60 * 60
CHECK_TIMEOUT = 2.0
DOWNLOAD_TIMEOUT = 30.0
INSTALL_TIMEOUT = 300.0
MAX_RELEASE_BYTES = 1_000_000
MAX_WHEEL_BYTES = 50 * 1024 * 1024
LOCK_STALE_SECONDS = 10 * 60
USER_AGENT = f"doc2ctx/{__version__}"
_DIGEST_PATTERN = re.compile(r"^sha256:([0-9a-f]{64})$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")

_pending_spawns: set[Path] = set()


class UpdateError(RuntimeError):
    """Raised when an automatic update cannot be prepared or applied."""


def _cache_root() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
        return root / "doc2ctx" / "Cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "doc2ctx"
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "doc2ctx"


def _state_path() -> Path:
    prefix = os.path.realpath(sys.prefix)
    if os.name == "nt":
        prefix = os.path.normcase(prefix)
    key = hashlib.sha256(prefix.encode("utf-8")).hexdigest()[:16]
    return _cache_root() / "update" / key / "update.json"


def _env_disabled() -> bool:
    value = os.environ.get("DOC2CTX_NO_UPDATE", "").strip().lower()
    return bool(value) and value not in ("0", "false", "no", "off")


def _is_source_or_editable_install() -> bool:
    try:
        distribution = importlib.metadata.distribution("doc2ctx")
        raw = distribution.read_text("direct_url.json")
    except (importlib.metadata.PackageNotFoundError, OSError):
        return True
    if not raw:
        return False
    try:
        data = json.loads(raw)
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False
    dir_info = data.get("dir_info")
    return isinstance(dir_info, dict) and bool(dir_info.get("editable"))


def _skip_environment() -> bool:
    if os.environ.get("CI", "").strip():
        return True
    return _is_source_or_editable_install()


def _version(value: object) -> Version:
    if not isinstance(value, str):
        raise UpdateError(f"invalid version: {value!r}")
    try:
        return Version(value)
    except InvalidVersion as exc:
        raise UpdateError(f"invalid version: {value!r}") from exc


def _is_newer(candidate: object, current: object) -> bool:
    try:
        return _version(candidate) > _version(current)
    except UpdateError:
        return False


def _load_state(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temp_path.write_text(
            json.dumps(state, indent=2, sort_keys=True), encoding="utf-8"
        )
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def _log(state_path: Path, message: str) -> None:
    try:
        log_path = state_path.parent / "update.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except OSError:
        pass


def build_pending_update(
    release: dict[str, Any], current_version: str
) -> dict[str, str] | None:
    """Return an installable update from a GitHub release payload."""
    if release.get("draft") or release.get("prerelease"):
        return None
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise UpdateError("release tag is missing or invalid")
    version = _version(tag[1:])
    current = _version(current_version)
    if version <= current:
        return None
    if version.is_prerelease or version.is_devrelease:
        return None
    version_text = str(version)
    if tag != f"v{version_text}":
        raise UpdateError(f"release tag is not canonical: {tag}")
    wheel_name = f"doc2ctx-{version_text}-py3-none-any.whl"
    expected_url = f"{RELEASE_DOWNLOAD_PREFIX}{tag}/{wheel_name}"
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("release has no assets")
    asset = next(
        (
            item
            for item in assets
            if isinstance(item, dict) and item.get("name") == wheel_name
        ),
        None,
    )
    if asset is None:
        raise UpdateError(f"release {tag} has no wheel")
    if asset.get("browser_download_url") != expected_url:
        raise UpdateError(f"unexpected wheel URL for {tag}")
    digest = asset.get("digest")
    if not isinstance(digest, str):
        raise UpdateError(f"release {tag} wheel has no sha256 digest")
    match = _DIGEST_PATTERN.fullmatch(digest)
    if match is None:
        raise UpdateError(f"release {tag} wheel has an invalid digest")
    size = asset.get("size")
    if isinstance(size, int) and size > MAX_WHEEL_BYTES:
        raise UpdateError(f"release {tag} wheel is too large")
    release_url = release.get("html_url")
    if not isinstance(release_url, str) or not release_url.startswith(
        RELEASES_PAGE_PREFIX
    ):
        release_url = f"{RELEASES_PAGE_PREFIX}{tag}"
    return {
        "version": version_text,
        "tag": tag,
        "wheel_name": wheel_name,
        "asset_url": expected_url,
        "sha256": match.group(1),
        "release_url": release_url,
    }


def fetch_latest_release(
    url: str = RELEASES_API_URL,
    *,
    timeout: float = CHECK_TIMEOUT,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    open_url = urllib.request.urlopen if opener is None else opener
    with open_url(request, timeout=timeout) as response:
        data = response.read(MAX_RELEASE_BYTES + 1)
    if len(data) > MAX_RELEASE_BYTES:
        raise UpdateError("release metadata is too large")
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UpdateError("release metadata is invalid") from exc
    if not isinstance(payload, dict):
        raise UpdateError("release metadata is invalid")
    return payload


def _validate_pending(pending: dict[str, Any]) -> dict[str, str]:
    version_raw = pending.get("version")
    tag = pending.get("tag")
    wheel_name = pending.get("wheel_name")
    asset_url = pending.get("asset_url")
    sha256 = pending.get("sha256")
    if not all(
        isinstance(value, str)
        for value in (version_raw, tag, wheel_name, asset_url, sha256)
    ):
        raise UpdateError("pending update is incomplete")
    version = _version(version_raw)
    version_text = str(version)
    if version_text != version_raw:
        raise UpdateError("pending update version is not canonical")
    if version.is_prerelease or version.is_devrelease:
        raise UpdateError("pending update is a prerelease")
    if tag != f"v{version_text}":
        raise UpdateError("pending update tag does not match version")
    if wheel_name != f"doc2ctx-{version_text}-py3-none-any.whl":
        raise UpdateError("pending update wheel name is invalid")
    if asset_url != f"{RELEASE_DOWNLOAD_PREFIX}{tag}/{wheel_name}":
        raise UpdateError("pending update URL is invalid")
    if _SHA256_PATTERN.fullmatch(sha256) is None:
        raise UpdateError("pending update digest is invalid")
    release_url = pending.get("release_url")
    if not isinstance(release_url, str) or not release_url.startswith(
        RELEASES_PAGE_PREFIX
    ):
        release_url = f"{RELEASES_PAGE_PREFIX}{tag}"
    return {
        "version": version_text,
        "tag": tag,
        "wheel_name": wheel_name,
        "asset_url": asset_url,
        "sha256": sha256,
        "release_url": release_url,
    }


def _valid_pending(
    state: dict[str, Any], current_version: str
) -> dict[str, str] | None:
    raw = state.get("pending")
    if not isinstance(raw, dict):
        return None
    try:
        pending = _validate_pending(raw)
    except UpdateError:
        return None
    if not _is_newer(pending["version"], current_version):
        return None
    return pending


def _refresh_state(
    state: dict[str, Any],
    current_version: str,
    timestamp: float,
    fetch_latest: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    updated = dict(state)
    updated["checked_at"] = timestamp
    updated["pending"] = None
    release: dict[str, Any] | None = None
    try:
        release = fetch_latest()
        pending = build_pending_update(release, current_version)
    except Exception as exc:
        updated["check_error"] = str(exc) or exc.__class__.__name__
        return updated
    updated.pop("check_error", None)
    updated["pending"] = pending
    tag = release.get("tag_name")
    if isinstance(tag, str):
        updated["latest_version"] = tag.removeprefix("v")
    return updated


def _consume_notice(
    state: dict[str, Any], state_path: Path, current_version: str
) -> str | None:
    if state.get("last_result") != "updated" or state.get("notified"):
        return None
    installed = state.get("installed_version")
    state["notified"] = True
    _save_state(state_path, state)
    if isinstance(installed, str) and installed == current_version:
        return f"doc2ctx updated to {installed}"
    return None


def _register_apply(state_path: Path) -> None:
    if state_path in _pending_spawns:
        return
    _pending_spawns.add(state_path)
    atexit.register(_spawn_apply, state_path)


def _prepare_update(
    state_path: Path,
    *,
    current_version: str,
    fetch_latest: Callable[[], dict[str, Any]],
    disabled: bool = False,
    now: float | None = None,
) -> str | None:
    if disabled:
        return None
    timestamp = time.time() if now is None else now
    state = _load_state(state_path)
    notice = _consume_notice(state, state_path, current_version)
    checked_at = state.get("checked_at")
    fresh = (
        isinstance(checked_at, (int, float))
        and 0 <= timestamp - float(checked_at) < CHECK_INTERVAL
    )
    if not fresh:
        state = _refresh_state(state, current_version, timestamp, fetch_latest)
        _save_state(state_path, state)
    pending = _valid_pending(state, current_version)
    if pending is None and state.get("pending") is not None:
        state["pending"] = None
        _save_state(state_path, state)
    if pending is not None:
        _register_apply(state_path)
    return notice


def prepare_update(*, disabled: bool = False) -> str | None:
    """Schedule a background update when a newer GitHub release is available."""
    try:
        if disabled or _env_disabled() or _skip_environment():
            return None
        return _prepare_update(
            _state_path(),
            current_version=__version__,
            fetch_latest=fetch_latest_release,
        )
    except Exception as exc:
        try:
            _log(_state_path(), f"update check failed: {exc}")
        except Exception:
            pass
        return None


def _wait_for_process(pid: int, timeout: float = 120.0) -> None:
    if pid <= 0 or pid == os.getpid():
        return
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)
        if handle:
            try:
                ctypes.windll.kernel32.WaitForSingleObject(handle, int(timeout * 1000))
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        return
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            pass
        time.sleep(0.2)


def _spawn_apply(state_path: Path) -> None:
    if not state_path.exists():
        return
    command = [
        sys.executable,
        "-m",
        "doc2ctx.update",
        "--apply",
        str(state_path),
        "--wait-pid",
        str(os.getpid()),
    ]
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen(command, **kwargs)
    except OSError as exc:
        _log(state_path, f"could not start update helper: {exc}")


def _installed_version() -> str:
    try:
        return importlib.metadata.version("doc2ctx")
    except importlib.metadata.PackageNotFoundError:
        return __version__


def _verify_wheel(path: Path, version: str) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if any(
                name.startswith("/")
                or ".." in Path(name).parts
                or "\\" in name
                or (len(name) > 1 and name[1] == ":")
                for name in names
            ):
                raise UpdateError("wheel contains unsafe paths")
            metadata_names = [
                name
                for name in names
                if name.startswith("doc2ctx-") and name.endswith(".dist-info/METADATA")
            ]
            if len(metadata_names) != 1:
                raise UpdateError("wheel metadata is missing or ambiguous")
            metadata = archive.read(metadata_names[0]).decode("utf-8", errors="replace")
    except (OSError, zipfile.BadZipFile) as exc:
        raise UpdateError("downloaded wheel is invalid") from exc
    for line in metadata.splitlines():
        if line.lower().startswith("version:"):
            if line.split(":", 1)[1].strip() != version:
                raise UpdateError("wheel version does not match release")
            return
    raise UpdateError("wheel metadata has no version")


def _download_wheel(pending: dict[str, str], directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        pending["asset_url"],
        headers={
            "Accept": "application/octet-stream",
            "User-Agent": USER_AGENT,
        },
    )
    temp = tempfile.NamedTemporaryFile(
        "wb",
        dir=directory,
        prefix=f"doc2ctx-{pending['version']}-",
        suffix=".whl",
        delete=False,
    )
    path = Path(temp.name)
    digest = hashlib.sha256()
    size = 0
    try:
        with (
            temp,
            urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT) as response,
        ):
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_WHEEL_BYTES:
                    raise UpdateError("downloaded wheel is too large")
                digest.update(chunk)
                temp.write(chunk)
        if digest.hexdigest() != pending["sha256"]:
            raise UpdateError("downloaded wheel failed sha256 verification")
        _verify_wheel(path, pending["version"])
        return path
    except Exception:
        path.unlink(missing_ok=True)
        raise


def _install_command(wheel: Path) -> list[str]:
    if importlib.util.find_spec("pip") is not None:
        return [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--upgrade",
            "--disable-pip-version-check",
            "--no-input",
            str(wheel),
        ]
    uv = shutil.which("uv")
    if uv is not None:
        return [
            uv,
            "pip",
            "install",
            "--python",
            sys.executable,
            "--upgrade",
            str(wheel),
        ]
    raise UpdateError("no package installer is available for automatic updates")


def _install_wheel(wheel: Path) -> None:
    command = _install_command(wheel)
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=INSTALL_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateError(f"could not run installer: {exc}") from exc
    if result.returncode != 0:
        lines = (result.stderr or result.stdout or "").strip().splitlines()
        detail = lines[-1] if lines else "no installer output"
        raise UpdateError(f"installer failed: {detail}")


def _acquire_lock(lock_path: Path) -> bool:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            try:
                age = time.time() - lock_path.stat().st_mtime
                if age > LOCK_STALE_SECONDS:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            return False
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(f"{os.getpid()}\n")
        return True
    return False


def _release_lock(lock_path: Path) -> None:
    try:
        owner = lock_path.read_text(encoding="utf-8").strip()
        if owner == str(os.getpid()):
            lock_path.unlink(missing_ok=True)
    except OSError:
        pass


def apply_update(state_path: Path, *, wait_pid: int | None = None) -> int:
    """Install the pending wheel recorded in ``state_path``."""
    if wait_pid is not None:
        _wait_for_process(wait_pid)
    lock_path = state_path.parent / "update.lock"
    try:
        acquired = _acquire_lock(lock_path)
    except OSError as exc:
        _log(state_path, f"could not acquire update lock: {exc}")
        return 1
    if not acquired:
        return 0
    wheel_path: Path | None = None
    try:
        state = _load_state(state_path)
        raw = state.get("pending")
        pending: dict[str, str] | None = None
        if isinstance(raw, dict):
            try:
                pending = _validate_pending(raw)
            except UpdateError:
                pending = None
        current_version = _installed_version()
        if pending is None or not _is_newer(pending["version"], current_version):
            if "pending" in state:
                state["pending"] = None
                _save_state(state_path, state)
            return 0
        wheel_path = _download_wheel(pending, state_path.parent)
        _install_wheel(wheel_path)
        state["pending"] = None
        state["last_result"] = "updated"
        state["previous_version"] = current_version
        state["installed_version"] = pending["version"]
        state["installed_at"] = time.time()
        state["notified"] = False
        state.pop("last_error", None)
        _save_state(state_path, state)
        _log(state_path, f"updated doc2ctx {current_version} -> {pending['version']}")
        return 0
    except Exception as exc:
        state = _load_state(state_path)
        state["pending"] = None
        state["last_result"] = "failed"
        state["last_error"] = str(exc)
        state["failed_at"] = time.time()
        try:
            _save_state(state_path, state)
        except OSError:
            pass
        _log(state_path, f"update failed: {exc}")
        return 1
    finally:
        if wheel_path is not None:
            wheel_path.unlink(missing_ok=True)
        _release_lock(lock_path)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 2 and args[0] == "--apply":
        return apply_update(Path(args[1]))
    if len(args) == 4 and args[0] == "--apply" and args[2] == "--wait-pid":
        try:
            wait_pid = int(args[3])
        except ValueError:
            return 1
        return apply_update(Path(args[1]), wait_pid=wait_pid)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
