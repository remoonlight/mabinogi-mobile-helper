import pytest
from mm_assist.jobs.hud_entries import entry_by_id,load_main_hud_catalog,validate_main_hud_catalog


def test_catalog_loads_seven_entries():
    cat = load_main_hud_catalog()
    ids = [e["id"] for e in cat["entries"]]
    assert ids == ["menu", "bag", "avatar", "craft", "map", "combat", "stop"]
    validate_main_hud_catalog(cat)
    for entry in cat["entries"]:
        locator = entry["locator"]
        assert locator["detector"] in {"template", "stop_shape"}
        assert locator["maturity"] in {"calibration", "accepted"}
    for eid in ("menu", "bag", "craft", "map"):
        assert entry_by_id(cat, eid)["kind"] == "page_entry"
    assert entry_by_id(cat, "avatar")["kind"] == "observe_only"


def test_catalog_rejects_entry_without_locator():
    cat = load_main_hud_catalog()
    cat["entries"][0].pop("locator")
    with pytest.raises(ValueError, match="locator"):
        validate_main_hud_catalog(cat)


def test_catalog_rejects_accepted_missing_template():
    cat = load_main_hud_catalog()
    cat["entries"][0]["locator"]["maturity"] = "accepted"
    cat["entries"][0]["locator"]["template"] = "knowledge/templates/hud_entries/missing.png"
    with pytest.raises(ValueError, match="accepted template 不存在"):
        validate_main_hud_catalog(cat)


def test_unknown_entry_rejected():
    cat = load_main_hud_catalog()
    with pytest.raises(KeyError, match="未知入口"):
        entry_by_id(cat, "nerys")
