#!/usr/bin/env python3
"""
Facility dynamic wallpaper generator.

Run it every few minutes (Task Scheduler / cron). Each run:
  1. optionally syncs objectives/filters from Google Docs,
  2. loads today's reservations from the configured booking source,
  3. renders one wallpaper per instrument (+ optional server wallpaper),
  4. writes them atomically to paths.output_dir and copies them where
     settings.yaml -> publish.copies says.

Usage:
    python server/generate.py                    # uses config/settings.yaml
    python server/generate.py --settings other.yaml
    python server/generate.py --date 2026-01-15  # render another day (testing)
    python server/generate.py --only lsm880      # one instrument
"""

import argparse
import os
import shutil
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import render  # noqa: E402
from config import load_instruments, load_settings, load_state, normalize, resolve_path  # noqa: E402
from sources import get_source  # noqa: E402

WEEKDAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']


class Tee:
    """Prints to the console and to a log file at the same time."""

    def __init__(self, *streams):
        self.streams = streams

    def write(self, data):
        for s in self.streams:
            s.write(data)

    def flush(self):
        for s in self.streams:
            s.flush()


def setup_log(settings):
    path = resolve_path(settings['paths'].get('log_file'))
    if not path:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    max_mb = float(settings['paths'].get('log_max_mb', 10))
    if os.path.exists(path) and os.path.getsize(path) > max_mb * 1024 * 1024:
        os.replace(path, path + '.old')
    sys.stdout = Tee(sys.__stdout__, open(path, 'a', encoding='utf-8'))


# ---------------------------------------------------------------------------
# Reservations
# ---------------------------------------------------------------------------

def _hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def normalize_reservations(raw, lookup, day):
    """Maps booking-system names to instrument ids, clips to the day and
    returns {instrument_id: [reservation, ...]} sorted by start."""
    day_start = datetime(day.year, day.month, day.day)
    day_end = day_start + timedelta(days=1)
    result, unknown = {}, set()

    for r in raw:
        inst_id, matched = None, False
        for key in (r.get('instrument'), r.get('instrument_alt')):
            k = normalize(key)
            if k and k in lookup:
                inst_id, matched = lookup[k], True
                break
        if not matched:
            unknown.add(str(r.get('instrument')))
            continue
        if inst_id is None:                       # listed under 'ignore'
            continue
        start, end = max(r['start'], day_start), min(r['end'], day_end)
        if end <= start:
            continue
        s_min = int((start - day_start).total_seconds() // 60)
        e_min = int((end - day_start).total_seconds() // 60)
        result.setdefault(inst_id, []).append({
            'start_min': s_min, 'end_min': e_min,
            'start': _hhmm(s_min), 'end': _hhmm(e_min),
            'user': str(r.get('user') or '').strip(),
            'type': str(r.get('type') or '').upper()[:1],
        })

    if unknown:
        print(f"[WARN] Booking names not in instruments.yaml (add to 'match' or 'ignore'): "
              f"{', '.join(sorted(unknown))}")
    for inst_id in result:
        result[inst_id].sort(key=lambda x: (x['start_min'], x['end_min']))
    return result


def merge_consecutive(reservations):
    """9:00-10:00 Jane + 10:00-12:00 Jane -> 9:00-12:00 Jane (regular bookings only)."""
    merged = []
    for res in reservations:
        prev = merged[-1] if merged else None
        if (prev and prev['user'] == res['user'] and prev['end_min'] == res['start_min']
                and not prev['type'] and not res['type']):
            prev['end_min'], prev['end'] = res['end_min'], res['end']
        else:
            merged.append(dict(res))
    return merged


def apply_display_rules(reservations, rules, now):
    """Replaces the shown text for matching reservations, e.g.
        display_rules:
          - type: M
            weekday: friday
            from: '15:00'
            text: 'Cleaning - please switch off the system'
            instruments: [lsm880]     # optional; default = all
    """
    out = []
    for res in reservations:
        res = dict(res)
        for rule in rules or []:
            if rule.get('type') and str(rule['type']).upper() != res['type']:
                continue
            if rule.get('weekday') and WEEKDAYS.index(str(rule['weekday']).lower()) != now.weekday():
                continue
            if rule.get('from'):
                h, m = str(rule['from']).split(':')
                if res['start_min'] < int(h) * 60 + int(m):
                    continue
            res['user'] = rule.get('text', res['user'])
            break
        out.append(res)
    return out


def reservations_for(inst_id, inst, by_inst, settings, now):
    res = by_inst.get(inst_id, [])
    if settings['wallpaper'].get('merge_consecutive', True):
        res = merge_consecutive(res)
    rules = [r for r in settings.get('display_rules') or []
             if not r.get('instruments') or inst_id in r['instruments']]
    return apply_display_rules(res, rules, now)


# ---------------------------------------------------------------------------
# Server wallpaper data
# ---------------------------------------------------------------------------

def server_sections(settings, instruments, by_inst, now):
    cfg = settings['server_wallpaper']
    state = load_state(settings, 'processes')
    procs = state.get('processes') or {}
    stale_min = float(cfg.get('process_state_max_age_min', 10))
    fresh = False
    try:
        updated = datetime.fromisoformat(str(state.get('updated'))[:19])
        fresh = stale_min <= 0 or (now - updated) <= timedelta(minutes=stale_min)
    except Exception:
        pass

    sections = []
    for sw in cfg.get('software') or []:
        lines = []
        for line in sw.get('lines') or [{'key': sw.get('key')}]:
            p = procs.get(line.get('key')) or {}
            lines.append((line.get('label', ''), bool(p.get('running')), p.get('users') or [], fresh))
        inst_id = sw.get('instrument')
        inst = instruments.get(inst_id, {})
        sections.append({
            'name': sw.get('name', inst.get('name', inst_id)),
            'status': inst.get('status') if inst_id else None,
            'lines': lines,
            'reservations': reservations_for(inst_id, inst, by_inst, settings, now) if inst_id else [],
        })
    return sections


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def publish(settings, written):
    """Atomic copies, e.g. the server wallpaper to a fixed path used by a GPO."""
    for item in settings['publish'].get('copies') or []:
        src = written.get(item.get('from'))
        dst = resolve_path(item.get('to'))
        if not src or not dst:
            continue
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + '.tmp'
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
            print(f"  [OK] Published {item['from']} -> {dst}")
        except Exception as e:
            print(f"  [WARN] Copy to {dst} failed: {e}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--settings', help='path to settings.yaml')
    ap.add_argument('--date', help='YYYY-MM-DD, default today')
    ap.add_argument('--time', help='HH:MM, pretend current time (testing)')
    ap.add_argument('--only', help='render only this instrument id')
    args = ap.parse_args()

    settings = load_settings(args.settings)
    setup_log(settings)
    render.apply_theme(settings)

    day = date.fromisoformat(args.date) if args.date else date.today()
    now = datetime.now()
    if args.date or args.time:
        t = datetime.strptime(args.time, '%H:%M').time() if args.time else now.time()
        now = datetime.combine(day, t)

    print('=' * 60)
    print(f"WALLPAPER GENERATOR - {datetime.now():%Y-%m-%d %H:%M:%S} (showing {day})")
    print('=' * 60)

    out_dir = settings['paths']['output_dir']
    os.makedirs(out_dir, exist_ok=True)

    if settings['google_docs_sync'].get('enabled'):
        try:
            from google_docs_sync import sync_all
            sync_all(settings)
        except Exception as e:
            print(f"[WARN] Google Docs sync failed (using last known data): {e}")

    instruments, lookup = load_instruments(settings)
    if not instruments:
        print("[FAIL] No instruments in config/instruments.yaml")
        return 1

    source_name = str(settings['booking'].get('source', 'csv')).strip()
    print(f"[OK] Booking source: {source_name}")
    try:
        raw = get_source(source_name).fetch(settings['booking'].get(source_name) or {}, day)
    except Exception as e:
        print(f"[FAIL] Booking source '{source_name}' failed: {e}")
        if not settings['booking'].get('render_on_failure', False):
            print("[FAIL] Keeping the previous wallpapers")
            return 1
        raw = []
    by_inst = normalize_reservations(raw, lookup, day)
    print(f"[OK] Reservations: {sum(len(v) for v in by_inst.values())} for {len(by_inst)} instruments\n")

    written, failed = {}, 0
    opt = bool(settings['wallpaper'].get('png_optimize', True))
    for inst_id, inst in instruments.items():
        if args.only and inst_id != args.only:
            continue
        if inst.get('wallpaper', True) is False:
            continue
        try:
            res = reservations_for(inst_id, inst, by_inst, settings, now)
            img = render.finish(render.render_instrument(settings, inst, res, now), inst)
            name = f"wallpaper_{inst_id}.png"
            path = os.path.join(out_dir, name)
            render.save_png_atomic(img, path, optimize=opt)
            written[name] = path
            print(f"  [OK] {inst['name']}: {name} ({len(res)} reservations)")
            if (inst.get('dual_monitor') or {}).get('enabled'):
                name = f"wallpaper_{inst_id}_dual.png"
                path = os.path.join(out_dir, name)
                render.save_png_atomic(render.dual_monitor(img, inst), path, optimize=opt)
                written[name] = path
        except Exception as e:
            failed += 1
            print(f"  [FAIL] {inst.get('name', inst_id)}: {e}")

    srv = settings['server_wallpaper']
    if srv.get('enabled') and not args.only:
        try:
            sections = server_sections(settings, instruments, by_inst, now)
            metrics = load_state(settings, 'metrics')
            img = render.render_server(settings, sections, None, metrics, now)
            name = srv.get('output', 'wallpaper_server.png')
            path = os.path.join(out_dir, name)
            render.save_png_atomic(img, path, optimize=opt)
            written[name] = path
            print(f"  [OK] Server wallpaper: {name}")
        except Exception as e:
            failed += 1
            print(f"  [FAIL] Server wallpaper: {e}")

    publish(settings, written)
    print(f"\n[OK] Generated {len(written)} files, {failed} failed -> {out_dir}")
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
