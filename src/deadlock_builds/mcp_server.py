"""MCP stdio server exposing Deadlock build codec, lookup, validation, and sync tools."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.mcpserver import MCPServer

from .api_client import fetch_build_by_id
from .catalog import default_override_catalog_path, load_catalog
from .codec import decode_build, encode_build
from .validator import validate_build
from .vpk_sync import extract_catalog_from_citadel, write_catalog

mcp = MCPServer("deadlock-builds-mcp")


@mcp.tool()
def encode_deadlock_build(build_spec: dict[str, Any]) -> dict[str, Any]:
    """Compile a Deadlock hero build spec into a ready-to-paste KLUv clipboard string.

    Accepts human-readable names (e.g. hero='Lady Geist', item names, ability slots 1..4)
    or numeric CMsgHeroBuild IDs, validates Quickbuy/slot/ZSTD rules, and returns the
    KLUv string plus the validation summary.
    """
    return encode_build(build_spec)


@mcp.tool()
def decode_deadlock_build(code: str) -> dict[str, Any]:
    """Decode a Deadlock KLUv clipboard build string into readable JSON and validate it."""
    return decode_build(code)


@mcp.tool()
def validate_deadlock_build(build_or_code: dict[str, Any] | str) -> dict[str, Any]:
    """Audit a KLUv build code or JSON build spec for Quickbuy, 12-slot, active-cap, and investment math."""
    cat = load_catalog()
    if isinstance(build_or_code, str):
        return decode_build(build_or_code, cat)["validation"]
    from .codec import normalize_build_spec

    return validate_build(normalize_build_spec(build_or_code, cat), cat)


@mcp.tool()
def lookup_deadlock_entities(query: str = "", kind: str = "all", limit: int = 25) -> dict[str, Any]:
    """Search Deadlock heroes, items, hero signature abilities, and build tags.

    Args:
        query: Search text, numeric ID, internal key, or legacy alias (e.g. 'Debuff Remover', 'Curse').
        kind: One of 'all', 'heroes', 'items', 'abilities', or 'tags'.
        limit: Maximum matches per category (1..100).
    """
    cat = load_catalog()
    bounded = max(1, min(100, int(limit)))
    return cat.search(query=query, kind=kind, limit=bounded)


@mcp.tool()
def fetch_deadlock_build(build_id: int, include_kluv_code: bool = True) -> dict[str, Any]:
    """Fetch a published Deadlock build by numeric Build ID and resolve all items and abilities."""
    cat = load_catalog()
    raw = fetch_build_by_id(int(build_id))
    hb = raw.get("hero_build", raw)
    encoded = encode_build(hb, cat, strict=False)
    decoded = decode_build(encoded["code"], cat)
    out: dict[str, Any] = {
        "build_id": int(build_id),
        "num_favorites": raw.get("num_favorites"),
        "build": decoded,
    }
    if include_kluv_code:
        out["kluv_code"] = encoded["code"]
    return out


@mcp.tool()
def sync_deadlock_catalog(deadlock_dir: str | None = None) -> dict[str, Any]:
    """Refresh the local Deadlock hero/item/ability catalog from a local Steam Deadlock installation."""
    catalog_data = extract_catalog_from_citadel(deadlock_dir)
    out_path = write_catalog(catalog_data, default_override_catalog_path())
    return {
        "status": "synced",
        "path": str(out_path),
        "source": catalog_data["source"],
        "counts": {
            "heroes": len(catalog_data["heroes"]),
            "abilities": len(catalog_data["abilities"]),
            "items": len(catalog_data["items"]),
            "shop_items": sum(1 for i in catalog_data["items"] if i.get("shop_available")),
            "tags": len(catalog_data["tags"]),
        },
    }


def main() -> None:
    """Run the Deadlock Builds MCP server over stdio."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
