# Media library and Windows share storage

**Browse library** opens the files and folders on the mounted Movies and Series shares. Select a share, open folders, use **Up one folder**, and refresh the list as needed. The share cards show the SMB share address, mounted status, write access, free space, and used capacity. When the shares use one storage volume, their free space is shared.

The API uses the existing CIFS mounts at `/storage/movies` and `/storage/series`, bound from `/mnt/movies` and `/mnt/series`. Windows credentials belong in the host's existing SMB credentials file referenced by `/etc/fstab`; they are not stored in the frontend or this repository. The Windows account needs file and share permissions to list and delete media. There is no additional login form.

## Permanent deletion

Select **Delete** for a file or folder, review its share and path, check the confirmation, and select **Delete permanently**. Deleting a folder removes all of its contents. Files are deleted directly from the Windows share and are not moved to a recycle bin.

Before deletion, AutoTor checks that the item has not changed since listing and that the storage is still CIFS and writable. The share root cannot be deleted. Paths cannot escape the selected share, symbolic links cannot be browsed, and deletion does not follow links into other locations or cross into other mounted filesystems.

Items used by unfinished downloads or torrents currently being moved are blocked. Remove those torrents from the download queue before deleting their files. Associated completed torrents are removed from qBittorrent without asking qBittorrent to delete their other files, preventing the selected content from being downloaded again. A failed qBittorrent safety check blocks deletion.

Refresh Jellyfin after deleting media to update its library. A share or permission failure during a folder deletion may leave some contents undeleted; refresh the list before retrying.

## Update an installation

```bash
docker compose up -d --build --no-deps autotor-api autotor-web
```

No additional environment variables or SMB passwords are needed when the existing mounts are configured and writable.
