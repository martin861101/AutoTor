from pathlib import Path

import pytest

from app import storage
from app.storage import Destination, StorageError, StorageStatus, ensure_storage, mount_details, validate_storage


def test_mount_validation_uses_most_specific_mount(tmp_path: Path):
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        "1 0 0:1 / / rw - ext4 /dev/root rw\n"
        "2 1 0:2 / /storage/series rw - cifs //server/Series rw\n",
        encoding="utf-8",
    )
    assert mount_details("/storage/series/show", str(mountinfo)) == ("cifs", "//server/Series")


def test_storage_requires_an_explicit_mount(tmp_path: Path):
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text("1 0 0:1 / / rw - ext4 /dev/root rw\n", encoding="utf-8")
    assert mount_details("/storage/series", str(mountinfo), exact=True) is None

    mountinfo.write_text(
        "1 0 0:1 / / rw - ext4 /dev/root rw\n"
        "2 1 0:2 / /storage/series rw - fuseblk /dev/sdb3 rw\n",
        encoding="utf-8",
    )
    assert mount_details("/storage/series", str(mountinfo), exact=True) == ("fuseblk", "/dev/sdb3")


@pytest.mark.parametrize("filesystem,source", [("cifs", "//server/Series"), ("ext4", "/dev/local")])
def test_mount_validation_uses_mount_covering_automount(tmp_path: Path, filesystem: str, source: str):
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        "1 0 0:1 / / rw - ext4 /dev/root rw\n"
        "2 1 0:2 / /storage/series rw - autofs systemd-1 rw\n"
        f"3 2 0:3 / /storage/series rw - {filesystem} {source} rw\n",
        encoding="utf-8",
    )
    assert mount_details("/storage/series", str(mountinfo)) == (filesystem, source)


@pytest.mark.parametrize("filesystem,source", [("cifs", "//server/Series"), ("fuseblk", "/dev/sdb3")])
def test_storage_accesses_directory_before_inspection(tmp_path: Path, monkeypatch, filesystem, source):
    destination = Destination("series", "Series", str(tmp_path), "/downloads/series", "plex")
    activated = False
    scandir = storage.os.scandir

    def activate(path):
        nonlocal activated
        activated = True
        return scandir(path)

    def details(_path, *, exact):
        assert activated and exact
        return filesystem, source

    monkeypatch.setattr(storage.os, "scandir", activate)
    monkeypatch.setattr(storage, "mount_details", details)
    status = validate_storage(destination)
    assert status.mounted and status.writable and status.error is None
    assert not list(tmp_path.iterdir())


def test_storage_rejects_local_directory_without_writing(tmp_path: Path, monkeypatch):
    destination = Destination("series", "Series", str(tmp_path), "/downloads/series", "plex")
    monkeypatch.setattr(storage, "mount_details", lambda _path, *, exact: ("ext4", "/dev/root"))
    status = validate_storage(destination)
    assert not status.mounted and not status.writable
    assert status.error == "Storage is not mounted as CIFS or NTFS."
    assert not list(tmp_path.iterdir())


def test_ensure_storage_checks_capacity(monkeypatch):
    destination = Destination("series", "Series", "/storage/series", "/downloads/series", "plex")
    monkeypatch.setattr(
        storage,
        "validate_storage",
        lambda _destination: StorageStatus("series", "Series", "/downloads/series", "plex", True, True, 100, 1000),
    )
    with pytest.raises(StorageError, match="enough"):
        ensure_storage(destination, required_bytes=60, reserved_bytes=50)
