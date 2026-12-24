"""Automatic update tests."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from doc2ctx import update
from doc2ctx.update import (
    UpdateError,
    apply_update,
    build_pending_update,
    prepare_update,
)


class FakeResponse:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args) -> bool:
        return False

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            chunk = self.data[self.offset :]
            self.offset = len(self.data)
            return chunk
        chunk = self.data[self.offset : self.offset + size]
        self.offset += len(chunk)
        return chunk


def release_payload(
    version: str = "0.9.0",
    *,
    digest: str | None = None,
    asset_url: str | None = None,
    size: int = 1234,
    prerelease: bool = False,
    draft: bool = False,
) -> dict:
    tag = f"v{version}"
    wheel = f"doc2ctx-{version}-py3-none-any.whl"
    url = asset_url or f"{update.RELEASE_DOWNLOAD_PREFIX}{tag}/{wheel}"
    return {
        "tag_name": tag,
        "draft": draft,
        "prerelease": prerelease,
        "html_url": f"{update.RELEASES_PAGE_PREFIX}{tag}",
        "assets": [
            {
                "name": wheel,
                "browser_download_url": url,
                "digest": digest or ("sha256:" + "a" * 64),
                "size": size,
            }
        ],
    }


def pending_payload(version: str = "0.9.0") -> dict[str, str]:
    pending = build_pending_update(release_payload(version), "0.8.0")
    assert pending is not None
    return pending


def wheel_bytes(
    version: str = "0.9.0",
    *,
    metadata_version: str | None = None,
    extra: str | None = None,
) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            f"doc2ctx-{version}.dist-info/METADATA",
            "Metadata-Version: 2.1\n"
            "Name: doc2ctx\n"
            f"Version: {metadata_version or version}\n",
        )
        if extra is not None:
            archive.writestr(extra, b"x")
    return buffer.getvalue()


def write_state(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state), encoding="utf-8")


def read_state(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_build_pending_update_returns_newer_release() -> None:
    pending = build_pending_update(release_payload("0.9.0"), "0.8.0")

    assert pending == {
        "version": "0.9.0",
        "tag": "v0.9.0",
        "wheel_name": "doc2ctx-0.9.0-py3-none-any.whl",
        "asset_url": (
            "https://github.com/Muhaiminurrashid/doc2ctx/releases/download/"
            "v0.9.0/doc2ctx-0.9.0-py3-none-any.whl"
        ),
        "sha256": "a" * 64,
        "release_url": (
            "https://github.com/Muhaiminurrashid/doc2ctx/releases/tag/v0.9.0"
        ),
    }


@pytest.mark.parametrize("current", ["0.9.0", "0.10.0"])
def test_build_pending_update_ignores_current_or_older(current: str) -> None:
    assert build_pending_update(release_payload("0.9.0"), current) is None


@pytest.mark.parametrize(
    "release",
    [
        release_payload("0.9.0", prerelease=True),
        release_payload("0.9.0", draft=True),
        release_payload("0.9.0rc1"),
    ],
)
def test_build_pending_update_ignores_prereleases(release: dict) -> None:
    assert build_pending_update(release, "0.8.0") is None


@pytest.mark.parametrize(
    ("release", "message"),
    [
        (release_payload("0.9.0", digest="md5:abc"), "digest"),
        (
            release_payload("0.9.0", asset_url="https://evil.test/doc2ctx.whl"),
            "URL",
        ),
        (release_payload("0.9.0", size=update.MAX_WHEEL_BYTES + 1), "too large"),
        (
            {
                **release_payload("0.9.0"),
                "assets": [
                    {
                        "name": "doc2ctx-0.9.0-py3-none-any.whl",
                        "digest": "sha256:" + "a" * 64,
                    }
                ],
            },
            "URL",
        ),
        (
            {
                **release_payload("0.9.0"),
                "tag_name": "v00.9.0",
                "assets": [
                    {
                        "name": "doc2ctx-0.9.0-py3-none-any.whl",
                        "browser_download_url": (
                            "https://github.com/Muhaiminurrashid/doc2ctx/releases/"
                            "download/v00.9.0/doc2ctx-0.9.0-py3-none-any.whl"
                        ),
                        "digest": "sha256:" + "a" * 64,
                    }
                ],
            },
            "canonical",
        ),
        ({**release_payload("0.9.0"), "tag_name": "next"}, "tag"),
        ({**release_payload("0.9.0"), "assets": []}, "no wheel"),
        ({**release_payload("0.9.0"), "assets": "none"}, "no assets"),
    ],
)
def test_build_pending_update_rejects_unsafe_releases(
    release: dict, message: str
) -> None:
    with pytest.raises(UpdateError, match=message):
        build_pending_update(release, "0.8.0")


def test_build_pending_update_requires_digest() -> None:
    release = release_payload("0.9.0")
    release["assets"][0].pop("digest")

    with pytest.raises(UpdateError, match="sha256"):
        build_pending_update(release, "0.8.0")


def test_build_pending_update_rejects_invalid_versions() -> None:
    with pytest.raises(UpdateError, match="invalid version"):
        build_pending_update(release_payload("0.9.0"), "unknown")


def test_fetch_latest_release_parses_payload_and_headers() -> None:
    calls: list[tuple[object, float]] = []

    def opener(request, timeout):
        calls.append((request, timeout))
        return FakeResponse(json.dumps(release_payload()).encode("utf-8"))

    payload = update.fetch_latest_release(timeout=1.5, opener=opener)

    assert payload["tag_name"] == "v0.9.0"
    assert len(calls) == 1
    request, timeout = calls[0]
    assert request.full_url == update.RELEASES_API_URL
    assert request.get_header("User-agent") == update.USER_AGENT
    assert timeout == 1.5


def test_fetch_latest_release_rejects_bad_payloads() -> None:
    with pytest.raises(UpdateError, match="invalid"):
        update.fetch_latest_release(
            opener=lambda request, timeout: FakeResponse(b"not json")
        )
    with pytest.raises(UpdateError, match="invalid"):
        update.fetch_latest_release(opener=lambda request, timeout: FakeResponse(b"[]"))
    with pytest.raises(UpdateError, match="too large"):
        update.fetch_latest_release(
            opener=lambda request, timeout: FakeResponse(b"x" * 2_000_000)
        )


def test_prepare_update_schedules_newer_release(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    registered: list[Path] = []
    monkeypatch.setattr(update, "_register_apply", registered.append)

    notice = update._prepare_update(
        state_path,
        current_version="0.8.0",
        fetch_latest=release_payload,
        now=1000.0,
    )

    assert notice is None
    assert registered == [state_path]
    state = read_state(state_path)
    assert state["checked_at"] == 1000.0
    assert state["latest_version"] == "0.9.0"
    assert state["pending"]["version"] == "0.9.0"
    assert "check_error" not in state


def test_prepare_update_caches_no_update(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    calls = 0

    def fetch():
        nonlocal calls
        calls += 1
        return release_payload("0.8.0")

    update._prepare_update(
        state_path,
        current_version="0.8.0",
        fetch_latest=fetch,
        now=1000.0,
    )
    update._prepare_update(
        state_path,
        current_version="0.8.0",
        fetch_latest=lambda: pytest.fail("cache should be used"),
        now=1000.0 + 10,
    )

    assert calls == 1
    assert read_state(state_path)["pending"] is None


def test_prepare_update_refreshes_after_interval(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    registered: list[Path] = []
    monkeypatch.setattr(update, "_register_apply", registered.append)
    calls = 0

    def fetch():
        nonlocal calls
        calls += 1
        return release_payload("0.8.0" if calls == 1 else "0.9.0")

    update._prepare_update(
        state_path,
        current_version="0.8.0",
        fetch_latest=fetch,
        now=1000.0,
    )
    update._prepare_update(
        state_path,
        current_version="0.8.0",
        fetch_latest=fetch,
        now=1000.0 + update.CHECK_INTERVAL + 1,
    )

    assert calls == 2
    assert registered == [state_path]
    assert read_state(state_path)["checked_at"] == 1000.0 + update.CHECK_INTERVAL + 1


def test_prepare_update_handles_fetch_errors(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    registered: list[Path] = []
    monkeypatch.setattr(update, "_register_apply", registered.append)

    def fetch():
        raise OSError("offline")

    update._prepare_update(
        state_path,
        current_version="0.8.0",
        fetch_latest=fetch,
        now=1000.0,
    )

    state = read_state(state_path)
    assert state["pending"] is None
    assert "offline" in state["check_error"]
    assert state["checked_at"] == 1000.0
    assert registered == []


def test_prepare_update_records_invalid_newer_release(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    registered: list[Path] = []
    monkeypatch.setattr(update, "_register_apply", registered.append)
    release = release_payload("0.9.0")
    release["assets"][0].pop("digest")

    update._prepare_update(
        state_path,
        current_version="0.8.0",
        fetch_latest=lambda: release,
        now=1000.0,
    )

    state = read_state(state_path)
    assert state["pending"] is None
    assert "sha256" in state["check_error"]
    assert registered == []


def test_prepare_update_clears_outdated_pending(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    write_state(
        state_path,
        {"checked_at": 1000.0, "pending": pending_payload("0.9.0")},
    )
    registered: list[Path] = []
    monkeypatch.setattr(update, "_register_apply", registered.append)

    notice = update._prepare_update(
        state_path,
        current_version="0.9.0",
        fetch_latest=lambda: pytest.fail("fresh cache should be used"),
        now=1001.0,
    )

    assert notice is None
    assert read_state(state_path)["pending"] is None
    assert registered == []


def test_prepare_update_shows_update_notice_once(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    write_state(
        state_path,
        {
            "checked_at": 1000.0,
            "pending": None,
            "last_result": "updated",
            "installed_version": "0.9.0",
            "notified": False,
        },
    )
    monkeypatch.setattr(update, "_register_apply", lambda path: None)

    first = update._prepare_update(
        state_path,
        current_version="0.9.0",
        fetch_latest=lambda: pytest.fail("fresh cache should be used"),
        now=1001.0,
    )
    second = update._prepare_update(
        state_path,
        current_version="0.9.0",
        fetch_latest=lambda: pytest.fail("fresh cache should be used"),
        now=1002.0,
    )

    assert first == "doc2ctx updated to 0.9.0"
    assert second is None
    assert read_state(state_path)["notified"] is True


def test_prepare_update_disabled_does_nothing(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    monkeypatch.setattr(
        update, "_register_apply", lambda path: pytest.fail("should not register")
    )

    notice = update._prepare_update(
        state_path,
        current_version="0.8.0",
        fetch_latest=lambda: pytest.fail("should not fetch"),
        disabled=True,
    )

    assert notice is None
    assert not state_path.exists()


def test_prepare_update_public_opt_out(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DOC2CTX_NO_UPDATE", "1")

    assert prepare_update() is None
    assert prepare_update(disabled=True) is None


def test_prepare_update_public_skips_ci(monkeypatch) -> None:
    monkeypatch.delenv("DOC2CTX_NO_UPDATE", raising=False)
    monkeypatch.setenv("CI", "true")
    monkeypatch.setattr(
        update, "_state_path", lambda: pytest.fail("should not touch state")
    )

    assert prepare_update() is None


def test_editable_install_detection(monkeypatch) -> None:
    def install_direct_url(payload: str | None) -> None:
        monkeypatch.setattr(
            update.importlib.metadata,
            "distribution",
            lambda name: SimpleNamespace(read_text=lambda filename: payload),
        )

    install_direct_url('{"dir_info": {"editable": true}}')
    assert update._is_source_or_editable_install() is True

    install_direct_url('{"dir_info": {"editable": false}}')
    assert update._is_source_or_editable_install() is False

    install_direct_url(None)
    assert update._is_source_or_editable_install() is False

    install_direct_url("not json")
    assert update._is_source_or_editable_install() is False

    def missing(name):
        raise update.importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(update.importlib.metadata, "distribution", missing)
    assert update._is_source_or_editable_install() is True


def test_register_apply_only_once(monkeypatch) -> None:
    monkeypatch.setattr(update, "_pending_spawns", set())
    registered: list[tuple] = []
    monkeypatch.setattr(
        update.atexit, "register", lambda *args: registered.append(args)
    )
    state_path = Path("/tmp/doc2ctx-update-test.json")

    update._register_apply(state_path)
    update._register_apply(state_path)

    assert registered == [(update._spawn_apply, state_path)]


def test_spawn_apply_starts_detached_helper(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    state_path.write_text("{}", encoding="utf-8")
    calls: list[tuple[list[str], dict]] = []

    def popen(command, **kwargs):
        calls.append((command, kwargs))

    monkeypatch.setattr(update.subprocess, "Popen", popen)

    update._spawn_apply(state_path)

    assert len(calls) == 1
    command, kwargs = calls[0]
    assert command == [
        sys.executable,
        "-m",
        "doc2ctx.update",
        "--apply",
        str(state_path),
        "--wait-pid",
        str(os.getpid()),
    ]
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] is subprocess.DEVNULL
    assert kwargs["stderr"] is subprocess.DEVNULL
    assert kwargs["close_fds"] is True
    if os.name == "nt":
        assert "creationflags" in kwargs
    else:
        assert kwargs["start_new_session"] is True


def test_spawn_apply_skips_missing_state(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        update.subprocess, "Popen", lambda *a, **k: pytest.fail("should not spawn")
    )

    update._spawn_apply(tmp_path / "missing.json")


def test_wait_for_process_returns_for_invalid_pid(monkeypatch) -> None:
    monkeypatch.setattr(update.os, "kill", lambda *a: pytest.fail("should not probe"))

    update._wait_for_process(0)


def test_verify_wheel_accepts_valid_and_rejects_invalid(tmp_path) -> None:
    valid = tmp_path / "valid.whl"
    valid.write_bytes(wheel_bytes("0.9.0"))

    update._verify_wheel(valid, "0.9.0")

    wrong_version = tmp_path / "wrong.whl"
    wrong_version.write_bytes(wheel_bytes("0.9.0", metadata_version="0.8.0"))
    with pytest.raises(UpdateError, match="version"):
        update._verify_wheel(wrong_version, "0.9.0")

    unsafe = tmp_path / "unsafe.whl"
    unsafe.write_bytes(wheel_bytes("0.9.0", extra="../evil"))
    with pytest.raises(UpdateError, match="unsafe"):
        update._verify_wheel(unsafe, "0.9.0")

    invalid = tmp_path / "invalid.whl"
    invalid.write_bytes(b"not a zip")
    with pytest.raises(UpdateError, match="invalid"):
        update._verify_wheel(invalid, "0.9.0")

    missing = tmp_path / "missing.whl"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("other.txt", "x")
    missing.write_bytes(buffer.getvalue())
    with pytest.raises(UpdateError, match="missing"):
        update._verify_wheel(missing, "0.9.0")


def test_download_wheel_verifies_hash_and_metadata(tmp_path, monkeypatch) -> None:
    data = wheel_bytes("0.9.0")
    pending = pending_payload("0.9.0")
    pending["sha256"] = hashlib.sha256(data).hexdigest()
    calls: list[tuple[object, float]] = []

    def urlopen(request, timeout):
        calls.append((request, timeout))
        return FakeResponse(data)

    monkeypatch.setattr(update.urllib.request, "urlopen", urlopen)

    wheel = update._download_wheel(pending, tmp_path)

    assert wheel.read_bytes() == data
    assert wheel.parent == tmp_path
    assert len(calls) == 1
    request, timeout = calls[0]
    assert request.full_url == pending["asset_url"]
    assert timeout == update.DOWNLOAD_TIMEOUT
    wheel.unlink()


def test_download_wheel_rejects_bad_hash_and_cleans_up(tmp_path, monkeypatch) -> None:
    data = wheel_bytes("0.9.0")
    pending = pending_payload("0.9.0")
    pending["sha256"] = "b" * 64
    monkeypatch.setattr(
        update.urllib.request,
        "urlopen",
        lambda request, timeout: FakeResponse(data),
    )

    with pytest.raises(UpdateError, match="sha256"):
        update._download_wheel(pending, tmp_path)

    assert list(tmp_path.glob("*.whl")) == []


def test_download_wheel_rejects_metadata_mismatch(tmp_path, monkeypatch) -> None:
    data = wheel_bytes("0.9.0", metadata_version="0.8.0")
    pending = pending_payload("0.9.0")
    pending["sha256"] = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(
        update.urllib.request,
        "urlopen",
        lambda request, timeout: FakeResponse(data),
    )

    with pytest.raises(UpdateError, match="version"):
        update._download_wheel(pending, tmp_path)

    assert list(tmp_path.glob("*.whl")) == []


def test_download_wheel_rejects_oversized_file(tmp_path, monkeypatch) -> None:
    data = wheel_bytes("0.9.0")
    pending = pending_payload("0.9.0")
    pending["sha256"] = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(update, "MAX_WHEEL_BYTES", 10)
    monkeypatch.setattr(
        update.urllib.request,
        "urlopen",
        lambda request, timeout: FakeResponse(data),
    )

    with pytest.raises(UpdateError, match="too large"):
        update._download_wheel(pending, tmp_path)

    assert list(tmp_path.glob("*.whl")) == []


def test_install_command_prefers_pip_then_uv(tmp_path, monkeypatch) -> None:
    wheel = tmp_path / "doc2ctx.whl"
    monkeypatch.setattr(update.importlib.util, "find_spec", lambda name: object())

    command = update._install_command(wheel)

    assert command == [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--upgrade",
        "--disable-pip-version-check",
        "--no-input",
        str(wheel),
    ]

    monkeypatch.setattr(update.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr(update.shutil, "which", lambda name: "/usr/bin/uv")
    assert update._install_command(wheel) == [
        "/usr/bin/uv",
        "pip",
        "install",
        "--python",
        sys.executable,
        "--upgrade",
        str(wheel),
    ]

    monkeypatch.setattr(update.shutil, "which", lambda name: None)
    with pytest.raises(UpdateError, match="no package installer"):
        update._install_command(wheel)


def test_install_wheel_runs_installer_and_reports_failure(
    tmp_path, monkeypatch
) -> None:
    wheel = tmp_path / "doc2ctx.whl"
    calls: list[tuple[list[str], dict]] = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(update, "_install_command", lambda path: ["pip", str(path)])
    monkeypatch.setattr(update.subprocess, "run", run)

    update._install_wheel(wheel)

    assert calls[0][0] == ["pip", str(wheel)]
    assert calls[0][1]["capture_output"] is True
    assert calls[0][1]["text"] is True
    assert calls[0][1]["timeout"] == update.INSTALL_TIMEOUT
    assert calls[0][1]["check"] is False

    monkeypatch.setattr(
        update.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 1, "", "boom\n"),
    )
    with pytest.raises(UpdateError, match="boom"):
        update._install_wheel(wheel)

    def broken(command, **kwargs):
        raise OSError("no process")

    monkeypatch.setattr(update.subprocess, "run", broken)
    with pytest.raises(UpdateError, match="could not run"):
        update._install_wheel(wheel)


def test_apply_update_installs_and_marks_success(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    pending = pending_payload("0.9.0")
    write_state(state_path, {"checked_at": 1000.0, "pending": pending})
    wheel = tmp_path / "downloaded.whl"
    wheel.write_bytes(b"wheel")
    waits: list[int] = []
    installs: list[Path] = []

    monkeypatch.setattr(update, "_installed_version", lambda: "0.8.0")
    monkeypatch.setattr(
        update, "_wait_for_process", lambda pid, timeout=120.0: waits.append(pid)
    )

    def download(selected, directory):
        assert selected["version"] == "0.9.0"
        assert directory == tmp_path
        return wheel

    monkeypatch.setattr(update, "_download_wheel", download)
    monkeypatch.setattr(update, "_install_wheel", installs.append)

    result = apply_update(state_path, wait_pid=123)

    assert result == 0
    assert waits == [123]
    assert installs == [wheel]
    assert not wheel.exists()
    assert not (tmp_path / "update.lock").exists()
    state = read_state(state_path)
    assert state["pending"] is None
    assert state["last_result"] == "updated"
    assert state["previous_version"] == "0.8.0"
    assert state["installed_version"] == "0.9.0"
    assert state["notified"] is False
    assert "last_error" not in state
    assert "update failed" not in (tmp_path / "update.log").read_text(encoding="utf-8")


def test_apply_update_skips_already_installed(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    pending = pending_payload("0.9.0")
    write_state(state_path, {"pending": pending})
    monkeypatch.setattr(update, "_installed_version", lambda: "0.9.0")
    monkeypatch.setattr(
        update, "_download_wheel", lambda *args: pytest.fail("should not download")
    )

    result = apply_update(state_path)

    assert result == 0
    assert read_state(state_path)["pending"] is None


def test_apply_update_records_failure(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    pending = pending_payload("0.9.0")
    write_state(state_path, {"pending": pending})
    monkeypatch.setattr(update, "_installed_version", lambda: "0.8.0")

    def download(selected, directory):
        raise UpdateError("network down")

    monkeypatch.setattr(update, "_download_wheel", download)

    result = apply_update(state_path)

    assert result == 1
    assert not (tmp_path / "update.lock").exists()
    state = read_state(state_path)
    assert state["pending"] is None
    assert state["last_result"] == "failed"
    assert state["last_error"] == "network down"
    assert "update failed: network down" in (tmp_path / "update.log").read_text(
        encoding="utf-8"
    )


def test_apply_update_respects_active_lock(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    pending = pending_payload("0.9.0")
    write_state(state_path, {"pending": pending})
    lock = tmp_path / "update.lock"
    lock.write_text("other\n", encoding="utf-8")
    monkeypatch.setattr(
        update, "_download_wheel", lambda *args: pytest.fail("should not download")
    )

    result = apply_update(state_path)

    assert result == 0
    assert lock.exists()
    assert read_state(state_path)["pending"] == pending


def test_apply_update_replaces_stale_lock(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    pending = pending_payload("0.9.0")
    write_state(state_path, {"pending": pending})
    lock = tmp_path / "update.lock"
    lock.write_text("old\n", encoding="utf-8")
    old = time.time() - update.LOCK_STALE_SECONDS - 1
    os.utime(lock, (old, old))
    wheel = tmp_path / "downloaded.whl"
    wheel.write_bytes(b"wheel")
    monkeypatch.setattr(update, "_installed_version", lambda: "0.8.0")
    monkeypatch.setattr(update, "_download_wheel", lambda pending, directory: wheel)
    monkeypatch.setattr(update, "_install_wheel", lambda path: None)

    result = apply_update(state_path)

    assert result == 0
    assert not lock.exists()
    assert read_state(state_path)["last_result"] == "updated"


def test_apply_update_clears_invalid_pending(tmp_path, monkeypatch) -> None:
    state_path = tmp_path / "update.json"
    pending = pending_payload("0.9.0")
    pending["sha256"] = "bad"
    write_state(state_path, {"pending": pending})
    monkeypatch.setattr(
        update, "_download_wheel", lambda *args: pytest.fail("should not download")
    )

    result = apply_update(state_path)

    assert result == 0
    assert read_state(state_path)["pending"] is None


def test_main_parses_arguments(monkeypatch, tmp_path) -> None:
    calls: list[tuple[Path, int | None]] = []
    state_path = tmp_path / "update.json"

    def fake_apply(path, *, wait_pid=None):
        calls.append((path, wait_pid))
        return 0

    monkeypatch.setattr(update, "apply_update", fake_apply)

    assert update.main(["--apply", str(state_path)]) == 0
    assert update.main(["--apply", str(state_path), "--wait-pid", "321"]) == 0
    assert calls == [(state_path, None), (state_path, 321)]
    assert update.main([]) == 1
    assert update.main(["--apply", str(state_path), "--wait-pid", "x"]) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("asset_url", "https://evil.test/doc2ctx.whl"),
        ("wheel_name", "other.whl"),
        ("tag", "v1.0.0"),
        ("sha256", "not-a-digest"),
        ("version", "0.9.0rc1"),
    ],
)
def test_validate_pending_rejects_tampered_fields(field: str, value: str) -> None:
    pending = pending_payload("0.9.0")
    pending[field] = value

    with pytest.raises(UpdateError):
        update._validate_pending(pending)


def test_update_module_runs_as_helper(tmp_path) -> None:
    state_path = tmp_path / "update.json"
    write_state(state_path, {"pending": None})

    result = subprocess.run(
        [sys.executable, "-m", "doc2ctx.update", "--apply", str(state_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0
