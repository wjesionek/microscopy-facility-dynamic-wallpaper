"""
iDEA Elan / Infinity X connector.

Reads the facility's reservations from the same API the iDEA Elan *public
calendar* page uses. No user account is needed, only the public app key.

How to find your values (once, in a browser):
  1. Open your facility's public calendar (https://infinity.ideaelan.com/<customer>/publicCalendar)
     in a PRIVATE window (so the page does not use your own login).
  2. F12 -> Network -> filter "XHR", open the calendar for today.
  3. Click the request "reservation?facilityId=..." and copy:
       - host                         -> base_url
       - query parameter facilityId   -> facility_id
       - the other query parameters   -> params (CustomerKey, CustomerType, InfraRegion, ...)
       - header Ocp-Apim-Subscription-Key -> headers
     Ignore any "Authorization: Bearer ..." header - that is a personal login token.

settings.yaml:
    booking:
      source: ideaelan
      ideaelan:
        base_url: 'https://<host>.azure-api.net'
        facility_id: '<facilityId>'
        params:
          CustomerKey: '<customer>'
          CustomerType: 'Hybrid'
          DocumentDB: 'CosmosDB'
          Storage: 'Cloud'
          InfraRegion: 'Europe'
          MessagingType: 'ServiceBus'
        headers:
          Ocp-Apim-Subscription-Key: '<key>'
          Page-Name: 'publicCalendar'
        utc_offset_hours: 0      # set if times come back in UTC

Keep settings.yaml out of public repositories (it is in .gitignore).
Use tools/ideaelan_probe.py to list the instrument names to put in
instruments.yaml -> match.

Note: this is not an official API integration. If iDEA Elan changes the
public calendar, the key/host may change - the generator log then shows
HTTP 401/403 and you repeat the browser steps above.
"""

import re
from datetime import datetime, timedelta

import requests

SKIP_STATUSES = ('cancel', 'reject', 'denied', 'declined')


def _norm(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip().lower()


def _res_type(item):
    session = _norm(item.get('sessionType'))
    status = _norm(item.get('status'))
    if 'maint' in session or 'upkeep' in session or 'service' in session:
        return 'M'
    if status == 'downtime' or 'block' in session:
        return 'B'
    return ''


def _clean_title(title):
    t = re.sub(r'\s+', ' ', str(title or '')).strip()
    return re.sub(r'^instrument not available', 'Not available', t, flags=re.IGNORECASE)


def fetch_raw(cfg, start, end):
    """Returns the raw reservation items for [start, end)."""
    base_url = str(cfg.get('base_url', '')).rstrip('/')
    if not base_url or not cfg.get('facility_id'):
        raise RuntimeError("booking.ideaelan needs base_url and facility_id in settings.yaml")

    params = dict(cfg.get('params') or {})
    params.update({
        'facilityId': cfg['facility_id'],
        'startDate': start.strftime('%Y-%m-%dT%H:%M:%S'),
        'endDate': end.strftime('%Y-%m-%dT%H:%M:%S'),
    })
    headers = {'Accept': 'application/json', 'User-Agent': 'facility-wallpaper/1.0'}
    headers.update({str(k): str(v) for k, v in (cfg.get('headers') or {}).items()})

    resp = requests.get(f"{base_url}/v1/reservation", params=params, headers=headers, timeout=20)
    if resp.status_code in (401, 403):
        raise RuntimeError(f"iDEA Elan refused access (HTTP {resp.status_code}) - "
                           "check base_url / headers in settings.yaml")
    resp.raise_for_status()
    data = resp.json()
    return data.get('items', []) if isinstance(data, dict) else data


def fetch(cfg, day):
    start = datetime(day.year, day.month, day.day)
    offset = timedelta(hours=float(cfg.get('utc_offset_hours', 0) or 0))
    result = []
    for item in fetch_raw(cfg, start, start + timedelta(days=1)):
        if item.get('isCancelled') or item.get('isDeleted'):
            continue
        if any(s in _norm(item.get('status')) for s in SKIP_STATUSES):
            continue
        try:
            s = datetime.fromisoformat(str(item['startTime'])[:19]) + offset
            e = datetime.fromisoformat(str(item['endTime'])[:19]) + offset
        except Exception:
            continue
        rtype = _res_type(item)
        if rtype:
            user = _clean_title(item.get('title')) or item.get('userName', '')
        else:
            user = item.get('userName') or _clean_title(item.get('title'))
        result.append({
            'instrument': str(item.get('instrumentName', '')).strip(),
            'instrument_alt': item.get('instrumentId', ''),
            'start': s,
            'end': e,
            'user': user,
            'type': rtype,
        })
    return result
