import hashlib
import os
import stat
from contextlib import ExitStack, contextmanager

from .storage import Destination, is_media_mount, validate_storage


class LibraryError(RuntimeError):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


def _parts(path: str, allow_root: bool = False) -> list[str]:
    if not path and allow_root:
        return []
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts) or any(character in path for character in "\\\0:"):
        raise LibraryError("Choose a file or folder inside Movies or Series.")
    return parts


def _open_directory(name: str, parent: int | None, device: int | None = None) -> int:
    descriptor = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent)
    if device is not None and os.fstat(descriptor).st_dev != device:
        os.close(descriptor)
        raise LibraryError("Other mounted filesystems cannot be accessed through the library.", 403)
    return descriptor


def _is_media_mount(descriptor: int) -> bool:
    # Inspect the pinned directory's mount, even if the host path is remounted.
    with open(f"/proc/self/fdinfo/{descriptor}", encoding="utf-8") as info:
        mount_id = next(line.split()[1] for line in info if line.startswith("mnt_id:"))
    with open("/proc/self/mountinfo", encoding="utf-8") as info:
        for line in info:
            left, separator, right = line.partition(" - ")
            if separator and left.split()[0] == mount_id:
                filesystem, source, _options = right.split(maxsplit=2)
                return is_media_mount(filesystem, source)
    return False


@contextmanager
def _directory(destination: Destination, parts: list[str], require_write: bool = False):
    status = validate_storage(destination, probe_write=require_write)
    if not status.mounted or (require_write and not status.writable):
        raise LibraryError(status.error or "The media storage is unavailable.", 503)
    try:
        with ExitStack() as stack:
            descriptor = _open_directory(destination.host_path, None)
            stack.callback(os.close, descriptor)
            device = os.fstat(descriptor).st_dev
            if not _is_media_mount(descriptor) or device != os.stat(destination.host_path).st_dev:
                raise LibraryError("The media mount changed. Refresh the library and try again.", 409)
            for part in parts:
                descriptor = _open_directory(part, descriptor, device)
                stack.callback(os.close, descriptor)
            yield descriptor, device
    except FileNotFoundError as exc:
        raise LibraryError("This file or folder no longer exists. Refresh the library.", 404) from exc
    except PermissionError as exc:
        raise LibraryError("The media storage denied access. Check its file and folder permissions.", 403) from exc
    except (NotADirectoryError, IsADirectoryError) as exc:
        raise LibraryError("The selected path is no longer a folder, or is a symbolic link.", 409) from exc
    except OSError as exc:
        raise LibraryError("The media storage could not complete this operation. Refresh and try again.", 503) from exc


def _version(details: os.stat_result) -> str:
    values = (details.st_dev, details.st_ino, details.st_mode, details.st_size, details.st_mtime_ns, details.st_ctime_ns)
    return hashlib.sha256(repr(values).encode()).hexdigest()


def _checked_item(parent: int, name: str, device: int, version: str) -> os.stat_result:
    details = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if details.st_dev != device or not (stat.S_ISREG(details.st_mode) or stat.S_ISDIR(details.st_mode)):
        raise LibraryError("Only files and folders in the selected library can be deleted.", 403)
    if _version(details) != version:
        raise LibraryError("This item changed since it was listed. Refresh the library before deleting it.", 409)
    return details


def list_library(destination: Destination, path: str = "") -> dict:
    parts = _parts(path, allow_root=True)
    entries = []
    with _directory(destination, parts) as (directory, device):
        with os.scandir(directory) as children:
            for child in children:
                if child.name.startswith(".autotor-write-check-"):
                    continue
                try:
                    details = child.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                is_directory = stat.S_ISDIR(details.st_mode)
                if details.st_dev != device or not (is_directory or stat.S_ISREG(details.st_mode)):
                    continue
                entries.append({
                    "name": child.name,
                    "path": "/".join([*parts, child.name]),
                    "type": "folder" if is_directory else "file",
                    "size": None if is_directory else details.st_size,
                    "modified": details.st_mtime,
                    "version": _version(details),
                })
    entries.sort(key=lambda entry: (entry["type"] != "folder", entry["name"].casefold()))
    return {"destination": destination.key, "label": destination.label, "path": path,
            "parent": "/".join(parts[:-1]) if parts else None, "entries": entries}


def check_delete(destination: Destination, path: str, version: str) -> None:
    parts = _parts(path)
    with _directory(destination, parts[:-1], require_write=True) as (parent, device):
        _checked_item(parent, parts[-1], device, version)


def _remove(parent: int, name: str, device: int) -> None:
    details = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if details.st_dev != device:
        raise LibraryError("Folders containing another mounted filesystem cannot be deleted.", 403)
    if stat.S_ISDIR(details.st_mode):
        directory = _open_directory(name, parent, device)
        try:
            with os.scandir(directory) as children:
                names = [child.name for child in children]
            for child in names:
                _remove(directory, child, device)
        finally:
            os.close(directory)
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if current.st_ino != details.st_ino or current.st_dev != device:
            raise LibraryError("The folder changed during deletion. Refresh the library.", 409)
        os.rmdir(name, dir_fd=parent)
    elif stat.S_ISREG(details.st_mode) or stat.S_ISLNK(details.st_mode):
        # Unlink nested links themselves; never follow them to another location.
        os.unlink(name, dir_fd=parent)
    else:
        raise LibraryError("Only files and folders can be deleted from the library.", 403)


def delete_library_item(destination: Destination, path: str, version: str) -> None:
    parts = _parts(path)
    with _directory(destination, parts[:-1], require_write=True) as (parent, device):
        _checked_item(parent, parts[-1], device, version)
        _remove(parent, parts[-1], device)
