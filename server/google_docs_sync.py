#!/usr/bin/env python3
"""
Optional: keep objectives / filters in a Google Doc that staff edit.

Each instrument gets one Google Doc with a table whose header contains
"Objective" (columns e.g. Objective | NA | Serial, optionally Position) and/or
a table whose header contains "Filter". The CELL BACKGROUND COLOUR says
whether the item is currently mounted:

    green-ish  -> mounted
    red / pink -> not mounted
    no colour  -> setting `unknown_color_means_mounted` (default true)

Colour detection is by hue, so any shade of green or red works (staff do not
need to pick the exact palette colour).

The doc must be shared as "Anyone with the link can view". Results go to
state/hardware_<instrument>.json and override `objectives`/`filters` from the
instrument YAML. If a doc cannot be read, the last good result is kept.

settings.yaml:
    google_docs_sync:
      enabled: true
      unknown_color_means_mounted: true
      documents:
        lsm880: '<google doc id>'     # the long id from the doc URL
        confocal-2: '<google doc id>'

Standalone test:  python server/google_docs_sync.py
"""

import colorsys
import json
import os
import re
import sys

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import load_settings  # noqa: E402

HEX = re.compile(r'background-color:\s*(#[0-9a-fA-F]{6})')


def color_to_mounted(hex_color):
    """True for green hues, False for red/pink hues, None otherwise."""
    c = hex_color.lstrip('#')
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    if s < 0.08 or v < 0.2:          # white / grey / black = no status colour
        return None
    hue = h * 360
    if 70 <= hue <= 170:
        return True
    if hue >= 330 or hue <= 20:
        return False
    return None


def _css_classes(soup):
    """class name -> background colour from the exported <style> block."""
    css = ' '.join(s.string or '' for s in soup.find_all('style'))
    result = {}
    for cls, rule in re.findall(r'\.([\w-]+)\s*\{([^}]*)\}', css):
        m = HEX.search(rule)
        if m:
            result[cls] = m.group(1).lower()
    return result


def cell_mounted(cell, classes):
    candidates = [cell] + cell.find_all(['p', 'span'])
    for el in candidates:
        m = HEX.search(el.get('style', ''))
        colors = [m.group(1)] if m else []
        colors += [classes[c] for c in el.get('class', []) if c in classes]
        for color in colors:
            status = color_to_mounted(color)
            if status is not None:
                return status
    return None


def parse_doc(html, unknown_mounted=True):
    soup = BeautifulSoup(html, 'html.parser')
    classes = _css_classes(soup)
    objectives, filters = [], []

    def status(*cells):
        for cell in cells:                   # first cell with a status colour wins
            s = cell_mounted(cell, classes)
            if s is not None:
                return s
        return unknown_mounted

    for table in soup.find_all('table'):
        rows = table.find_all('tr')
        if not rows:
            continue
        header = [c.get_text(strip=True).lower() for c in rows[0].find_all(['td', 'th'])]
        joined = ' '.join(header)
        cols = {}
        for i, h in enumerate(header):
            if 'objective' in h or 'filter' in h:
                cols.setdefault('name', i)
            elif h == 'na':
                cols['na'] = i
            elif any(k in h for k in ('serial', 'number', 'cat', 'evident')):
                cols['number'] = i
            elif 'pos' in h:
                cols['pos'] = i
        if 'name' not in cols:
            continue
        # Layout "| 1 | DAPI |" with an unlabelled first column: it holds the
        # position, and staff often colour that cell instead of the name.
        status_col = None
        if cols['name'] > 0 and 'pos' not in cols:
            cols['pos'] = status_col = 0
        for row in rows[1:]:
            cells = row.find_all(['td', 'th'])
            if len(cells) <= cols['name']:
                continue
            name = cells[cols['name']].get_text(strip=True)
            if not name:
                continue
            status_cells = [cells[cols['name']]]
            if status_col is not None and len(cells) > status_col:
                status_cells.append(cells[status_col])
            item = {'name': name, 'mounted': status(*status_cells)}
            for key in ('na', 'number', 'pos'):
                if key in cols and len(cells) > cols[key]:
                    text = cells[cols[key]].get_text(strip=True)
                    if text:
                        item[key] = int(text) if key == 'pos' and text.isdigit() else text
            (objectives if 'objective' in joined else filters).append(item)

    order = lambda items: [i for i in items if i['mounted']] + [i for i in items if not i['mounted']]  # noqa: E731
    return {'objectives': order(objectives), 'filters': order(filters)}


def _changes(old, new, kind):
    """Human-readable differences between the previous and the new list."""
    state = lambda m: 'mounted' if m else 'not mounted'  # noqa: E731
    old_by = {i['name']: i for i in old or []}
    new_by = {i['name']: i for i in new or []}
    out = []
    for name, item in new_by.items():
        if name not in old_by:
            out.append(f"{kind} '{name}': added ({state(item['mounted'])})")
        elif old_by[name].get('mounted') != item['mounted']:
            out.append(f"{kind} '{name}': {state(old_by[name].get('mounted'))} -> {state(item['mounted'])}")
    out += [f"{kind} '{name}': removed" for name in old_by if name not in new_by]
    return out


def sync_all(settings):
    cfg = settings['google_docs_sync']
    docs = cfg.get('documents') or {}
    state_dir = settings['paths']['state_dir']
    os.makedirs(state_dir, exist_ok=True)
    print(f"[SYNC] Google Docs: {len(docs)} documents")
    for inst_id, doc_id in docs.items():
        url = f"https://docs.google.com/document/d/{doc_id}/export?format=html"
        try:
            resp = requests.get(url, timeout=15, headers={'User-Agent': 'facility-wallpaper/1.0'})
            resp.raise_for_status()
            data = parse_doc(resp.text, cfg.get('unknown_color_means_mounted', True))
        except Exception as e:
            print(f"  [WARN] {inst_id}: {e} (keeping last result)")
            continue
        if not data['objectives'] and not data['filters']:
            print(f"  [WARN] {inst_id}: no objective/filter tables found")
            continue
        path = os.path.join(state_dir, f"hardware_{inst_id}.json")
        previous = {}
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    previous = json.load(f)
            except Exception:
                pass
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        changes = (_changes(previous.get('objectives'), data['objectives'], 'Objective')
                   + _changes(previous.get('filters'), data['filters'], 'Filter'))
        counts = f"{len(data['objectives'])} objectives, {len(data['filters'])} filters"
        if changes and previous:
            print(f"  [CHANGE] {inst_id}: {counts}")
            for c in changes:
                print(f"    -> {c}")
        else:
            print(f"  [OK] {inst_id}: {counts}")


if __name__ == '__main__':
    sync_all(load_settings())
