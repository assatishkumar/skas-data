"""One-time bulk collection of NIFTY options + futures from NSE F&O bhavcopy.

Walks a multi-year date range in monthly chunks, routing every save through the
canonical ``SkasData.refresh_options`` / ``refresh_futures`` path (which upserts via
``DatabaseManager.save_options/save_futures`` with INSERT OR REPLACE). It does NOT use
the async collector's ``df.to_sql`` path, which is broken for DuckDB.

Because the upsert is idempotent, the job is **resumable**: re-running it simply
re-fills any chunks that didn't complete. Bhavcopy is a public NSE download, so this
works without a Kite login (cache_only).

Usage:
    python scripts/bulk_collect_nifty.py [--start 2020-01-01] [--end today]
                                         [--underlyings NIFTY] [--pause 0.3]
                                         [--no-futures] [--no-options]
"""

from __future__ import annotations

import argparse
import os
import time
from datetime import date, timedelta

from skas_data import SkasData


def _month_chunks(start: date, end: date):
    """Yield (chunk_start, chunk_end) spanning whole calendar months."""
    cur = start
    while cur <= end:
        # last day of cur's month
        if cur.month == 12:
            month_end = date(cur.year, 12, 31)
        else:
            month_end = date(cur.year, cur.month + 1, 1) - timedelta(days=1)
        yield cur, min(month_end, end)
        cur = month_end + timedelta(days=1)


def _parse(s: str) -> date:
    return date.fromisoformat(s)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default="2020-01-01", type=_parse)
    ap.add_argument("--end", default=date.today().isoformat(), type=_parse)
    ap.add_argument("--underlyings", default="NIFTY", help="comma-separated, e.g. NIFTY,BANKNIFTY")
    ap.add_argument("--pause", default=0.3, type=float, help="seconds between bhavcopy downloads")
    ap.add_argument("--no-options", action="store_true")
    ap.add_argument("--no-futures", action="store_true")
    ap.add_argument("--db", default=os.path.expanduser("~/.skas_data/data/nse_options.db"),
                    help="options DB path (defaults to the platform-pinned path)")
    args = ap.parse_args()

    unders = [u.strip().upper() for u in args.underlyings.split(",") if u.strip()]
    # Pin the DB so collection lands where the platform reads (not skas-data's CWD-relative path).
    sd = SkasData(cache_only=True, options_db_path=args.db)
    print(f"writing to {args.db}", flush=True)

    chunks = list(_month_chunks(args.start, args.end))
    print(f"Collecting {unders} from {args.start} to {args.end} in {len(chunks)} monthly chunks "
          f"(options={not args.no_options}, futures={not args.no_futures}, pause={args.pause}s)",
          flush=True)

    tot_opt_rows = tot_opt_days = tot_fut_rows = tot_fut_days = 0
    all_errors: list[str] = []
    for i, (cs, ce) in enumerate(chunks, 1):
        tag = f"[{i}/{len(chunks)}] {cs}..{ce}"
        if not args.no_options:
            r = sd.refresh_options(unders, cs, ce, pause_seconds=args.pause)
            tot_opt_rows += r["rows_saved"]; tot_opt_days += r["days_saved"]
            all_errors += r["errors"]
            print(f"{tag} options: +{r['rows_saved']:>7} rows / {r['days_saved']:>2} days "
                  f"(err {len(r['errors'])})", flush=True)
        if not args.no_futures:
            r = sd.refresh_futures(unders, cs, ce, pause_seconds=args.pause)
            tot_fut_rows += r["rows_saved"]; tot_fut_days += r["days_saved"]
            all_errors += r["errors"]
            print(f"{tag} futures: +{r['rows_saved']:>7} rows / {r['days_saved']:>2} days "
                  f"(err {len(r['errors'])})", flush=True)

    print("\n=== DONE ===", flush=True)
    print(f"options: {tot_opt_rows} rows over {tot_opt_days} days", flush=True)
    print(f"futures: {tot_fut_rows} rows over {tot_fut_days} days", flush=True)
    for u in unders:
        try:
            print(f"coverage {u} options:", sd.options_coverage(u), flush=True)
            print(f"coverage {u} futures:", sd.futures_coverage(u), flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"coverage {u}: {e}", flush=True)
    if all_errors:
        print(f"\n{len(all_errors)} day-level errors (first 15):", flush=True)
        for e in all_errors[:15]:
            print("  ", e, flush=True)


if __name__ == "__main__":
    main()
