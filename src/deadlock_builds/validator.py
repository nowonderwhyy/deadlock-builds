"""Validate Deadlock builds against client constraints, Quickbuy rules, and 12-slot math."""

from __future__ import annotations

from typing import Any

from .catalog import Catalog, INVESTMENT_MILESTONES, load_catalog

MAX_CATEGORIES = 50
MAX_ITEMS_PER_CATEGORY = 50
MAX_CORE_SLOTS = 12
MAX_ACTIVES = 4


def _milestones_hit(spend: int) -> list[int]:
    return [m for m, _ in sorted(INVESTMENT_MILESTONES) if spend >= m]


def validate_build(norm_build: dict[str, Any], catalog: Catalog | None = None) -> dict[str, Any]:
    """Audit a normalized CMsgHeroBuild dict for client compatibility and 12-slot Quickbuy math."""
    cat = catalog or load_catalog()
    errors: list[str] = []
    warnings: list[str] = []

    root = norm_build.get("hero_build", norm_build)
    hero_id = int(root.get("hero_id") or 0)
    hero = cat.heroes_by_id.get(hero_id)
    if not hero:
        errors.append(f"Invalid or unknown hero_id: {hero_id}")
        hero_name = f"Hero {hero_id}"
        valid_hero_abilities: set[int] = set()
    else:
        hero_name = hero["name"]
        valid_hero_abilities = {int(a["id"]) for a in hero["abilities"]}

    if int(root.get("hero_build_id") or 0) == 0:
        errors.append("hero_build_id must be non-zero or Deadlock Paste Build will silently reject it")

    name = str(root.get("name") or "")
    desc = str(root.get("description") or "")
    if not name.strip():
        errors.append("Build name must not be empty")
    if len(desc) >= 250:
        warnings.append(f"Build description is {len(desc)} chars (>=250); keep concise for reliable Paste Build UI")

    details = root.get("details") or {}
    cats = details.get("mod_categories") or []
    if not cats:
        errors.append("Build must contain at least one category")
    if len(cats) > MAX_CATEGORIES:
        errors.append(f"Build has {len(cats)} categories; Deadlock clips above {MAX_CATEGORIES}")

    # Simulate non-optional Quickbuy progression
    owned_by_key: dict[str, dict[str, Any]] = {}
    gross_spent = 0
    sell_refund = 0
    sold_items: list[str] = []
    peak_slots = 0

    for c_idx, c in enumerate(cats, 1):
        mods = c.get("mods") or []
        is_opt = bool(c.get("optional"))
        if len(mods) > MAX_ITEMS_PER_CATEGORY:
            errors.append(f"Category {c_idx} ({c.get('name')}) has {len(mods)} items (max {MAX_ITEMS_PER_CATEGORY})")

        for m in mods:
            aid = int(m.get("ability_id") or 0)
            item = cat.items_by_id.get(aid)
            if not item:
                errors.append(f"Unknown item ability_id={aid} in category {c.get('name')!r}")
                continue
            if not item.get("shop_available", True):
                warnings.append(f"{item['name']} is not a standard Tier 1-4 Curiosity Shop item")

            ann = str(m.get("annotation") or "")
            if len(ann) > 60:
                warnings.append(f"Long annotation on {item['name']} ({len(ann)} chars); <=55 chars recommended")

            sp = int(m.get("sell_priority") or 0)
            if sp < 0 or sp > 100:
                errors.append(f"Invalid sell_priority={sp} on {item['name']} (must be 0..100)")

            imb = int(m.get("imbue_target_ability_id") or 0)
            if imb:
                if not item.get("is_imbue"):
                    warnings.append(f"{item['name']} has imbue_target_ability_id={imb}, but vdata does not mark it imbue")
                if valid_hero_abilities and imb not in valid_hero_abilities:
                    errors.append(f"Imbue target {imb} on {item['name']} is not a signature ability of {hero_name}")

            if is_opt:
                continue

            # Track Quickbuy progression for non-optional core items
            key = item["key"]
            if key in owned_by_key:
                warnings.append(f"Duplicate core item {item['name']} in non-optional categories")
                continue

            comp_keys = [ck for ck in item.get("components", []) if ck in owned_by_key]
            comp_discount = sum(owned_by_key[ck]["cost"] for ck in comp_keys)
            net_cost = max(0, int(item["cost"]) - comp_discount)
            gross_spent += net_cost
            for ck in comp_keys:
                del owned_by_key[ck]
            owned_by_key[key] = {**item, "sell_priority": sp}
            peak_slots = max(peak_slots, len(owned_by_key))

    # Apply planned sell_priority (>0) only if core exceeded 12 or to project core end-state
    disposable = [v for v in owned_by_key.values() if v.get("sell_priority", 0) > 0]
    core_after_sells = dict(owned_by_key)
    for d in sorted(disposable, key=lambda x: x["sell_priority"], reverse=True):
        if d["key"] in core_after_sells:
            del core_after_sells[d["key"]]
            sell_refund += d["cost"] // 2
            sold_items.append(d["name"])

    spend_by_slot = {"weapon": 0, "vitality": 0, "spirit": 0}
    core_actives: list[str] = []
    for it in core_after_sells.values():
        s = it.get("slot", "unknown")
        if s in spend_by_slot:
            spend_by_slot[s] += int(it["cost"])
        if it.get("is_active"):
            core_actives.append(it["name"])

    if len(core_after_sells) > MAX_CORE_SLOTS:
        errors.append(
            f"Non-optional core resolves to {len(core_after_sells)} slots (exceeds {MAX_CORE_SLOTS}); "
            "move situational items to optional=true or tag early sells with sell_priority"
        )
    if len(core_actives) > MAX_ACTIVES:
        errors.append(f"Non-optional core uses {len(core_actives)} active items (max {MAX_ACTIVES}): {core_actives}")

    ap_changes = ((details.get("ability_order") or {}).get("currency_changes")) or []
    if not ap_changes:
        warnings.append("ability_order is empty (Deadlock requires Ability Point Order before publishing)")
    elif len(ap_changes) < 16:
        warnings.append(f"ability_order has {len(ap_changes)} steps (full 4 unlocks + 12 upgrades is 16)")

    return {
        "valid": len(errors) == 0,
        "hero": hero_name,
        "hero_id": hero_id,
        "errors": errors,
        "warnings": warnings,
        "quickbuy_summary": {
            "core_peak_slots_before_sell": peak_slots,
            "core_final_slots": len(core_after_sells),
            "core_actives_count": len(core_actives),
            "core_actives": core_actives,
            "auto_sold_early_items": sold_items,
            "gross_core_souls": gross_spent,
            "sell_refund_souls": sell_refund,
            "net_core_worth": sum(int(i["cost"]) for i in core_after_sells.values()),
            "spend_by_tree": spend_by_slot,
            "highest_milestones": {k: (max(_milestones_hit(v)) if _milestones_hit(v) else 0) for k, v in spend_by_slot.items()},
        },
    }
