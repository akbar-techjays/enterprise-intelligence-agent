"""System card tools.

  uv run python -m knowledge verify CARD --root REPO_DIR [--root DATA_DIR]   check every evidence span
  uv run python -m knowledge render CARD --root ...                           write system-card.md next to CARD
  uv run python -m knowledge schema OUT.json                                  write the JSON Schema

`render` verifies first and refuses to write a card with broken evidence. It also stamps the files digest.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from knowledge.system_card import (
    SystemCard,
    coverage,
    files_digest,
    load_card,
    render_markdown,
    verify_card,
)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("verify", "render"):
        p = sub.add_parser(name)
        p.add_argument("card", type=Path)
        p.add_argument("--root", type=Path, action="append", required=True)
    p = sub.add_parser("schema")
    p.add_argument("out", type=Path)
    args = ap.parse_args()

    if args.cmd == "schema":
        args.out.write_text(json.dumps(SystemCard.model_json_schema(), indent=2) + "\n")
        print(f"wrote {args.out}")
        return

    card = load_card(args.card)
    problems = verify_card(card, args.root)
    cov = coverage(card)
    print(f"{len(card.evidence())} evidence spans, {len(card.claims())} claims "
          f"(code {cov['code']}, doc {cov['doc']}, developer {cov['developer']}, not recorded {cov['not_recorded']})")
    for p in problems:
        print(f"  ✗ {p}")
    if problems:
        sys.exit(1)
    print("  ✓ every span exists and contains its quote")
    if args.cmd == "render":
        card.source.files_digest = files_digest(card, args.root)
        args.card.write_text(card.model_dump_json(indent=2) + "\n")
        md = args.card.with_name("system-card.md")
        md.write_text(render_markdown(card))
        print(f"wrote {md} (files digest {card.source.files_digest[:12]})")


if __name__ == "__main__":
    main()
