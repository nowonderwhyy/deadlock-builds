# deadlock-builds

Antigravity plugin, MCP server, and Python CLI for encoding, decoding, validating, and researching Valve **Deadlock** hero builds and **`KLUv...`** clipboard share codes.

## How Deadlock Clipboard Build Codes Work

Deadlock's in-game **Build Options → Copy to Clipboard** and **Paste Build** serialize a `CMsgHeroBuild` protobuf message, compress it with ZSTD (`28 B5 2F FD`), and Base64-encode it into a string starting with `KLUv`:

- Client limits: `len(code) <= 131,072` (`0x20000`), `hero_build_id != 0`, valid `hero_id`, and `len(raw_protobuf) < 3 * len(zstd_bytes)`.
- In-game Quickbuy queues all non-`optional` categories in left-to-right order, skips `optional: true` categories, and auto-sells items with the **highest** `sell_priority` (`0–100`) first when inventory slots are full.

## Features

- **MCP Server (`deadlock-builds-mcp`)**:
  - `encode_deadlock_build`: Compile a human-readable build spec (hero name, item names, ability slots `1..4`) or raw `CMsgHeroBuild` JSON into a validated `KLUv...` paste code.
  - `decode_deadlock_build`: Decode any `KLUv...` clipboard string into structured JSON with resolved heroes, items, imbue targets, sell priorities, AP order, and validation audit.
  - `validate_deadlock_build`: Simulate Quickbuy slot progression, component discounts, 4-active limit, and Weapon/Vitality/Spirit investment milestones (`4.8k`, `9.6k`, `16k`, `22.4k`, `28.8k`).
  - `lookup_deadlock_entities`: Search all live heroes, signature abilities, shop items, legacy aliases (`Debuff Remover` → `Dispel Magic`, `Curse` → `Cursed Relic`), and build tags.
  - `fetch_deadlock_build`: Pull any published build by numeric Build ID from `api.deadlock-api.com` and optionally emit a `KLUv...` paste code.
  - `sync_deadlock_catalog`: Refresh the local entity catalog directly from a local Steam Deadlock installation (`pak01_dir.vpk` + localization files).
- **CLI (`deadlock-builds`)**: `encode`, `decode`, `validate`, `lookup`, `fetch`, and `sync` subcommands.
- **Bundled Live Catalog**: Extracted from Deadlock's `heroes.vdata_c`, `abilities.vdata_c`, and English localization files so encoding/decoding works offline.

## Quick Start (CLI)

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"

# Look up items, heroes, or legacy aliases
deadlock-builds lookup "Debuff Remover"
deadlock-builds lookup "Lady Geist" --kind heroes

# Decode & audit a KLUv paste build string
deadlock-builds decode "KLUv/..."

# Encode a JSON build spec
deadlock-builds encode my_build.json --raw

# Refresh catalog from local Steam Deadlock VPKs after a patch
deadlock-builds sync
```

## Importing a `KLUv...` Build Code in Deadlock

1. Copy the raw `KLUv...` string to your clipboard.
2. Open **Deadlock → Heroes → `<Hero>` → Browse Builds** (or open Shop `B` in Sandbox → **Build Browser**).
3. Under **My Builds**, click **Create New Build** (or **Edit** on an existing build — `Paste Build` requires Build Editing Mode).
4. Click **Build Options** (top-right dropdown) → **Paste Build**, then **Save Changes** (and **Publish** if you want a numeric Build ID).
