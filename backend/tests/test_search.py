from app.search import rank_results

def test_rank_quality_deduplicate_limit():
    rows = [{"title": f"Public film {i} 1080p", "hash": str(i), "seeds": i+1} for i in range(15)]
    rows += [{"title": "Public film 4K", "hash": "4k", "seeds": 999}, {**rows[14], "seeds": 50}]
    result = rank_results(rows, "1080p")
    assert len(result) == 10
    assert result[0]["seeds"] == 50
    assert len({r["hash"] for r in result}) == 10
    assert rank_results(rows, "2160p")[0]["hash"] == "4k"


from app.search import Source, decode_results, request_url
import json
import pytest

def test_json_and_structured_html():
    source = Source(label="Public archive", url="https://example.org/api")
    magnet = "magnet:?xt=urn:btih:" + "a"*40
    row = dict(title="Open film 1080p", magnet=magnet, seeders=12, size=100, page="/film")
    rows, kind = decode_results(json.dumps({"results":[row]}).encode(), source)
    assert kind == "json" and rows[0]["seeds"] == 12
    assert rows[0]["page"] == "https://example.org/film"
    html = f'<html><div data-torrent-result data-title="Open film" data-magnet="{magnet}" data-seeders="12"></div></html>'
    rows, kind = decode_results(html.encode(), source)
    assert kind == "html" and len(rows) == 1

def test_unsupported_html():
    with pytest.raises(ValueError):
        decode_results(b"<html>Ordinary page</html>", Source(label="Archive", url="https://example.org"))

def test_query_preserves_existing_parameters():
    source = Source(label="Archive", url="https://example.org/api?category=film", kind="json", query_param="search")
    assert request_url(source, "open film") == "https://example.org/api?category=film&search=open+film"
