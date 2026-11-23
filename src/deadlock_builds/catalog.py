"""Bundled & live-syncable Deadlock entity catalog (heroes, abilities, items, tags)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .murmur2 import ability_id as compute_ability_id

BUNDLED_CATALOG_PATH = Path(__file__).resolve().parent / "data" / "catalog.json"

INVESTMENT_MILESTONES = [
    (28800, {"weapon": "+135% Weapon Dmg", "vitality": "+1,400 Health", "spirit": "+101 Spirit Power"}),
    (22400, {"weapon": "+115% Weapon Dmg", "vitality": "+1,200 Health", "spirit": "+89 Spirit Power"}),
    (16000, {"weapon": "+95% Weapon Dmg", "vitality": "+1,000 Health", "spirit": "+76 Spirit Power"}),
    (9600, {"weapon": "+80% Weapon Dmg", "vitality": "+750 Health", "spirit": "+64 Spirit Power"}),
    (7200, {"weapon": "+60% Weapon Dmg", "vitality": "+625 Health", "spirit": "+52 Spirit Power"}),
    (4800, {"weapon": "+49% Weapon Dmg", "vitality": "+525 Health", "spirit": "+38 Spirit Power"}),
    (3200, {"weapon": "+20% Weapon Dmg", "vitality": "+275 Health", "spirit": "+19 Spirit Power"}),
    (2400, {"weapon": "+13% Weapon Dmg", "vitality": "+200 Health", "spirit": "+15 Spirit Power"}),
    (1600, {"weapon": "+9% Weapon Dmg", "vitality": "+125 Health", "spirit": "+11 Spirit Power"}),
    (800, {"weapon": "+7% Weapon Dmg", "vitality": "+75 Health", "spirit": "+7 Spirit Power"}),
]


def default_override_catalog_path() -> Path:
    """Return user-writable override path for synced catalogs."""
    env_path = os.environ.get("DEADLOCK_BUILDS_CATALOG")
    if env_path:
        return Path(env_path)
    plugin_data = os.environ.get("DEADLOCK_BUILDS_DATA_DIR")
    if plugin_data:
        return Path(plugin_data) / "catalog.json"
    return Path.home() / ".cache" / "deadlock-builds" / "catalog.json"


class Catalog:
    """Lookup index over Deadlock heroes, abilities, shop items, and build tags."""

    def __init__(self, data: dict[str, Any]):
        self.raw = data
        self.heroes_by_id: dict[int, dict[str, Any]] = {}
        self.heroes_by_name: dict[str, dict[str, Any]] = {}
        self.abilities_by_id: dict[int, dict[str, Any]] = {}
        self.abilities_by_name: dict[str, dict[str, Any]] = {}
        self.items_by_id: dict[int, dict[str, Any]] = {}
        self.items_by_key: dict[str, dict[str, Any]] = {}
        self.items_by_name: dict[str, dict[str, Any]] = {}
        self.tags_by_id: dict[int, dict[str, Any]] = {}
        self.tags_by_name: dict[str, dict[str, Any]] = {}
        self.aliases: dict[str, str] = {
            k.lower(): v for k, v in (data.get("aliases") or {}).items()
        }
        self._index()

    def _index(self) -> None:
        for h in self.raw.get("heroes", []):
            self.heroes_by_id[int(h["id"])] = h
            self.heroes_by_name[h["name"].lower()] = h
            self.heroes_by_name[h["key"].lower()] = h
            if h["key"].startswith("hero_"):
                self.heroes_by_name[h["key"][5:].lower()] = h

        for a in self.raw.get("abilities", []):
            self.abilities_by_id[int(a["id"])] = a
            self.abilities_by_name[a["key"].lower()] = a
            self.abilities_by_name[a["name"].lower()] = a

        # Prefer active shop items over Brawl T5 on display-name collisions
        sorted_items = sorted(
            self.raw.get("items", []),
            key=lambda it: (not it.get("shop_available", True), it.get("tier", 99)),
        )
        for it in sorted_items:
            iid = int(it["id"])
            self.items_by_id[iid] = it
            self.items_by_key[it["key"].lower()] = it
            self.items_by_name.setdefault(it["name"].lower(), it)

        for t in self.raw.get("tags", []):
            tid = int(t["id"])
            self.tags_by_id[tid] = t
            self.tags_by_name[t["name"].lower()] = t
            self.tags_by_name[t["key"].lower()] = t

    def resolve_hero(self, hero: int | str) -> dict[str, Any]:
        """Resolve a hero by numeric ID, internal key, or display name."""
        if isinstance(hero, int) or (isinstance(hero, str) and hero.isdigit()):
            hid = int(hero)
            if hid in self.heroes_by_id:
                return self.heroes_by_id[hid]
            raise ValueError(f"Unknown hero_id: {hid}")

        q = str(hero).strip().lower()
        if q in self.heroes_by_name:
            return self.heroes_by_name[q]
        matches = [h for h in self.raw.get("heroes", []) if q in h["name"].lower() or q in h["key"].lower()]
        if len(matches) == 1:
            return matches[0]
        if matches:
            names = ", ".join(m["name"] for m in matches[:5])
            raise ValueError(f"Ambiguous hero {hero!r}; matches: {names}")
        raise ValueError(f"Unknown hero: {hero!r}")

    def resolve_item(self, item: int | str) -> dict[str, Any]:
        """Resolve an item by numeric ID, internal key, display name, or legacy alias."""
        if isinstance(item, int) or (isinstance(item, str) and item.isdigit()):
            iid = int(item)
            if iid in self.items_by_id:
                return self.items_by_id[iid]
            raise ValueError(f"Unknown item ability_id: {iid}")

        q = str(item).strip().lower()
        if q in self.aliases:
            q = self.aliases[q].lower()
        if q in self.items_by_key:
            return self.items_by_key[q]
        if q in self.items_by_name:
            return self.items_by_name[q]
        if q.startswith("upgrade_"):
            return {
                "id": compute_ability_id(q),
                "key": q,
                "name": q,
                "slot": "unknown",
                "tier": 0,
                "cost": 0,
                "is_active": False,
                "is_imbue": False,
                "shop_available": False,
                "components": [],
            }
        matches = [it for it in self.raw.get("items", []) if q in it["name"].lower() and it.get("shop_available", True)]
        if len(matches) == 1:
            return matches[0]
        if matches:
            names = ", ".join(m["name"] for m in matches[:5])
            raise ValueError(f"Ambiguous item {item!r}; matches: {names}")
        raise ValueError(f"Unknown Deadlock item: {item!r}")

    def resolve_ability(self, ability: int | str, hero_id: int | None = None) -> dict[str, Any]:
        """Resolve a hero ability by ID, slot (1..4), internal key, or display name."""
        if isinstance(ability, int):
            if 1 <= ability <= 4 and hero_id is not None and hero_id in self.heroes_by_id:
                for ab in self.heroes_by_id[hero_id]["abilities"]:
                    if ab["slot"] == ability:
                        return {**ab, "hero_id": hero_id, "hero_name": self.heroes_by_id[hero_id]["name"]}
            if ability in self.abilities_by_id:
                return self.abilities_by_id[ability]
            raise ValueError(f"Unknown ability_id: {ability}")

        s = str(ability).strip()
        if s.isdigit():
            val = int(s)
            if 1 <= val <= 4 and hero_id is not None:
                return self.resolve_ability(val, hero_id)
            if val in self.abilities_by_id:
                return self.abilities_by_id[val]
            raise ValueError(f"Unknown ability_id: {val}")

        q = s.lower()
        if hero_id is not None and hero_id in self.heroes_by_id:
            hero = self.heroes_by_id[hero_id]
            for ab in hero["abilities"]:
                if q in (ab["name"].lower(), ab["key"].lower(), f"slot {ab['slot']}", f"ability {ab['slot']}"):
                    return {**ab, "hero_id": hero_id, "hero_name": hero["name"]}
            matches = [ab for ab in hero["abilities"] if q in ab["name"].lower() or q in ab["key"].lower()]
            if len(matches) == 1:
                ab = matches[0]
                return {**ab, "hero_id": hero_id, "hero_name": hero["name"]}

        if q in self.abilities_by_name:
            return self.abilities_by_name[q]
        raise ValueError(f"Unknown ability {ability!r}" + (f" for hero_id={hero_id}" if hero_id else ""))

    def resolve_tag(self, tag: int | str, hero_id: int | None = None) -> int:
        """Resolve a build tag ID from numeric ID, tag label/key, or hero ability."""
        if isinstance(tag, int) or (isinstance(tag, str) and tag.isdigit()):
            return int(tag)
        q = str(tag).strip().lower()
        if q in self.tags_by_name:
            return int(self.tags_by_name[q]["id"])
        if q.startswith("citadel_build_tag_"):
            return compute_ability_id(q)
        try:
            return int(self.resolve_ability(tag, hero_id=hero_id)["id"])
        except ValueError as exc:
            raise ValueError(f"Unknown build tag: {tag!r}") from exc

    def describe_id(self, numeric_id: int) -> dict[str, Any]:
        """Return display info for any item, ability, or tag ID."""
        if numeric_id in self.items_by_id:
            return {"kind": "item", **self.items_by_id[numeric_id]}
        if numeric_id in self.abilities_by_id:
            return {"kind": "ability", **self.abilities_by_id[numeric_id]}
        if numeric_id in self.tags_by_id:
            return {"kind": "tag", **self.tags_by_id[numeric_id]}
        return {"kind": "unknown", "id": numeric_id, "name": f"Unknown ({numeric_id})"}

    def search(self, query: str = "", kind: str = "all", limit: int = 25) -> dict[str, list[dict[str, Any]]]:
        """Search heroes, abilities, items, and tags case-insensitively."""
        q = query.strip().lower()
        if q in self.aliases:
            q = self.aliases[q].lower()

        results: dict[str, list[dict[str, Any]]] = {}
        if kind in ("all", "heroes"):
            results["heroes"] = [
                h for h in self.raw.get("heroes", [])
                if not q or q in h["name"].lower() or q in h["key"].lower() or q == str(h["id"])
            ][:limit]
        if kind in ("all", "items"):
            results["items"] = [
                it for it in self.raw.get("items", [])
                if not q or q in it["name"].lower() or q in it["key"].lower() or q == str(it["id"])
            ][:limit]
        if kind in ("all", "abilities"):
            results["abilities"] = [
                ab for ab in self.raw.get("abilities", [])
                if not q or q in ab["name"].lower() or q in ab["key"].lower() or q in ab["hero_name"].lower() or q == str(ab["id"])
            ][:limit]
        if kind in ("all", "tags"):
            results["tags"] = [
                t for t in self.raw.get("tags", [])
                if not q or q in t["name"].lower() or q in t["key"].lower() or q == str(t["id"])
            ][:limit]
        return results


def load_catalog(path: str | Path | None = None) -> Catalog:
    """Load the Deadlock entity catalog, preferring a newer synced override if present."""
    if path:
        return Catalog(json.loads(Path(path).read_text(encoding="utf-8")))

    override = default_override_catalog_path()
    bundled = BUNDLED_CATALOG_PATH
    if override.is_file() and bundled.is_file():
        if override.stat().st_mtime >= bundled.stat().st_mtime:
            return Catalog(json.loads(override.read_text(encoding="utf-8")))
    elif override.is_file():
        return Catalog(json.loads(override.read_text(encoding="utf-8")))

    return Catalog(json.loads(bundled.read_text(encoding="utf-8")))
