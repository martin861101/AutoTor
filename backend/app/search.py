"""Search public, authorised Torznab-compatible indexes."""
import asyncio
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from .fetcher import validate_public_url, _read_limited, FetchError
from .magnet import validate_magnet, magnet_info_hash, MagnetError

router = APIRouter(prefix="/api/search")
STORE = Path(os.environ.get("AUTOTOR_SEARCH_CONFIG", "/app/search-data/sources.json"))
NS = "{http://torznab.com/schemas/2015/feed}"

class Source(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=1, max_length=2048)
    enabled: bool = True

class Sources(BaseModel):
    sources: list[Source] = Field(max_length=30)

class Search(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    quality: Literal["any", "480p", "720p", "1080p", "2160p"] = "1080p"

def read_sources():
    if not STORE.exists():
        return []
    return Sources.model_validate_json(STORE.read_text()).sources

@router.get("/sources")
def sources():
    return {"sources": read_sources()}

@router.put("/sources")
async def save_sources(payload: Sources):
    for source in payload.sources:
        try:
            await validate_public_url(source.url)
        except (FetchError, ValueError):
            raise HTTPException(422, "Use a valid public Torznab endpoint.")
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=STORE.parent, delete=False) as file:
        file.write(payload.model_dump_json())
        name = file.name
    os.replace(name, STORE)
    return payload

def parse_results(body, source):
    if b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
        raise ValueError("Unsupported XML")
    root = ET.fromstring(body)
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("Expected Torznab RSS")
    results = []
    for item in root.findall("./channel/item"):
        attrs = {a.get("name"): a.get("value") for a in item.findall(NS + "attr")}
        title = item.findtext("title", "").strip()
        magnet = attrs.get("magneturl") or item.findtext("link", "")
        try:
            magnet = validate_magnet(magnet)
            seeds = int(attrs.get("seeders") or 0)
            size = max(0, int(item.findtext("size") or attrs.get("size") or 0))
        except (ValueError, MagnetError):
            continue
        if not title or seeds < 1:
            continue
        page = item.findtext("comments") or item.findtext("guid") or ""
        parsed = urlparse(page)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
            page = ""
        results.append(dict(title=title, magnet=magnet, hash=magnet_info_hash(magnet),
                            seeds=seeds, size=size, source=source.label, page=page))
    return results

def rank_results(results, quality):
    unique = {}
    for item in sorted(results, key=lambda x: (-x["seeds"], x["title"].casefold(), x["hash"])):
        pattern = r"(?<![a-z0-9])(?:2160p|4k)(?![a-z0-9])" if quality == "2160p" else rf"(?<![a-z0-9]){quality}(?![a-z0-9])"
        if quality != "any" and not re.search(pattern, item["title"], re.I):
            continue
        unique.setdefault(item["hash"], item)
    return list(unique.values())[:10]

async def search_source(source, query):
    await validate_public_url(source.url)
    async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client:
        async with client.stream("GET", source.url, params={"t": "search", "q": query}) as response:
            response.raise_for_status()
            body = await _read_limited(response, 2_000_000)
    return parse_results(body, source)

@router.post("")
async def search(payload: Search):
    configured = [s for s in read_sources() if s.enabled]
    if not configured:
        raise HTTPException(422, "Configure an enabled Torznab source first.")
    async def run(source):
        try:
            return await asyncio.wait_for(search_source(source, payload.query.strip()), 20), None
        except (FetchError, httpx.HTTPError, ValueError, ET.ParseError, TimeoutError):
            return [], {"source": source.label, "error": "Search failed or unsupported feed."}
    responses = await asyncio.gather(*(run(s) for s in configured))
    return {"results": rank_results([item for rows, _ in responses for item in rows], payload.quality),
            "errors": [error for _, error in responses if error]}
