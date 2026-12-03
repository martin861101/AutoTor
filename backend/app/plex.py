from pathlib import PurePosixPath
from xml.etree import ElementTree

import httpx


MEDIA_ROOTS = (PurePosixPath("/media/movies"), PurePosixPath("/media/series"))


def connect(server_url: str, token: str) -> httpx.AsyncClient:
    url = httpx.URL(server_url)
    if url.scheme not in {"http", "https"} or not url.host or url.userinfo or url.query or url.fragment:
        raise httpx.InvalidURL("Configure a valid HTTP or HTTPS Plex server URL.")
    return httpx.AsyncClient(
        base_url=url,
        headers={"X-Plex-Token": token, "Accept": "application/xml"},
        timeout=10.0,
        follow_redirects=False,
        trust_env=False,
    )


async def library_ids(client: httpx.AsyncClient) -> list[str]:
    response = await client.get("library/sections")
    response.raise_for_status()
    library_list = ElementTree.fromstring(response.content)
    if library_list.tag != "MediaContainer":
        raise ElementTree.ParseError("Unexpected Plex library list")

    ids = set()
    for section in library_list.findall("Directory"):
        key = section.get("key", "")
        if not (key.isascii() and key.isdecimal()):
            continue
        for location in section.findall("Location"):
            path = PurePosixPath(location.get("path", ""))
            if any(path.is_relative_to(root) for root in MEDIA_ROOTS):
                ids.add(key)
                break
    return sorted(ids)
