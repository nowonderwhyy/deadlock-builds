"""Extract live Deadlock heroes, abilities, items, and build tags from Steam VPKs."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import re
import struct
import time
from typing import Any

import keyvalues3 as kv3

from .murmur2 import ability_id

TIER_COSTS = {
    "EModTier_1": 800,
    "EModTier_2": 1600,
    "EModTier_3": 3200,
    "EModTier_4": 6400,
    "EModTier_5": 0,
}

TIER_NUMS = {
    "EModTier_1": 1,
    "EModTier_2": 2,
    "EModTier_3": 3,
    "EModTier_4": 4,
    "EModTier_5": 5,
}

SLOT_NAMES = {
    "EItemSlotType_WeaponMod": "weapon",
    "EItemSlotType_Armor": "vitality",
    "EItemSlotType_Tech": "spirit",
}

DEFAULT_ALIASES = {
    "debuff remover": "Dispel Magic",
    "curse": "Cursed Relic",
}


def find_deadlock_citadel_dir(explicit_dir: str | Path | None = None) -> Path:
    """Locate Deadlock's game/citadel directory from an explicit path or Steam libraries."""
    if explicit_dir:
        cand = Path(explicit_dir)
        if (cand / "pak01_dir.vpk").is_file():
            return cand
        if (cand / "game" / "citadel" / "pak01_dir.vpk").is_file():
            return cand / "game" / "citadel"
        raise FileNotFoundError(f"Could not find pak01_dir.vpk under {cand}")

    candidates: list[Path] = []
    if os.name == "nt":
        steam_roots = [
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Steam",
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Steam",
        ]
    else:
        home = Path.home()
        steam_roots = [
            home / ".local" / "share" / "Steam",
            home / ".steam" / "steam",
            home / "Library" / "Application Support" / "Steam",
        ]

    for root in steam_roots:
        candidates.append(root / "steamapps" / "common" / "Deadlock" / "game" / "citadel")
        lib_vdf = root / "steamapps" / "libraryfolders.vdf"
        if lib_vdf.is_file():
            txt = lib_vdf.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
                lib = Path(m.group(1).replace("\\\\", "\\"))
                candidates.append(lib / "steamapps" / "common" / "Deadlock" / "game" / "citadel")

    for cand in candidates:
        if (cand / "pak01_dir.vpk").is_file():
            return cand

    raise FileNotFoundError("Deadlock installation not found; pass --deadlock-dir explicitly.")


def _read_vpk_entries(vpk_dir: Path, targets: set[str]) -> dict[str, bytes]:
    """Read specific file paths from a Source 2 VPK directory."""
    found: dict[str, bytes] = {}
    base_prefix = vpk_dir.name.replace("_dir.vpk", "")

    with vpk_dir.open("rb") as f:
        sig, ver, _tree_sz = struct.unpack("<3I", f.read(12))
        if sig != 0x55AA1234 or ver != 2:
            raise ValueError(f"Unsupported VPK header in {vpk_dir}")
        f.seek(28)

        def read_z() -> str:
            buf = bytearray()
            while True:
                ch = f.read(1)
                if not ch or ch == b"\x00":
                    return buf.decode("utf-8", errors="replace")
                buf.extend(ch)

        while True:
            ext = read_z()
            if not ext:
                break
            while True:
                path = read_z()
                if not path:
                    break
                while True:
                    name = read_z()
                    if not name:
                        break
                    _crc, preload, arch, off, length, _term = struct.unpack("<IHHIIH", f.read(18))
                    pre = f.read(preload) if preload else b""
                    full = f"{path}/{name}.{ext}" if path != " " else f"{name}.{ext}"
                    if full in targets:
                        payload = pre
                        if arch != 0x7FFF and length > 0:
                            arch_path = vpk_dir.parent / f"{base_prefix}_{arch:03d}.vpk"
                            with arch_path.open("rb") as af:
                                af.seek(off)
                                payload += af.read(length)
                        found[full] = payload
                        if len(found) == len(targets):
                            return found
    return found


def _decode_vdata_blob(raw: bytes) -> dict[str, Any]:
    """Extract and parse the KV3 DATA block from a compiled Source 2 .vdata_c payload."""
    _file_size, _hdr_ver, _res_ver, blk_off, blk_cnt = struct.unpack_from("<IHHII", raw, 0)
    for i in range(blk_cnt):
        p = 8 + blk_off + i * 12
        tag = raw[p : p + 4].decode("ascii", errors="ignore")
        rel_off, sz = struct.unpack_from("<II", raw, p + 4)
        if tag == "DATA":
            abs_off = p + 4 + rel_off
            parsed = kv3.read(io.BytesIO(raw[abs_off : abs_off + sz]))
            if hasattr(parsed, "value"):
                parsed = parsed.value
            if not isinstance(parsed, dict):
                raise ValueError("Unexpected non-dict DATA block in vdata")
            return parsed
    raise ValueError("Missing DATA block in vdata payload")


def _parse_localization_tokens(path: Path) -> dict[str, str]:
    tokens: dict[str, str] = {}
    if not path.is_file():
        return tokens
    text = path.read_text(encoding="utf-8", errors="ignore")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        m = re.match(r'\s*"([^"]+)"\s+"([^"]*)"', line)
        if m:
            tokens[m.group(1)] = m.group(2)
    return tokens


def extract_catalog_from_citadel(citadel_dir: str | Path | None = None) -> dict[str, Any]:
    """Extract heroes, signature abilities, shop items, and build tags from Deadlock files."""
    cdir = find_deadlock_citadel_dir(citadel_dir)
    vpk_files = _read_vpk_entries(
        cdir / "pak01_dir.vpk",
        {"scripts/heroes.vdata_c", "scripts/abilities.vdata_c"},
    )
    heroes_vdata = _decode_vdata_blob(vpk_files["scripts/heroes.vdata_c"])
    abilities_vdata = _decode_vdata_blob(vpk_files["scripts/abilities.vdata_c"])

    loc_root = cdir / "resource" / "localization"
    hero_tokens = _parse_localization_tokens(
        loc_root / "citadel_gc_hero_names" / "citadel_gc_hero_names_english.txt"
    )
    mod_tokens = _parse_localization_tokens(
        loc_root / "citadel_gc_mod_names" / "citadel_gc_mod_names_english.txt"
    )
    ability_tokens = _parse_localization_tokens(
        loc_root / "citadel_heroes" / "citadel_heroes_english.txt"
    )
    main_tokens = _parse_localization_tokens(
        loc_root / "citadel_main" / "citadel_main_english.txt"
    )

    heroes: list[dict[str, Any]] = []
    abilities_by_key: dict[str, dict[str, Any]] = {}

    for key, val in heroes_vdata.items():
        if not isinstance(val, dict) or "m_HeroID" not in val:
            continue
        if key in ("hero_base", "hero_targetdummy"):
            continue
        if bool(val.get("m_bDisabled")) or bool(val.get("m_bInDevelopment")):
            continue
        hero_id = int(val["m_HeroID"])
        display_name = (
            hero_tokens.get(f"{key}:n")
            or hero_tokens.get(f"Steam_RP_{key}")
            or hero_tokens.get(key)
            or key
        )
        bound = val.get("m_mapBoundAbilities") or {}
        sig_list: list[dict[str, Any]] = []
        for slot_idx in range(1, 5):
            ab_key = bound.get(f"ESlot_Signature_{slot_idx}")
            if not isinstance(ab_key, str) or not ab_key:
                continue
            ab_id = ability_id(ab_key)
            ab_name = ability_tokens.get(ab_key) or ab_key
            sig_entry = {
                "slot": slot_idx,
                "key": ab_key,
                "id": ab_id,
                "name": ab_name,
            }
            sig_list.append(sig_entry)
            abilities_by_key[ab_key] = {
                "id": ab_id,
                "key": ab_key,
                "name": ab_name,
                "hero_id": hero_id,
                "hero_name": display_name,
                "slot": slot_idx,
            }
        heroes.append(
            {
                "id": hero_id,
                "key": key,
                "name": display_name,
                "abilities": sig_list,
            }
        )

    heroes.sort(key=lambda h: h["id"])

    items: list[dict[str, Any]] = []
    for key, val in abilities_vdata.items():
        if not isinstance(val, dict) or val.get("m_eAbilityType") != "EAbilityType_Item":
            continue
        if str(val.get("m_bDisabled", "")).lower() == "true":
            continue
        tier_str = val.get("m_iItemTier")
        if tier_str not in TIER_NUMS:
            continue
        if key not in mod_tokens:
            continue
        slot_str = val.get("m_eItemSlotType")
        slot = SLOT_NAMES.get(str(slot_str), "unknown")
        tier = TIER_NUMS[tier_str]
        cost = TIER_COSTS[tier_str]
        activation = str(val.get("m_eAbilityActivation") or "CITADEL_ABILITY_ACTIVATION_PASSIVE")
        is_active = activation != "CITADEL_ABILITY_ACTIVATION_PASSIVE"
        target_effects = str(val.get("m_TargetAbilityEffectsToApply") or "")
        is_imbue = "IMBUE" in target_effects.upper()
        components = [c for c in (val.get("m_vecComponentItems") or []) if isinstance(c, str)]
        items.append(
            {
                "id": ability_id(key),
                "key": key,
                "name": mod_tokens[key],
                "slot": slot,
                "tier": tier,
                "cost": cost,
                "is_active": is_active,
                "is_imbue": is_imbue,
                "shop_available": tier in (1, 2, 3, 4),
                "components": components,
            }
        )

    items.sort(key=lambda it: (it["tier"], it["slot"], it["name"]))

    tags: list[dict[str, Any]] = []
    for key, label in main_tokens.items():
        if key.startswith("citadel_build_tag_") and key != "citadel_build_tag_label":
            tags.append({"id": ability_id(key), "key": key, "name": label})
    tags.sort(key=lambda t: t["name"])

    return {
        "schema_version": 1,
        "generated_at": int(time.time()),
        "source": str(cdir),
        "heroes": heroes,
        "abilities": sorted(abilities_by_key.values(), key=lambda a: (a["hero_id"], a["slot"])),
        "items": items,
        "tags": tags,
        "aliases": DEFAULT_ALIASES,
    }


def write_catalog(catalog: dict[str, Any], out_path: Path) -> Path:
    """Persist catalog JSON cleanly with parent directory creation."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    return out_path
