"""
CSV connector - the simplest way to start, and handy for testing.

Reads reservations from a CSV file (local path or http(s) URL), e.g. an
export from your booking system or a sheet maintained by hand.

settings.yaml:
    booking:
      source: csv
      csv:
        path: 'examples/demo_reservations.csv'   # or https://... (e.g. a published Google Sheet as CSV)
        delimiter: ','

Expected columns (header names are case-insensitive):
    instrument  name/id of the instrument (matched via instruments.yaml)
    start       'YYYY-MM-DD HH:MM' or just 'HH:MM' (= the day being shown)
    end         same formats as start
    user        text shown on the wallpaper
    type        optional: '' regular, M maintenance, B blocked, S service
"""

import csv
import io
from datetime import datetime

import requests

from config import resolve_path


def _parse_time(value, day):
    value = str(value or '').strip()
    for fmt in ('%Y-%m-%d %H:%M', '%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S',
                '%d.%m.%Y %H:%M'):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    try:
        t = datetime.strptime(value, '%H:%M')
        return datetime(day.year, day.month, day.day, t.hour, t.minute)
    except ValueError:
        return None


def fetch(cfg, day):
    path = str(cfg.get('path', '')).strip()
    if not path:
        raise RuntimeError("booking.csv.path is not set in settings.yaml")

    if path.startswith(('http://', 'https://')):
        resp = requests.get(path, timeout=20)
        resp.raise_for_status()
        text = resp.content.decode('utf-8-sig')
    else:
        with open(resolve_path(path), 'r', encoding='utf-8-sig') as f:
            text = f.read()

    reader = csv.DictReader(io.StringIO(text), delimiter=cfg.get('delimiter', ','))
    result = []
    for row in reader:
        row = {str(k).strip().lower(): (v or '').strip() for k, v in row.items() if k}
        start = _parse_time(row.get('start'), day)
        end = _parse_time(row.get('end'), day)
        if not row.get('instrument') or not start or not end:
            continue
        result.append({
            'instrument': row['instrument'],
            'start': start,
            'end': end,
            'user': row.get('user', ''),
            'type': row.get('type', '').upper()[:1],
        })
    return result
