import json
import numpy as np

from mm_assist.config import ROOT
from mm_assist.perception import process_sense as mod


def test_catalog_targets_and_chains():
    metal = {r["name"] + "|" + str(r.get("variant") or "") for r in mod.recipes_for_facility("metal")}
    wood = {r["name"] for r in mod.recipes_for_facility("wood")}
    cloth = {r["name"] for r in mod.recipes_for_facility("cloth")}
    assert "合金鋼錠|鋼錠" in metal
    assert "鋼錠|" in metal
    assert "鐵錠|iron_ore" in metal
    assert "鐵錠|ore" not in metal
    assert wood == {"高級木材", "木材+", "木材"}
    assert cloth == {"高級布料+", "高級布料", "布料+", "布料"}
    assert any(r.get("target") for r in mod.recipes_for_facility("metal") if r["name"] == "合金鋼錠")
    assert any(r.get("target") for r in mod.recipes_for_facility("wood") if r["name"] == "高級木材")
    assert any(r.get("target") for r in mod.recipes_for_facility("cloth") if r["name"] == "高級布料")
    for fid in mod.HUB_CARD_IDS:
        assert fid in ("metal", "wood", "leather", "cloth", "medicine", "food")
    assert mod.RECIPE_FACILITIES == ("metal", "wood", "cloth", "medicine", "food")
    med = {r["name"] for r in mod.recipes_for_facility("medicine")}
    assert med == {"淨淨蘑菇汁液", "淨淨蘑菇孢子", "增幅蘑菇汁液", "增幅蘑菇孢子",
                   "咻咻蘑菇汁液", "咻咻蘑菇孢子", "傷痕花粉末",
                   '火苗結晶','冰霜結晶','電氣結晶','光輝結晶','封印結晶'}
    assert any(r.get("target") for r in mod.recipes_for_facility("medicine") if r["name"] == "淨淨蘑菇汁液")
    forbidden = json.dumps(
        json.loads((ROOT / "knowledge/templates/process/catalog.json").read_text(encoding="utf-8")),
        ensure_ascii=False,
    )
    assert "特殊鋼錠" not in forbidden
    assert "高級木材+" not in forbidden
    assert "process_metal_鐵錠_ore" not in {
        r["id"] for r in mod.recipes_for_facility("metal")
    }



def test_locate_process_recipe_missing_page():
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    out = mod.locate_process_recipe(img, facility="wood", name="高級木材")
    assert out["ok"] is False
    assert out["error"] == "memory_unavailable"



def test_iron_need_variant():
    img = np.zeros((80, 80, 3), dtype=np.uint8)
    out = mod.locate_process_recipe(img, facility="metal", name="鐵錠")
    assert out["ok"] is False
    assert out["error"] == "need_variant"
    assert mod.recipe_click_variant("鐵錠") == "iron_ore"
    assert mod.recipe_click_variant("鋼錠") is None



def test_detect_facility_unknown_and_half_and_mismatch():
    from test_native_recipe_page import current_view
    blank=np.zeros((1440,1920,3),dtype=np.uint8)
    unknown=mod.detect_facility_page(blank)
    assert unknown['ok'] is False and unknown['error']=='memory_unavailable'
    half=mod.detect_facility_page(np.zeros((400,48,3),dtype=np.uint8))
    assert half['ok'] is False and half['error']=='half_window'
    wrong=mod.detect_facility_page(blank,expected='wood',memory_view=current_view('facility').mmml_view)
    assert wrong['ok'] is False and wrong['error']=='wrong_facility'
