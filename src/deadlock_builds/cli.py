"""Command-line interface for deadlock-builds."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .api_client import fetch_build_by_id
from .catalog import default_override_catalog_path, load_catalog
from .codec import decode_build, encode_build, normalize_build_spec
from .validator import validate_build
from .vpk_sync import extract_catalog_from_citadel, write_catalog


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deadlock-builds", description="Deadlock KLUv build codec and validator")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_enc = sub.add_parser("encode", help="Encode a JSON build spec file into a KLUv clipboard string")
    p_enc.add_argument("spec_path", help="Path to build spec JSON file (or '-' for stdin)")
    p_enc.add_argument("--raw", action="store_true", help="Print only the raw KLUv code")

    p_dec = sub.add_parser("decode", help="Decode a KLUv clipboard string (or file) into JSON")
    p_dec.add_argument("code_or_path", help="KLUv string or path to a file containing one")

    p_val = sub.add_parser("validate", help="Validate a KLUv string or JSON build spec")
    p_val.add_argument("target", help="KLUv string or path to JSON build spec")

    p_look = sub.add_parser("lookup", help="Search heroes, items, abilities, and build tags")
    p_look.add_argument("query", nargs="?", default="", help="Search text, alias, or ID")
    p_look.add_argument("--kind", default="all", choices=["all", "heroes", "items", "abilities", "tags"])
    p_look.add_argument("--limit", type=int, default=20)

    p_fetch = sub.add_parser("fetch", help="Fetch a published build by Build ID from api.deadlock-api.com")
    p_fetch.add_argument("build_id", type=int)
    p_fetch.add_argument("--kluv", action="store_true", help="Include re-encoded KLUv clipboard code")

    p_sync = sub.add_parser("sync", help="Refresh catalog.json from local Deadlock Steam VPKs")
    p_sync.add_argument("--deadlock-dir", default=None, help="Path to Deadlock or game/citadel")
    p_sync.add_argument("--out", default=None, help="Output JSON path (default: user override catalog)")

    args = parser.parse_args(argv)

    if args.cmd == "sync":
        data = extract_catalog_from_citadel(args.deadlock_dir)
        out_path = Path(args.out) if args.out else default_override_catalog_path()
        write_catalog(data, out_path)
        print(json.dumps({"synced": str(out_path), "heroes": len(data["heroes"]), "items": len(data["items"])}, indent=2))
        return 0

    cat = load_catalog()

    if args.cmd == "encode":
        raw_text = sys.stdin.read() if args.spec_path == "-" else Path(args.spec_path).read_text(encoding="utf-8")
        res = encode_build(json.loads(raw_text), cat)
        print(res["code"] if args.raw else json.dumps(res, indent=2))
        return 0

    if args.cmd == "decode":
        p = Path(args.code_or_path)
        code = p.read_text(encoding="utf-8").strip() if p.is_file() else args.code_or_path
        print(json.dumps(decode_build(code, cat), indent=2))
        return 0

    if args.cmd == "validate":
        if args.target.strip().lower().startswith("kluv"):
            res = decode_build(args.target, cat)["validation"]
        else:
            spec = json.loads(Path(args.target).read_text(encoding="utf-8"))
            res = validate_build(normalize_build_spec(spec, cat), cat)
        print(json.dumps(res, indent=2))
        return 0 if res["valid"] else 1

    if args.cmd == "lookup":
        print(json.dumps(cat.search(args.query, kind=args.kind, limit=args.limit), indent=2))
        return 0

    if args.cmd == "fetch":
        raw = fetch_build_by_id(args.build_id)
        hb = raw.get("hero_build", raw)
        enc = encode_build(hb, cat, strict=False)
        dec = decode_build(enc["code"], cat)
        out = {"build_id": args.build_id, "num_favorites": raw.get("num_favorites"), "build": dec}
        if args.kluv:
            out["kluv_code"] = enc["code"]
        print(json.dumps(out, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
