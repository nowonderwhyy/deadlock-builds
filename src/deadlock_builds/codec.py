"""Encode and decode Deadlock KLUv clipboard build strings."""

from __future__ import annotations

import base64
import re
import struct
import time
from typing import Any

import zstandard as zstd

from .catalog import Catalog, load_catalog
from .proto_schema import get_cmsg_hero_build_class
from .validator import validate_build

MAX_CLIPBOARD_LEN = 0x20000  # Client limit in CitadelHudHeroBuildsPasteBuildFromClipboard
DEFAULT_PASTE_BUILD_ID = 2147483647  # Non-zero uint32 required by client deserializer


def _parse_ap_step(step: Any, hero_id: int, catalog: Catalog) -> tuple[int, int, int, str]:
    """Normalize an ability_order step into (ability_id, currency_type, delta, annotation)."""
    if isinstance(step, dict):
        if "ability_id" in step and "currency_type" in step and "delta" in step:
            return (
                int(step["ability_id"]),
                int(step["currency_type"]),
                int(step["delta"]),
                str(step.get("annotation") or ""),
            )
        ab_ref = step.get("ability") if "ability" in step else step.get("slot")
        if ab_ref is None:
            raise ValueError(f"Ability order dict missing 'ability'/'ability_id': {step}")
        ab_id = int(catalog.resolve_ability(ab_ref, hero_id=hero_id)["id"])
        note = str(step.get("annotation") or "")
        action = str(step.get("action") or "").lower()
        if action == "unlock" or step.get("unlock"):
            return (ab_id, 2, -1, note)
        tier = step.get("tier")
        if tier is not None:
            cost_map = {1: -1, 2: -2, 3: -5}
            t_int = int(str(tier).lstrip("Tt"))
            if t_int not in cost_map:
                raise ValueError(f"Invalid upgrade tier {tier!r}; expected 1, 2, or 3")
            return (ab_id, 1, cost_map[t_int], note)
        raise ValueError(f"Unrecognized ability order step: {step}")

    if isinstance(step, str):
        text = step.strip()
        m_unlock = re.match(r"^(?:unlock|u)\s*:\s*(.+)$", text, re.I)
        if m_unlock:
            ab_id = int(catalog.resolve_ability(m_unlock.group(1), hero_id=hero_id)["id"])
            return (ab_id, 2, -1, "")
        m_upg = re.match(r"^(.+?)\s*:\s*T?([123])$", text, re.I)
        if m_upg:
            ab_id = int(catalog.resolve_ability(m_upg.group(1), hero_id=hero_id)["id"])
            delta = {1: -1, 2: -2, 3: -5}[int(m_upg.group(2))]
            return (ab_id, 1, delta, "")

    raise ValueError(f"Unsupported ability_order step format: {step!r}")


def normalize_build_spec(spec: dict[str, Any], catalog: Catalog, *, strict: bool = True) -> dict[str, Any]:
    """Normalize a human-friendly or raw CMsgHeroBuild dict into canonical numeric fields."""
    root = spec.get("hero_build", spec)
    hero_ref = root.get("hero_id") if root.get("hero_id") is not None else root.get("hero")
    if hero_ref is None:
        raise ValueError("Build spec must provide 'hero' or 'hero_id'")
    hero_info = catalog.resolve_hero(hero_ref)
    hero_id = int(hero_info["id"])

    raw_bid = root.get("hero_build_id")
    hero_build_id = int(raw_bid) if raw_bid and int(raw_bid) != 0 else DEFAULT_PASTE_BUILD_ID

    details_in = root.get("details") or {}
    cats_in = details_in.get("mod_categories") or root.get("categories") or []

    norm_cats: list[dict[str, Any]] = []
    for cat in cats_in:
        mods_in = cat.get("mods") if "mods" in cat else cat.get("items") or []
        norm_mods: list[dict[str, Any]] = []
        for entry in mods_in:
            if isinstance(entry, (str, int)):
                try:
                    item_info = catalog.resolve_item(entry)
                    mod_dict: dict[str, Any] = {"ability_id": int(item_info["id"])}
                except ValueError:
                    if strict or not (isinstance(entry, int) or str(entry).isdigit()):
                        raise
                    mod_dict = {"ability_id": int(entry)}
            elif isinstance(entry, dict):
                item_ref = entry.get("ability_id") if entry.get("ability_id") is not None else entry.get("item")
                if item_ref is None:
                    raise ValueError(f"Item entry missing 'item'/'ability_id': {entry}")
                try:
                    item_info = catalog.resolve_item(item_ref)
                    mod_dict = {"ability_id": int(item_info["id"])}
                except ValueError:
                    if strict or not (isinstance(item_ref, int) or str(item_ref).isdigit()):
                        raise
                    mod_dict = {"ability_id": int(item_ref)}
                if entry.get("annotation"):
                    mod_dict["annotation"] = str(entry["annotation"])
                if entry.get("required_flex_slots") is not None:
                    mod_dict["required_flex_slots"] = int(entry["required_flex_slots"])
                if entry.get("sell_priority"):
                    mod_dict["sell_priority"] = int(entry["sell_priority"])
                imbue_ref = (
                    entry.get("imbue_target_ability_id")
                    if entry.get("imbue_target_ability_id") is not None
                    else entry.get("imbue")
                )
                if imbue_ref:
                    try:
                        mod_dict["imbue_target_ability_id"] = int(
                            catalog.resolve_ability(imbue_ref, hero_id=hero_id)["id"]
                        )
                    except ValueError:
                        if strict or not (isinstance(imbue_ref, int) or str(imbue_ref).isdigit()):
                            raise
                        mod_dict["imbue_target_ability_id"] = int(imbue_ref)
            else:
                raise ValueError(f"Invalid item entry: {entry!r}")
            norm_mods.append(mod_dict)

        cat_out: dict[str, Any] = {
            "name": str(cat.get("name") or ""),
            "mods": norm_mods,
            "width": float(cat.get("width") or max(340.0, len(norm_mods) * 105.0 + 30.0)),
            "height": float(cat.get("height") or 175.0),
        }
        if cat.get("description"):
            cat_out["description"] = str(cat["description"])
        if cat.get("optional"):
            cat_out["optional"] = True
        norm_cats.append(cat_out)

    ap_raw = (
        (details_in.get("ability_order") or {}).get("currency_changes")
        if isinstance(details_in.get("ability_order"), dict)
        else root.get("ability_order")
    ) or []
    norm_ap = []
    for step in ap_raw:
        ab_id, ctype, delta, note = _parse_ap_step(step, hero_id, catalog)
        cc_dict: dict[str, Any] = {"ability_id": ab_id, "currency_type": ctype, "delta": delta}
        if note:
            cc_dict["annotation"] = note
        norm_ap.append(cc_dict)

    tags_out = [int(catalog.resolve_tag(t, hero_id=hero_id)) for t in (root.get("tags") or [])]

    return {
        "hero_build_id": hero_build_id,
        "hero_id": hero_id,
        "author_account_id": int(root.get("author_account_id") or 0),
        "last_updated_timestamp": int(root.get("last_updated_timestamp") or int(time.time())),
        "name": str(root.get("name") or f"Custom {hero_info['name']} Build"),
        "description": str(root.get("description") or ""),
        "language": int(root.get("language") or 0),
        "version": int(root.get("version") or 1),
        "origin_build_id": int(root.get("origin_build_id") or 0),
        "tags": tags_out,
        "details": {
            "mod_categories": norm_cats,
            "ability_order": {"currency_changes": norm_ap},
        },
    }


def _to_protobuf(norm: dict[str, Any]):
    CMsgHeroBuild = get_cmsg_hero_build_class()
    msg = CMsgHeroBuild()
    msg.hero_build_id = norm["hero_build_id"]
    msg.hero_id = norm["hero_id"]
    if norm["author_account_id"]:
        msg.author_account_id = norm["author_account_id"]
    msg.last_updated_timestamp = norm["last_updated_timestamp"]
    msg.name = norm["name"]
    if norm["description"]:
        msg.description = norm["description"]
    msg.language = norm["language"]
    msg.version = norm["version"]
    if norm["origin_build_id"]:
        msg.origin_build_id = norm["origin_build_id"]
    for t in norm["tags"]:
        msg.tags.append(t)

    for c in norm["details"]["mod_categories"]:
        cat = msg.details.mod_categories.add()
        cat.name = c["name"]
        if c.get("description"):
            cat.description = c["description"]
        cat.width = c["width"]
        cat.height = c["height"]
        if c.get("optional"):
            cat.optional = True
        for m in c["mods"]:
            mod = cat.mods.add()
            mod.ability_id = m["ability_id"]
            if m.get("annotation"):
                mod.annotation = m["annotation"]
            if m.get("required_flex_slots") is not None:
                mod.required_flex_slots = m["required_flex_slots"]
            if m.get("sell_priority"):
                mod.sell_priority = m["sell_priority"]
            if m.get("imbue_target_ability_id"):
                mod.imbue_target_ability_id = m["imbue_target_ability_id"]

    for cc in norm["details"]["ability_order"]["currency_changes"]:
        entry = msg.details.ability_order.currency_changes.add()
        entry.ability_id = cc["ability_id"]
        entry.currency_type = cc["currency_type"]
        entry.delta = cc["delta"]
        if cc.get("annotation"):
            entry.annotation = cc["annotation"]

    return msg


def _make_raw_zstd_frame(raw_pb: bytes) -> bytes:
    """Wrap bytes in a valid uncompressed RFC 8878 ZSTD frame (~1.0x ratio)."""
    out = bytearray(b"\x28\xb5\x2f\xfd\xa0")
    out.extend(struct.pack("<I", len(raw_pb)))
    pos = 0
    while True:
        chunk = raw_pb[pos : pos + 65536]
        pos += len(chunk)
        is_last = 1 if pos >= len(raw_pb) else 0
        blk_hdr = is_last | (len(chunk) << 3)  # Block_Type=0 (Raw_Block)
        out.extend(struct.pack("<I", blk_hdr)[:3])
        out.extend(chunk)
        if is_last:
            break
    return bytes(out)


def _compress_for_deadlock(raw_pb: bytes) -> bytes:
    """Compress protobuf bytes with ZSTD while honoring client's 3x decompression buffer."""
    for level in (1, 3, -1):
        cctx = zstd.ZstdCompressor(level=level, write_content_size=True)
        compressed = cctx.compress(raw_pb)
        if len(raw_pb) < 3 * len(compressed):
            return compressed

    # Fallback: write an uncompressed raw ZSTD frame so ratio is ~1.0x (< 3x limit)
    return _make_raw_zstd_frame(raw_pb)


def encode_build(
    build_spec: dict[str, Any],
    catalog: Catalog | None = None,
    *,
    strict: bool = True,
) -> dict[str, Any]:
    """Compile and validate a Deadlock build spec into a KLUv clipboard string."""
    cat = catalog or load_catalog()
    norm = normalize_build_spec(build_spec, cat, strict=strict)
    audit = validate_build(norm, cat)
    if strict and not audit["valid"]:
        raise ValueError("Build failed validation: " + "; ".join(audit["errors"]))

    raw_pb = _to_protobuf(norm).SerializeToString()
    zst_bytes = _compress_for_deadlock(raw_pb)
    code = base64.b64encode(zst_bytes).decode("ascii")

    if not code.startswith("KLUv"):
        raise RuntimeError(f"Unexpected ZSTD Base64 header: {code[:8]!r}")
    if len(code) > MAX_CLIPBOARD_LEN:
        raise ValueError(f"Encoded build length {len(code)} exceeds Deadlock 128KB limit ({MAX_CLIPBOARD_LEN})")

    return {
        "code": code,
        "hero": audit["hero"],
        "name": norm["name"],
        "bytes_raw": len(raw_pb),
        "bytes_zstd": len(zst_bytes),
        "compression_ratio": round(len(raw_pb) / len(zst_bytes), 2),
        "code_length": len(code),
        "validation": audit,
    }


def decode_build(code: str, catalog: Catalog | None = None) -> dict[str, Any]:
    """Decode a Deadlock KLUv clipboard string into structured JSON + validation report."""
    cat = catalog or load_catalog()
    cleaned = code.strip()
    if len(cleaned) > MAX_CLIPBOARD_LEN:
        raise ValueError(f"Clipboard string length {len(cleaned)} exceeds limit ({MAX_CLIPBOARD_LEN})")
    if not cleaned[:4].lower() == "kluv":
        raise ValueError("Invalid Deadlock build string: must start with 'KLUv'")

    try:
        zst_bytes = base64.b64decode(cleaned, validate=True)
    except Exception as exc:
        raise ValueError(f"Invalid Base64 in build string: {exc}") from exc

    dctx = zstd.ZstdDecompressor()
    max_out = 3 * len(zst_bytes)
    try:
        frame_params = zstd.get_frame_parameters(zst_bytes)
        if frame_params.content_size != zstd.CONTENTSIZE_UNKNOWN and frame_params.content_size > max_out:
            raise ValueError(
                f"ZSTD frame content size {frame_params.content_size}B exceeds client 3x limit ({max_out}B)"
            )
        raw_pb = dctx.decompress(zst_bytes, max_output_size=max_out)
    except zstd.ZstdError as exc:
        raise ValueError(f"ZSTD decompression failed (client 3x limit={max_out}B): {exc}") from exc
    if len(raw_pb) > max_out:
        raise ValueError(f"Decompressed payload {len(raw_pb)}B exceeds client 3x limit ({max_out}B)")

    CMsgHeroBuild = get_cmsg_hero_build_class()
    msg = CMsgHeroBuild()
    msg.ParseFromString(raw_pb)

    hero_name = cat.heroes_by_id[msg.hero_id]["name"] if msg.hero_id in cat.heroes_by_id else f"Hero {msg.hero_id}"

    categories_out: list[dict[str, Any]] = []
    for c in msg.details.mod_categories:
        mods_out = []
        for m in c.mods:
            info = cat.describe_id(m.ability_id)
            mod_obj: dict[str, Any] = {
                "ability_id": m.ability_id,
                "name": info["name"],
                "slot": info.get("slot", "unknown"),
                "tier": info.get("tier", 0),
                "cost": info.get("cost", 0),
                "is_active": info.get("is_active", False),
            }
            if m.HasField("annotation"):
                mod_obj["annotation"] = m.annotation
            if m.HasField("sell_priority"):
                mod_obj["sell_priority"] = m.sell_priority
            if m.HasField("required_flex_slots"):
                mod_obj["required_flex_slots"] = m.required_flex_slots
            if m.HasField("imbue_target_ability_id"):
                imb_info = cat.describe_id(m.imbue_target_ability_id)
                mod_obj["imbue_target_ability_id"] = m.imbue_target_ability_id
                mod_obj["imbue_target_name"] = imb_info["name"]
            mods_out.append(mod_obj)
        categories_out.append(
            {
                "name": c.name,
                "description": c.description if c.HasField("description") else "",
                "optional": bool(c.optional) if c.HasField("optional") else False,
                "width": round(c.width, 2),
                "height": round(c.height, 2),
                "items": mods_out,
            }
        )

    ap_out: list[dict[str, Any]] = []
    total_ap = 0
    for idx, cc in enumerate(msg.details.ability_order.currency_changes, 1):
        ab_info = cat.describe_id(cc.ability_id)
        if cc.currency_type == 2:
            action = "unlock"
            ap_cost = 1 if idx > 1 else 0
        else:
            ap_cost = abs(cc.delta)
            tier_num = {1: 1, 2: 2, 5: 3}.get(ap_cost, 0)
            action = f"T{tier_num}" if tier_num else f"delta={cc.delta}"
        total_ap += ap_cost
        ap_out.append(
            {
                "step": idx,
                "ability_id": cc.ability_id,
                "ability": ab_info["name"],
                "currency_type": cc.currency_type,
                "delta": cc.delta,
                "action": action,
                "cumulative_ap": total_ap,
            }
        )

    tags_out = [{"id": tid, "name": cat.describe_id(tid)["name"]} for tid in msg.tags]
    canonical_for_val = {
        "hero_build_id": msg.hero_build_id,
        "hero_id": msg.hero_id,
        "name": msg.name,
        "description": msg.description,
        "tags": list(msg.tags),
        "details": {
            "mod_categories": [
                {
                    "name": c.name,
                    "optional": bool(c.optional) if c.HasField("optional") else False,
                    "mods": [
                        {
                            "ability_id": m.ability_id,
                            "annotation": m.annotation if m.HasField("annotation") else "",
                            "sell_priority": m.sell_priority if m.HasField("sell_priority") else 0,
                            "imbue_target_ability_id": (
                                m.imbue_target_ability_id if m.HasField("imbue_target_ability_id") else 0
                            ),
                        }
                        for m in c.mods
                    ],
                }
                for c in msg.details.mod_categories
            ],
            "ability_order": {
                "currency_changes": [
                    {"ability_id": cc.ability_id, "currency_type": cc.currency_type, "delta": cc.delta}
                    for cc in msg.details.ability_order.currency_changes
                ]
            },
        },
    }

    return {
        "hero_build_id": msg.hero_build_id,
        "hero_id": msg.hero_id,
        "hero": hero_name,
        "name": msg.name,
        "description": msg.description,
        "version": msg.version,
        "language": msg.language,
        "tags": tags_out,
        "categories": categories_out,
        "ability_order": ap_out,
        "bytes_raw": len(raw_pb),
        "bytes_zstd": len(zst_bytes),
        "compression_ratio": round(len(raw_pb) / len(zst_bytes), 2),
        "validation": validate_build(canonical_for_val, cat),
    }
