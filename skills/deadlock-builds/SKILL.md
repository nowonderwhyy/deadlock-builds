---
name: deadlock-builds
description: >-
  Design, validate, encode, decode, and look up Valve Deadlock hero builds and
  KLUv clipboard share codes. Use whenever the user asks for a Deadlock build,
  a build copy/paste code, to decode or audit a KLUv build string, or to inspect
  a Deadlock Build ID.
---

# Deadlock Builds

Use the **`deadlock-builds-mcp`** tools whenever working on Deadlock hero builds or `KLUv...` clipboard strings:

- `lookup_deadlock_entities`: Look up current hero IDs, 4 signature ability slots, active Tier 1–4 Curiosity Shop items, build tags, and legacy item renames (`Debuff Remover` -> `Dispel Magic`, `Curse` -> `Cursed Relic`). Never guess item names, tiers, or IDs from memory.
- `encode_deadlock_build`: Compile a structured build spec into a validated `KLUv...` string ready for Deadlock's **Build Options -> Paste Build**.
- `decode_deadlock_build`: Inspect and audit an existing `KLUv...` build string.
- `validate_deadlock_build`: Check a spec or `KLUv...` string for Quickbuy safety, 12-slot math, active-item limits (`<=4`), component deductions, and tree investment breakpoints.
- `fetch_deadlock_build`: Pull a published build by numeric Build ID from `api.deadlock-api.com`.
- `sync_deadlock_catalog`: Refresh the local item/hero/ability catalog from the local Steam Deadlock installation after a patch.

## Deadlock Build Engineering Rules

1. **12 Universal Slots & 4-Active Cap:** Non-`optional` (`optional: false`) Quickbuy categories must resolve cleanly to `<= 12` slots (accounting for component upgrades and `sell_priority` sells) and `<= 4` Active items.
2. **Quickbuy Isolation:** Put core linear progression in `optional: false` categories (earlier components before later upgrades) and put lane swaps, situational tech, and Flex #11/#12 counters in `optional: true` categories so **Queue All** never buys mutually exclusive or situational items.
3. **Sell Priority (`0–100`):** Highest number sells first. Tag disposable lane items (e.g., `Monster Rounds` = `100`, optional lane bridges = `95`) and leave core items unset (`0`).
4. **Investment Thresholds:** Align early/mid/late power spikes with cumulative tree spend milestones (`800`, `1,600`, `2,400`, `3,200`, **`4,800` major spike**, `7,200`, `9,600`, `16,000`, `22,400`, `28,800` max).
5. **Paste Build Guardrails:**
   - `hero_build_id` must be non-zero (`encode_deadlock_build` defaults it to `2147483647`).
   - Keep `description < 250` chars and item `annotation <= 55` chars plain ASCII.
   - Imbue targets (`imbue_target_ability_id`) belong only on imbue-capable items (`Quicksilver Reload`, `Mercurial Magnum`, `Compress Cooldown`, etc.).
   - Tell the user to open **Create New Build** or **Edit** in Deadlock before clicking **Build Options -> Paste Build** (Build Editing Mode must be active).
