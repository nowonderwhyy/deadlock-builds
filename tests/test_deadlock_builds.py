"""Unit and integration tests for deadlock-builds."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest
import zstandard as zstd

from deadlock_builds.catalog import load_catalog
from deadlock_builds.codec import (
    DEFAULT_PASTE_BUILD_ID,
    decode_build,
    encode_build,
    normalize_build_spec,
)
from deadlock_builds.mcp_server import (
    decode_deadlock_build,
    encode_deadlock_build,
    lookup_deadlock_entities,
    validate_deadlock_build,
)
from deadlock_builds.murmur2 import DEADLOCK_MURMUR_SEED, ability_id, murmurhash2
from deadlock_builds.validator import validate_build


def _sample_spec() -> dict:
    return {
        "hero": "Lady Geist",
        "name": "Test Arctic Geist",
        "description": "Self-contained test build covering imbues, sell_priority, and AP order.",
        "tags": ["Spirit", "Crowd Control", "Essence Bomb"],
        "categories": [
            {
                "name": "Early Laning",
                "items": [
                    {"item": "Monster Rounds", "sell_priority": 90, "annotation": "Sell late"},
                    {"item": "Extra Spirit"},
                    {"item": "Extra Health"},
                    {"item": "Extra Stamina"},
                ],
            },
            {
                "name": "Mid & Late Core",
                "items": [
                    {"item": "Mystic Burst"},
                    {"item": "Arctic Blast"},
                    {"item": "Warp Stone"},
                    {"item": "Mercurial Magnum", "imbue": "Essence Bomb"},
                    {"item": "Stamina Mastery"},   # upgrades Extra Stamina
                    {"item": "Tankbuster"},        # upgrades Mystic Burst
                    {"item": "Spirit Burn"},
                ],
            },
            {
                "name": "Situational",
                "optional": True,
                "items": [
                    {"item": "Debuff Remover"},
                    {"item": "Curse"},
                ],
            },
        ],
        "ability_order": [
            "unlock:1",
            "unlock:3",
            "unlock:2",
            "unlock:4",
            "1:T1",
            "3:T1",
            "3:T2",
            "1:T2",
            "1:T3",
            "3:T3",
            "4:T1",
            "4:T2",
            "2:T1",
            "2:T2",
            "2:T3",
            "4:T3",
        ],
    }


def test_murmur2_known_vectors() -> None:
    assert DEADLOCK_MURMUR_SEED == 0x31415926
    assert ability_id("ability_blood_bomb") == 715325746
    assert ability_id("ability_life_drain") == 218284420
    assert ability_id("ability_blood_shards") == 3230530872
    assert ability_id("ability_health_swap") == 1307289689
    assert ability_id("upgrade_reduce_debuff_duration") == 3731635960
    assert ability_id("upgrade_glitch") == 2617435668
    assert murmurhash2(b"") == 3050872623


def test_catalog_resolution_and_legacy_aliases() -> None:
    cat = load_catalog()
    assert len(cat.heroes_by_id) >= 40
    assert len(cat.items_by_id) >= 150

    geist = cat.resolve_hero("Lady Geist")
    assert geist["id"] == 4
    assert cat.resolve_hero("hero_ghost")["id"] == 4

    assert cat.resolve_item("Debuff Remover")["id"] == 3731635960
    assert cat.resolve_item("Dispel Magic")["id"] == 3731635960
    assert cat.resolve_item("Curse")["id"] == 2617435668
    assert cat.resolve_item("Cursed Relic")["id"] == 2617435668

    assert cat.resolve_ability(1, hero_id=4)["name"] == "Essence Bomb"
    assert cat.resolve_ability("Malice", hero_id=4)["id"] == 3230530872


def test_encode_decode_round_trip() -> None:
    enc = encode_build(_sample_spec())
    code = enc["code"]
    assert code.startswith("KLUv")
    assert enc["bytes_raw"] < 3 * enc["bytes_zstd"]
    assert enc["validation"]["valid"] is True

    dec = decode_build(code)
    assert dec["hero_build_id"] == DEFAULT_PASTE_BUILD_ID
    assert dec["hero_id"] == 4
    assert dec["hero"] == "Lady Geist"
    assert len(dec["categories"]) == 3
    assert len(dec["ability_order"]) == 16
    assert dec["ability_order"][0]["action"] == "unlock"
    assert dec["ability_order"][-1]["action"] == "T3"
    assert dec["validation"]["valid"] is True

    # Component upgrades should deduct previous component cost & collapse slots
    qb = dec["validation"]["quickbuy_summary"]
    assert qb["auto_sold_early_items"] == ["Monster Rounds"]
    assert qb["sell_refund_souls"] == 400
    assert qb["core_final_slots"] == 8  # 11 listed - 2 upgrades (Extra Stamina, Mystic Burst) - 1 auto-sell (Monster Rounds)
    assert qb["core_actives"] == ["Arctic Blast", "Warp Stone"]

    # Check imbue resolved properly
    mid_items = dec["categories"][1]["items"]
    magnum = next(i for i in mid_items if i["name"] == "Mercurial Magnum")
    assert magnum["imbue_target_ability_id"] == 715325746
    assert magnum["imbue_target_name"] == "Essence Bomb"


def test_zstd_3x_ratio_guard_handles_repetitive_payload() -> None:
    spec = {
        "hero": "Lady Geist",
        "name": "Highly Repetitive Build",
        "description": "Repetitive text. " * 25,
        "categories": [
            {
                "name": f"Optional Note {idx}",
                "optional": True,
                "description": "Same long explanation over and over again. " * 10,
                "items": ["Extra Spirit"],
            }
            for idx in range(25)
        ],
    }
    enc = encode_build(spec)
    assert enc["bytes_raw"] < 3 * enc["bytes_zstd"]
    dec = decode_build(enc["code"])
    assert dec["hero"] == "Lady Geist"
    assert len(dec["categories"]) == 25


def test_decode_rejects_bad_prefix_or_overcompressed_payload() -> None:
    with pytest.raises(ValueError, match="KLUv"):
        decode_build("NOTKLUvAAAA")

    # Craft a tiny zstd payload that decompresses to > 3x its compressed size
    huge_raw = b"A" * 10000
    high_zst = zstd.ZstdCompressor(level=19, write_content_size=True).compress(huge_raw)
    assert len(huge_raw) > 3 * len(high_zst)
    bad_code = base64.b64encode(high_zst).decode("ascii")
    assert bad_code.startswith("KLUv")
    with pytest.raises(ValueError, match="3x"):
        decode_build(bad_code)


def test_validator_catches_slot_active_and_imbue_errors() -> None:
    cat = load_catalog()
    too_many_actives = {
        "hero": "Lady Geist",
        "name": "Too Many Actives & Slots",
        "categories": [
            {
                "name": "Core",
                "items": [
                    "Warp Stone",
                    "Arctic Blast",
                    "Majestic Leap",
                    "Knockdown",
                    "Curse",           # 5th active -> error
                    "Extra Spirit",
                    "Extra Health",
                    "Extra Charge",
                    "Sprint Boots",
                    "Monster Rounds",
                    "High-Velocity Rounds",
                    "Healing Rite",    # 6th active!
                    "Melee Lifesteal", # 13th slot -> error
                ],
            }
        ],
    }
    with pytest.raises(ValueError, match="validation"):
        encode_build(too_many_actives, cat, strict=True)

    enc_non_strict = encode_build(too_many_actives, cat, strict=False)
    errs = enc_non_strict["validation"]["errors"]
    assert any("13 slots" in e for e in errs)
    assert any("active items" in e for e in errs)

    # Zero hero_build_id must fail validate_build directly
    norm = normalize_build_spec(_sample_spec(), cat)
    norm["hero_build_id"] = 0
    val_zero = validate_build(norm, cat)
    assert not val_zero["valid"]
    assert any("hero_build_id" in e for e in val_zero["errors"])

    # Wrong hero's ability as imbue target must fail validate_build
    wrong_imbue = {
        "hero": "Lady Geist",
        "name": "Wrong Imbue",
        "categories": [
            {
                "name": "Core",
                "items": [{"item": "Mercurial Magnum", "imbue_target_ability_id": 491391007}],  # Infernus Napalm on Geist
            }
        ],
    }
    val_imb = validate_build(normalize_build_spec(wrong_imbue, cat), cat)
    assert not val_imb["valid"]
    assert any("signature ability" in e for e in val_imb["errors"])

    # Non-strict preserves numeric unknown item IDs while reporting error
    unknown_id_spec = {
        "hero": "Lady Geist",
        "name": "Legacy Build",
        "categories": [{"name": "Legacy", "items": [999999991]}],
    }
    res_unknown = encode_build(unknown_id_spec, cat, strict=False)
    assert not res_unknown["validation"]["valid"]
    assert any("999999991" in e for e in res_unknown["validation"]["errors"])


def test_mcp_tool_functions() -> None:
    lookup = lookup_deadlock_entities("Lady Geist", kind="heroes", limit=5)
    assert lookup["heroes"][0]["id"] == 4

    enc = encode_deadlock_build(_sample_spec())
    assert enc["code"].startswith("KLUv")
    assert json.loads(json.dumps(enc))["hero"] == "Lady Geist"

    dec = decode_deadlock_build(enc["code"])
    assert dec["name"] == "Test Arctic Geist"

    val_code = validate_deadlock_build(enc["code"])
    val_spec = validate_deadlock_build(_sample_spec())
    assert val_code["valid"] is True
    assert val_spec["valid"] is True
    assert val_code["quickbuy_summary"]["highest_milestones"]["spirit"] >= 9600
