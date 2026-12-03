"""Search public, authorised Torznab-compatible indexes."""
import asyncio
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse, urljoin, quote, parse_qsl, urlencode, urlsplit, urlunsplit
from html.parser import HTMLParser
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
    kind: Literal["auto", "torznab", "json", "html"] = "auto"
    query_param: str = Field(default="q", min_length=1, max_length=80)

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
            raise HTTPException(422, "Use a valid public search endpoint.")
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

def normalize_row(row, source):
    if not isinstance(row, dict):
        return None
    try:
        title = row.get("title", "").strip()
        magnet = validate_magnet(row.get("magnet", ""))
        seeds = int(row.get("seeders", 0))
        size = max(0, int(row.get("size", 0) or 0))
        page = urljoin(source.url, row.get("page") or "") if row.get("page") else ""
        parsed = urlparse(page)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
            page = ""
        if not title or seeds < 1:
            return None
        return dict(title=title, magnet=magnet, hash=magnet_info_hash(magnet),
                    seeds=seeds, size=size, source=source.label, page=page)
    except (ValueError, TypeError, AttributeError):
        return None

class StructuredHTML(HTMLParser):
    """Explicit provider metadata contract; no site-specific scraping."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.recognized = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-torrent-result" in a:
            self.recognized = True
            self.rows.append({k: a.get("data-" + k) for k in
                              ("title", "magnet", "seeders", "size", "page")})
        if "data-torrent-results" in a:
            self.recognized = True

def decode_results(body, source):
    kind = source.kind
    if kind == "auto":
        prefix = body.lstrip().lower()
        kind = "json" if prefix.startswith((b"{", b"[")) else "html" if prefix.startswith((b"<!doctype html", b"<html", b"<div", b"<section")) else "torznab"
    if kind == "torznab":
        return parse_results(body, source), kind
    if kind == "json":
        data = json.loads(body)
        rows = data.get("results") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise ValueError("Expected JSON results array")
    else:
        parser = StructuredHTML()
        parser.feed(body.decode("utf-8", errors="replace"))
        if not parser.recognized:
            raise ValueError("HTML provider does not expose supported result metadata")
        rows = parser.rows
    return [item for row in rows if (item := normalize_row(row, source)) is not None], kind

def request_url(source, query):
    parts = urlsplit(source.url)
    params = dict(parse_qsl(parts.query, keep_blank_values=True))
    params[source.query_param] = query
    if source.kind in ("auto", "torznab"):
        params.setdefault("t", "search")
    return urlunsplit(parts._replace(query=urlencode(params)))

def diagnostic(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        return f"Provider returned HTTP {exc.response.status_code}."
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "Provider timed out."
    if isinstance(exc, FetchError):
        return "URL blocked, host unavailable, or response exceeds size limit."
    if isinstance(exc, httpx.HTTPError):
        return "Could not connect to provider."
    return "Unsupported or malformed response. Check source type and provider metadata."

async def search_source(source, query):
    url = request_url(source, query)
    await validate_public_url(url)
    async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client:
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            body = await _read_limited(response, 2_000_000)
    return decode_results(body, source)

class Probe(BaseModel):
    source: Source
    query: str = Field(default="test", min_length=1, max_length=200)

@router.post("/test")
async def test_source(payload: Probe):
    try:
        rows, kind = await asyncio.wait_for(search_source(payload.source, payload.query), 20)
        return {"ok": True, "kind": kind, "count": len(rows)}
    except (FetchError, httpx.HTTPError, ValueError, ET.ParseError, TimeoutError) as exc:
        return {"ok": False, "error": diagnostic(exc)}

@router.post("")
async def search(payload: Search):
    configured = [s for s in read_sources() if s.enabled]
    if not configured:
        raise HTTPException(422, "Configure an enabled search source first.")
    async def run(source):
        try:
            rows, _ = await asyncio.wait_for(search_source(source, payload.query.strip()), 20)
            return rows, None
        except (FetchError, httpx.HTTPError, ValueError, ET.ParseError, TimeoutError) as exc:
            return [], {"source": source.label, "error": diagnostic(exc)}
    responses = await asyncio.gather(*(run(s) for s in configured))
    return {"results": rank_results([item for rows, _ in responses for item in rows], payload.quality),
            "errors": [error for _, error in responses if error]}
