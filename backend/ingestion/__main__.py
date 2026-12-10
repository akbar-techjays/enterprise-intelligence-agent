"""Index the synthetic dataset, plus real repositories pulled by `python -m ingestion.github_sync`.

  uv run python -m ingestion                 # documents + chunks + feature catalog (LLM if configured)
  uv run python -m ingestion --no-llm        # feature catalog from the deterministic fallback
  uv run python -m ingestion --skip-features # documents and chunks only
  uv run python -m ingestion --catalog-only --projects 'gh-%'   # rebuild the feature catalog for real repos only
"""

from __future__ import annotations

import argparse
import logging
import time

from app.core.auth import ORG_ID
from app.core.config import get_settings
from app.core.db import get_engine
from ingestion.features import build_catalog, dump
from ingestion.pipeline import ingest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-features", action="store_true")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--catalog-only", action="store_true", help="skip document indexing")
    ap.add_argument("--projects", default=None, help="feature catalog: SQL LIKE pattern on project slugs")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    t0 = time.perf_counter()
    if not args.catalog_only:
        with get_engine().connect() as conn:
            def checkpoint(r):  # commit every few hundred files so a long first index survives an interruption
                conn.commit()
                print(f"  … {len(r.indexed)} files, {r.chunks} chunks ({time.perf_counter() - t0:.0f}s)", flush=True)

            report = ingest(conn, get_settings().data_dir, ORG_ID, checkpoint=checkpoint)
            conn.commit()
        print(f"documents: {report.summary()}  ({time.perf_counter() - t0:.1f}s)")
        for p in report.skipped_secret:
            print(f"  not indexed (secret): {p}")
        for p in report.marked_deleted:
            print(f"  marked deleted: {p}")

    if not args.skip_features:
        t1 = time.perf_counter()
        with get_engine().begin() as conn:
            result = build_catalog(conn, ORG_ID, use_llm=False if args.no_llm else None, slug_like=args.projects)
        print(f"feature catalog ({'llm' if result['llm'] else 'fallback'}, {time.perf_counter() - t1:.1f}s):")
        print(dump(result))


if __name__ == "__main__":
    main()
