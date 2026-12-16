"""
iCalendar (.ics) connector.

Many booking systems (and Outlook / Google Calendar) can publish a calendar
feed. Two ways to use it:

1) One feed per instrument (most common):

    booking:
      source: ics
      ics:
        feeds:
          - instrument: lsm880                 # id from instruments.yaml
            url: 'https://booking.example.org/ical/lsm880.ics'
          - instrument: confocal-2
            path: 'C:\\exports\\confocal2.ics'  # local file also works

2) One feed for the whole facility; the instrument is read from an event
   field (LOCATION by default) or from the SUMMARY with a regular expression:

    booking:
      source: ics
      ics:
        url: 'https://booking.example.org/ical/facility.ics'
        instrument_field: LOCATION          # or SUMMARY
        instrument_regex: '^\\[(.+?)\\]'    # optional, first group = instrument
        user_field: SUMMARY                 # text shown as the user (default SUMMARY)

Event type: if the summary contains one of the words in `type_keywords`,
the event gets that badge, e.g. {'maintenance': 'M', 'blocked': 'B'}.

Limitations: recurring events (RRULE) are not expanded - each occurrence
must be in the feed as its own event, which is what booking systems usually
export. Times with a TZID are taken as local time; times ending in 'Z' are
converted from UTC to local time.
"""

import re
from datetime import datetime, timedelta, timezone

import requests

from config import resolve_path

DEFAULT_TYPE_KEYWORDS = {'maintenance': 'M', 'service': 'M', 'blocked': 'B', 'blocking': 'B'}


def _read(source):
    if source.startswith(('http://', 'https://', 'webcal://')):
        url = 'https://' + source[len('webcal://'):] if source.startswith('webcal://') else source
        resp = requests.get(url, timeout=20)
        resp.raise_for_status()
        return resp.content.decode('utf-8', errors='replace')
    with open(resolve_path(source), 'r', encoding='utf-8-sig') as f:
        return f.read()


def _unfold(text):
    # RFC 5545: lines starting with a space/tab continue the previous line
    return re.sub(r'\r?\n[ \t]', '', text).splitlines()


def _unescape(value):
    return (value.replace('\\n', ' ').replace('\\N', ' ')
            .replace('\\,', ',').replace('\\;', ';').replace('\\\\', '\\')).strip()


def _parse_dt(value, params):
    value = value.strip()
    if 'VALUE=DATE' in params.upper() or re.fullmatch(r'\d{8}', value):
        return datetime.strptime(value[:8], '%Y%m%d')          # all-day event
    if value.endswith('Z'):
        utc = datetime.strptime(value[:15], '%Y%m%dT%H%M%S').replace(tzinfo=timezone.utc)
        return utc.astimezone().replace(tzinfo=None)
    return datetime.strptime(value[:15], '%Y%m%dT%H%M%S')


def parse_events(text):
    """Minimal VEVENT parser: returns list of dicts with upper-case field names."""
    events, current = [], None
    for line in _unfold(text):
        if line == 'BEGIN:VEVENT':
            current = {}
        elif line == 'END:VEVENT':
            if current is not None:
                events.append(current)
            current = None
        elif current is not None and ':' in line:
            key, value = line.split(':', 1)
            name, _, params = key.partition(';')
            name = name.upper()
            if name in ('DTSTART', 'DTEND'):
                try:
                    current[name] = _parse_dt(value, params)
                except ValueError:
                    pass
            else:
                current[name] = _unescape(value)
    return events


def _event_type(summary, keywords):
    s = summary.lower()
    for word, letter in keywords.items():
        if word.lower() in s:
            return letter
    return ''


def _to_reservations(events, day, instrument=None, cfg=None):
    cfg = cfg or {}
    keywords = cfg.get('type_keywords') or DEFAULT_TYPE_KEYWORDS
    field = str(cfg.get('instrument_field', 'LOCATION')).upper()
    regex = cfg.get('instrument_regex')
    user_field = str(cfg.get('user_field', 'SUMMARY')).upper()
    day_start = datetime(day.year, day.month, day.day)
    day_end = day_start + timedelta(days=1)

    result = []
    for ev in events:
        start, end = ev.get('DTSTART'), ev.get('DTEND')
        if not start:
            continue
        end = end or start + timedelta(hours=1)
        if end <= day_start or start >= day_end:
            continue
        if str(ev.get('STATUS', '')).upper() == 'CANCELLED':
            continue

        inst = instrument
        if inst is None:
            inst = ev.get(field, '')
            if regex:
                m = re.search(regex, inst)
                inst = m.group(1) if m else ''
        summary = ev.get('SUMMARY', '')
        result.append({
            'instrument': inst,
            'start': start,
            'end': end,
            'user': ev.get(user_field, summary),
            'type': _event_type(summary, keywords),
        })
    return result


def fetch(cfg, day):
    feeds = cfg.get('feeds') or []
    result = []
    if feeds:
        for feed in feeds:
            source = feed.get('url') or feed.get('path')
            try:
                events = parse_events(_read(source))
            except Exception as e:
                print(f"  [WARN] ICS feed for {feed.get('instrument')} failed: {e}")
                continue
            result += _to_reservations(events, day, instrument=feed.get('instrument'), cfg=cfg)
        return result

    source = cfg.get('url') or cfg.get('path')
    if not source:
        raise RuntimeError("booking.ics needs 'feeds', 'url' or 'path' in settings.yaml")
    return _to_reservations(parse_events(_read(source)), day, cfg=cfg)
