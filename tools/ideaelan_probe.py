#!/usr/bin/env python3
"""
Lists the instruments iDEA Elan returns for the next days, so you can fill
`match:` in config/instruments.yaml. Uses booking.ideaelan from settings.yaml.

    python tools/ideaelan_probe.py            # next 7 days
    python tools/ideaelan_probe.py --days 30
"""
import argparse
import os
import sys
from collections import Counter
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
from config import load_instruments, load_settings, normalize  # noqa: E402
from sources.ideaelan import fetch_raw  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--days', type=int, default=7)
ap.add_argument('--settings')
args = ap.parse_args()

settings = load_settings(args.settings)
_, lookup = load_instruments(settings)
start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
items = fetch_raw(settings['booking'].get('ideaelan') or {}, start, start + timedelta(days=args.days))

names = Counter((str(i.get('instrumentName', '')).strip(), str(i.get('instrumentId', ''))) for i in items)
print(f"{len(items)} reservations, {len(names)} instruments in the next {args.days} days\n")
print(f"{'mapped to':<16} {'count':>5}  instrumentName  [instrumentId]")
for (name, iid), n in sorted(names.items()):
    mapped = 'NOT MAPPED'
    for key in (normalize(name), normalize(iid)):
        if key in lookup:
            mapped = lookup[key] or '(ignored)'
            break
    print(f"{mapped:<16} {n:>5}  {name}  [{iid}]")
