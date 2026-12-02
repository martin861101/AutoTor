import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import library, main
from app.config import Settings
from app.library import LibraryError, delete_library_item, list_library
from app.qbittorrent import QBittorrentError
from app.storage import Destination, StorageStatus


@pytest.fixture
def share(tmp_path, monkeypatch):
    root = tmp_path / "share"
    root.mkdir()
    destination = Destination("movies", "Movies", str(root), "/downloads/movies", "media")
    monkeypatch.setattr(library, "validate_storage", lambda _destination, probe_write=True: StorageStatus(
        "movies", "Movies", "/downloads/movies", "media", mounted=True, writable=True,
    ))
    monkeypatch.setattr(library, "_is_media_mount", lambda _descriptor: True)
    return root, destination


def entry_for(destination, name, path=""):
    return next(item for item in list_library(destination, path)["entries"] if item["name"] == name)


def test_lists_folders_first_and_supports_nested_unicode_paths(share):
    root, destination = share
    (root / "z film.mkv").write_bytes(b"video")
    (root / "A Series é").mkdir()
    (root / "A Series é" / "Episode 1.mkv").write_bytes(b"episode")
    result = list_library(destination)
    assert [item["name"] for item in result["entries"]] == ["A Series é", "z film.mkv"]
    assert result["entries"][1]["size"] == 5
    nested = list_library(destination, "A Series é")
    assert nested["parent"] == ""
    assert nested["entries"][0]["path"] == "A Series é/Episode 1.mkv"


def test_hides_symlinks_and_temporary_write_probes(share, tmp_path):
    root, destination = share
    outside = tmp_path / "outside.mkv"
    outside.write_text("keep")
    (root / "link.mkv").symlink_to(outside)
    (root / ".autotor-write-check-test").write_text("probe")
    assert list_library(destination)["entries"] == []


def test_deletes_selected_file_and_preserves_other_files(share):
    root, destination = share
    (root / "movie.mkv").write_text("delete")
    (root / "other.mkv").write_text("keep")
    item = entry_for(destination, "movie.mkv")
    delete_library_item(destination, item["path"], item["version"])
    assert not (root / "movie.mkv").exists()
    assert (root / "other.mkv").read_text() == "keep"


def test_deletes_folder_without_following_nested_links(share, tmp_path):
    root, destination = share
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.mkv").write_text("keep")
    (root / "Show" / "Season 1").mkdir(parents=True)
    (root / "Show" / "Season 1" / "Episode.mkv").write_text("delete")
    (root / "Show" / "external").symlink_to(outside, target_is_directory=True)
    item = entry_for(destination, "Show")
    delete_library_item(destination, item["path"], item["version"])
    assert not (root / "Show").exists()
    assert (outside / "keep.mkv").read_text() == "keep"


@pytest.mark.parametrize("path", ["", "/", "..", "../outside", "/tmp/outside", "Show/../outside", "Show//file", "Show/./file", "..\\outside", "C:/Windows", "file:stream", "file\0"])
def test_cannot_delete_root_or_escape_share(share, path):
    root, destination = share
    (root / "keep.mkv").write_text("keep")
    with pytest.raises(LibraryError):
        delete_library_item(destination, path, "a" * 64)
    assert (root / "keep.mkv").read_text() == "keep"


def test_cannot_browse_or_delete_through_symlink(share, tmp_path):
    root, destination = share
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.mkv").write_text("keep")
    (root / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(LibraryError):
        list_library(destination, "link")
    with pytest.raises(LibraryError):
        delete_library_item(destination, "link/keep.mkv", "a" * 64)
    with pytest.raises(LibraryError) as error:
        delete_library_item(destination, "link", library._version(os.lstat(root / "link")))
    assert error.value.status_code == 403
    assert (outside / "keep.mkv").read_text() == "keep"


def test_rejects_item_that_changed_since_listing(share):
    root, destination = share
    (root / "movie.mkv").write_text("old")
    item = entry_for(destination, "movie.mkv")
    (root / "movie.mkv").write_text("new content")
    with pytest.raises(LibraryError) as error:
        delete_library_item(destination, item["path"], item["version"])
    assert error.value.status_code == 409
    assert (root / "movie.mkv").read_text() == "new content"


def test_fails_closed_when_share_is_not_mounted(share, monkeypatch):
    root, destination = share
    (root / "keep.mkv").write_text("keep")
    monkeypatch.setattr(library, "validate_storage", lambda *_args, **_kwargs: StorageStatus(
        "movies", "Movies", "/downloads/movies", "media", error="Storage is not mounted as CIFS or NTFS.",
    ))
    with pytest.raises(LibraryError) as error:
        delete_library_item(destination, "keep.mkv", "a" * 64)
    assert error.value.status_code == 503
    assert (root / "keep.mkv").exists()


def test_pinned_mount_is_rechecked_before_access(share, monkeypatch):
    root, destination = share
    (root / "keep.mkv").write_text("keep")
    monkeypatch.setattr(library, "_is_media_mount", lambda _descriptor: False)
    with pytest.raises(LibraryError) as error:
        delete_library_item(destination, "keep.mkv", "a" * 64)
    assert error.value.status_code == 409
    assert (root / "keep.mkv").exists()


def test_mount_descriptor_inspection_identifies_local_filesystem(tmp_path):
    descriptor = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert not library._is_media_mount(descriptor)
    finally:
        os.close(descriptor)


def test_refuses_other_filesystem_before_deleting(share):
    root, _destination = share
    (root / "keep.mkv").write_text("keep")
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with pytest.raises(LibraryError) as error:
            library._remove(descriptor, "keep.mkv", os.fstat(descriptor).st_dev + 1)
        assert error.value.status_code == 403
    finally:
        os.close(descriptor)
    assert (root / "keep.mkv").exists()


class FakeQB:
    def __init__(self):
        self.items = []
        self.actions = []
        self.fail = False

    async def torrents(self):
        if self.fail:
            raise QBittorrentError("qBittorrent API request failed.")
        return self.items

    async def action(self, action, hashes, delete_files=False):
        self.actions.append((action, hashes, delete_files))


@pytest.fixture
def api_client(share):
    root, destination = share
    qb = FakeQB()
    main.app.state.settings = Settings(movies_path=str(root), series_path=str(root))
    main.app.state.storage_holds = set()
    main.app.state.library_locks = {}
    main.app.dependency_overrides[main.get_qb] = lambda: qb
    client = TestClient(main.app, client=("127.0.0.1", 50000))
    yield client, qb, root, destination
    main.app.dependency_overrides.clear()


def delete_payload(destination, name):
    item = entry_for(destination, name)
    return {"path": item["path"], "version": item["version"], "confirm_delete": True}


def test_api_lists_shares_and_restricts_destination(api_client):
    client, _qb, root, _destination = api_client
    (root / "movie.mkv").write_text("video")
    for key in ["movies", "series"]:
        result = client.get(f"/api/library/{key}")
        assert result.status_code == 200
        assert result.json()["entries"][0]["name"] == "movie.mkv"
    assert client.get("/api/library/music").status_code == 422


def test_api_requires_explicit_confirmation(api_client):
    client, qb, root, destination = api_client
    (root / "movie.mkv").write_text("keep")
    payload = delete_payload(destination, "movie.mkv")
    payload["confirm_delete"] = False
    assert client.post("/api/library/movies/delete", json=payload).status_code == 422
    assert (root / "movie.mkv").exists() and not qb.actions


@pytest.mark.parametrize("progress,state", [(0.5, "downloading"), (0.5, "pausedDL"), (1, "moving")])
def test_api_blocks_items_used_by_unfinished_downloads(api_client, progress, state):
    client, qb, root, destination = api_client
    (root / "movie.mkv").write_text("keep")
    qb.items = [{"hash": "abc", "content_path": "/downloads/movies/movie.mkv", "progress": progress, "state": state}]
    response = client.post("/api/library/movies/delete", json=delete_payload(destination, "movie.mkv"))
    assert response.status_code == 409
    assert (root / "movie.mkv").exists() and not qb.actions


def test_api_removes_completed_torrent_record_and_only_selected_pack_file(api_client):
    client, qb, root, destination = api_client
    (root / "Pack").mkdir()
    (root / "Pack" / "movie.mkv").write_text("delete")
    (root / "Pack" / "other.mkv").write_text("keep")
    item = entry_for(destination, "movie.mkv", "Pack")
    qb.items = [{"hash": "abc", "content_path": "/downloads/movies/Pack", "progress": 1}]
    response = client.post("/api/library/movies/delete", json={"path": item["path"], "version": item["version"], "confirm_delete": True})
    assert response.status_code == 200 and response.json()["removed_torrents"] == 1
    assert qb.actions == [("delete", ["abc"], False)]
    assert not (root / "Pack" / "movie.mkv").exists()
    assert (root / "Pack" / "other.mkv").read_text() == "keep"


def test_api_matches_folder_downloads_without_confusing_similar_names(api_client):
    client, qb, root, destination = api_client
    (root / "Movie").mkdir()
    (root / "Movie" / "video.mkv").write_text("delete")
    qb.items = [
        {"hash": "abc", "content_path": "/downloads/movies/movie/video.mkv", "progress": 1},
        {"hash": "other", "content_path": "/downloads/movies/Movie-Other/video.mkv", "progress": 0.5},
    ]
    response = client.post("/api/library/movies/delete", json=delete_payload(destination, "Movie"))
    assert response.status_code == 200
    assert qb.actions == [("delete", ["abc"], False)]


def test_api_does_not_delete_when_torrent_safety_check_fails(api_client):
    client, qb, root, destination = api_client
    (root / "movie.mkv").write_text("keep")
    qb.fail = True
    assert client.post("/api/library/movies/delete", json=delete_payload(destination, "movie.mkv")).status_code == 502
    assert (root / "movie.mkv").exists()


def test_api_blocks_incomplete_filename_suffix(api_client):
    client, qb, root, destination = api_client
    (root / "movie.mkv.!qB").write_text("partial")
    qb.items = [{"hash": "abc", "content_path": "/downloads/movies/movie.mkv", "progress": 0.5}]
    response = client.post("/api/library/movies/delete", json=delete_payload(destination, "movie.mkv.!qB"))
    assert response.status_code == 409
    assert (root / "movie.mkv.!qB").exists() and not qb.actions


def test_api_checks_write_access_before_removing_torrent_records(api_client, monkeypatch):
    client, qb, root, destination = api_client
    (root / "movie.mkv").write_text("keep")
    payload = delete_payload(destination, "movie.mkv")
    qb.items = [{"hash": "abc", "content_path": "/downloads/movies/movie.mkv", "progress": 1}]
    monkeypatch.setattr(library, "validate_storage", lambda *_args, **_kwargs: StorageStatus(
        "movies", "Movies", "/downloads/movies", "media", mounted=True, writable=False, error="Permission denied",
    ))
    assert client.post("/api/library/movies/delete", json=payload).status_code == 503
    assert (root / "movie.mkv").exists() and not qb.actions


def test_library_is_restricted_to_trusted_networks(api_client):
    _client, _qb, _root, _destination = api_client
    client = TestClient(main.app, client=("203.0.113.10", 50000))
    assert client.get("/api/library/movies").status_code == 403
    assert client.post("/api/library/movies/delete", json={}).status_code == 403
