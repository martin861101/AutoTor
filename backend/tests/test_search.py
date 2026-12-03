from app.search import rank_results

def test_rank_quality_deduplicate_limit():
    rows = [{"title": f"Public film {i} 1080p", "hash": str(i), "seeds": i+1} for i in range(15)]
    rows += [{"title": "Public film 4K", "hash": "4k", "seeds": 999}, {**rows[14], "seeds": 50}]
    result = rank_results(rows, "1080p")
    assert len(result) == 10
    assert result[0]["seeds"] == 50
    assert len({r["hash"] for r in result}) == 10
    assert rank_results(rows, "2160p")[0]["hash"] == "4k"
