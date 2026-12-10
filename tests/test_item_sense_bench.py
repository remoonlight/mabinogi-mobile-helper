from mm_assist.perception.item_sense import iter_tier_items



def test_iter_tier_items_count():
    rows = iter_tier_items()
    assert len(rows) >= 40
    assert len(rows) == len({(r["skill_id"], r["name"]) for r in rows})
    assert any(r["skill_id"] == "daily" and r["name"] == "水井" for r in rows)
