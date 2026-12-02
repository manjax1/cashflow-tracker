#!/usr/bin/env python3
"""Show which Adriana statement months the Drive ledger has marked processed,
and how many per-unit rows each month actually has. Optionally re-queue a month
that was marked processed but imported nothing (e.g. a parser layout miss).

    python scripts/adriana_status.py                     # report only
    python scripts/adriana_status.py --reprocess 2026-10 # re-queue a 0-row month
    python scripts/adriana_status.py --replace 2026-11   # re-import a corrected statement

--reprocess only re-queues a month with ZERO 'adriana:<month>' rows. --replace
re-queues any month; either way the next sync (python src/main.py) REPLACES that
month's per-unit rows with the statement's, so nothing is ever double-imported.
"""
import argparse
import os
import sys
import tempfile
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from dotenv import load_dotenv  # noqa: E402
load_dotenv()

import openpyxl  # noqa: E402
from drive_sync import download_ledger, upload_ledger  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reprocess", metavar="YYYY-MM", action="append", default=[],
                    help="re-queue a month that was marked processed but has 0 rows")
    ap.add_argument("--replace", metavar="YYYY-MM", action="append", default=[],
                    help="re-queue a month even if it has rows (e.g. Adriana sent a corrected "
                         "statement). The next sync REPLACES that month's rows with the file's.")
    a = ap.parse_args()

    fid = os.environ["GOOGLE_DRIVE_FILE_ID"]
    tmp = os.path.join(tempfile.gettempdir(), "adriana_status_ledger.xlsx")
    download_ledger(fid, tmp)
    wb = openpyxl.load_workbook(tmp)

    ws = wb["Transactions"]
    h = [c.value for c in ws[1]]
    si = h.index("SourceRef")
    rows = Counter()
    for r in ws.iter_rows(min_row=2, values_only=True):
        ref = str(r[si] or "")
        if ref.startswith("adriana:"):
            rows[ref.split(":")[1]] += 1

    flags = {}
    meta = wb["_Meta"] if "_Meta" in wb.sheetnames else None
    if meta:
        for row in meta.iter_rows(min_row=1):
            k = str(row[0].value or "")
            if k.startswith("adriana_processed:"):
                flags[k.split(":", 1)[1]] = row

    print("Month     processed  rows")
    for ym in sorted(set(flags) | set(rows)):
        done = bool(flags[ym][1].value) if ym in flags else False
        warn = "   ⚠️ marked processed but 0 rows" if done and rows[ym] == 0 else ""
        print(f"{ym}   {'yes' if done else 'no ':9}  {rows[ym]:>4}{warn}")

    changed = False
    for ym in a.replace:
        if ym in flags and flags[ym][1].value:
            flags[ym][1].value = False
            changed = True
            print(f"🔁 {ym} re-queued for REPLACEMENT — the next sync swaps its "
                  f"{rows[ym]} rows for the statement's.")
        else:
            print(f"ℹ️  {ym} isn't marked processed — the next sync will pick it up as-is.")
    for ym in a.reprocess:
        if rows[ym]:
            print(f"✋ {ym} already has {rows[ym]} rows — not re-queuing (would double-import).")
        elif ym in flags and flags[ym][1].value:
            flags[ym][1].value = False
            changed = True
            print(f"🔁 {ym} re-queued — the next sync will import it.")
        else:
            print(f"ℹ️  {ym} isn't marked processed — the next sync will pick it up as-is.")

    if changed:
        wb.save(tmp)
        upload_ledger(fid, tmp)
        print("✅ Drive ledger updated.")


if __name__ == "__main__":
    main()
