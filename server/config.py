"""
Configuration loading for the wallpaper generator.

Two kinds of configuration live in the `config/` folder:

  settings.yaml          Global settings: paths, branding, booking source,
                         warning/announcement texts, server wallpaper layout.
  instruments.yaml       The list of instruments that get a wallpaper.
  instruments/<id>.yaml  Optional per-instrument details (objectives,
                         filters, notes, ...). The Google Docs sync writes
                         objectives/filters here; everything else you edit
                         by hand.

Runtime state written by other scripts (process monitor, metrics) goes to
`state/` as JSON, so config files are never rewritten behind your back.
"""

import copy
import json
import os
import re

import yaml

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    'paths': {
        'output_dir': 'output',
        'config_dir': 'config',
        'state_dir': 'state',
        'assets_dir': 'assets',
    },
    'wallpaper': {
        'width': 3840,
        'height': 2160,
        'reservations_title': "Today's Reservations:",
        'no_reservations_text': 'No reservations today',
        'merge_consecutive': True,
        'png_optimize': True,
    },
    'branding': {
        'facility_name': 'Core Facility',
        'logo': 'assets/logo_placeholder.png',
        'contact_label': 'Contact:',
        'contact_qr': '',
    },
    'footer': {
        'test_mode_label': '',
        'show_last_update': True,
    },
    'warning': '',
    'announcement': {},
    'display_rules': [],
    'booking': {'source': 'csv'},
    'google_docs_sync': {'enabled': False},
    'publish': {'copies': []},
    'server_wallpaper': {'enabled': False},
}


def _deep_merge(base, override):
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def resolve_path(path, root=REPO_ROOT):
    """Relative paths in settings are relative to the repository root."""
    if not path:
        return ''
    path = os.path.expandvars(str(path))
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(root, path))


def read_yaml(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        print(f"  [WARN] Cannot read {path}: {e}")
        return {}


def read_json(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8-sig') as f:
            return json.load(f) or {}
    except Exception as e:
        print(f"  [WARN] Cannot read {path}: {e}")
        return {}


def load_settings(settings_path=None):
    """Loads settings.yaml merged over defaults; resolves all paths."""
    if settings_path is None:
        settings_path = os.environ.get('WALLPAPER_SETTINGS') or os.path.join(REPO_ROOT, 'config', 'settings.yaml')
    raw = read_yaml(settings_path)
    if not raw:
        print(f"[WARN] No settings found at {settings_path} - using defaults")
    settings = _deep_merge(DEFAULTS, raw)
    for key in ('output_dir', 'config_dir', 'state_dir', 'assets_dir', 'log_file'):
        if settings['paths'].get(key):
            settings['paths'][key] = resolve_path(settings['paths'][key])
    settings['_settings_path'] = settings_path
    return settings


def normalize(text):
    """Case-insensitive, whitespace-collapsed key for name matching."""
    return re.sub(r'\s+', ' ', str(text or '')).strip().lower()


def load_instruments(settings):
    """Returns (instruments, lookup).

    instruments = {id: merged config dict (name, status, match, objectives, ...)}
    lookup      = {normalized booking-system name or id: instrument id,
                   or None for names listed under 'ignore'}
    """
    config_dir = settings['paths']['config_dir']
    data = read_yaml(os.path.join(config_dir, 'instruments.yaml'))

    instruments, lookup = {}, {}
    for ignored in data.get('ignore') or []:
        lookup[normalize(ignored)] = None

    for inst_id, entry in (data.get('instruments') or {}).items():
        inst_id = str(inst_id).strip()
        entry = dict(entry or {})
        details = read_yaml(os.path.join(config_dir, 'instruments', f'{inst_id}.yaml'))
        merged = _deep_merge(details, entry)        # instruments.yaml wins
        synced = read_json(os.path.join(settings['paths']['state_dir'], f'hardware_{inst_id}.json'))
        for key in ('objectives', 'filters'):       # Google Docs sync result, if any
            if key == 'filters' and merged.get('skip_filters'):
                continue                            # keep hand-written filters
            if synced.get(key):
                merged[key] = synced[key]
        merged.setdefault('name', inst_id)
        merged.setdefault('status', 'Operational')
        instruments[inst_id] = merged

        lookup[normalize(inst_id)] = inst_id
        matches = entry.get('match') or [merged['name']]
        if isinstance(matches, str):
            matches = [matches]
        for m in matches:
            lookup[normalize(m)] = inst_id

    return instruments, lookup


def load_state(settings, name):
    """Reads state/<name>.json written by the process monitor."""
    return read_json(os.path.join(settings['paths']['state_dir'], f'{name}.json'))
