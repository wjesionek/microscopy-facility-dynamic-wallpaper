# Booking sources

Choose the source in `config/settings.yaml`:

```yaml
booking:
  source: ics          # csv | ics | ideaelan | html_example | <your module>
  ics:                 # the section named like the source is passed to it
    ...
```

Whatever the source returns, the generator matches its instrument names to your instruments
through `match:` in `config/instruments.yaml` (case-insensitive). Names that don't match are
listed once per run in the log. Put them under `ignore:` to silence them.

If the source fails (network, expired key), the generator **keeps the previous wallpapers** and
logs the error, unless `render_on_failure: true`.

## csv

```csv
instrument,start,end,user,type
Confocal 1,08:00,10:00,Jane Doe,
Confocal 1,2026-01-15 12:00,2026-01-15 13:00,Laser alignment,M
```

`start`/`end`: `HH:MM` (= the day being rendered) or a full date and time. `type`: empty, `M`, `B` or
`S`. `path` can be a URL, e.g. a Google Sheet published as CSV
(*File → Share → Publish to web → CSV*).

## ics (iCalendar)

One feed per instrument (most booking systems offer this):

```yaml
ics:
  feeds:
    - {instrument: confocal-1, url: 'https://booking.example.org/ical/123.ics'}
    - {instrument: widefield-1, url: 'https://booking.example.org/ical/124.ics'}
```

Or one facility feed, where the instrument comes from `LOCATION` (or from the summary with a regex):

```yaml
ics:
  url: 'https://booking.example.org/ical/facility.ics'
  instrument_field: SUMMARY
  instrument_regex: '^\[(.+?)\]'      # "[Confocal 1] Jane Doe"
  type_keywords: {maintenance: M, blocked: B, service: S}
```

Recurring events (`RRULE`) are not expanded. Booking-system exports normally list each occurrence anyway.

## ideaelan (iDEA Elan / Infinity X)

Reads the same API as the facility's **public calendar** page, so no user account or
personal token is needed. How to find the values is described at the top of
[`server/sources/ideaelan.py`](../server/sources/ideaelan.py) (two minutes in the browser's
developer tools). Then list what the API returns and map it:

```
python tools/ideaelan_probe.py --days 14
```

```
mapped to        count  instrumentName  [instrumentId]
confocal-1          12  Zeiss LSM 880 (Room 1.23)  [3fa85f64-...]
NOT MAPPED           4  Leica Stellaris 8  [9c1b...]
(ignored)            2  Seminar room  [...]
```

Maintenance/upkeep sessions show as **M**, downtime/blocked as **B**.
This is not an official integration. If iDEA Elan changes the public calendar, repeat the browser steps.

## html_example (scraping a web page)

[`server/sources/html_example.py`](../server/sources/html_example.py) parses
[`examples/demo/schedule.html`](../examples/demo/schedule.html). Copy it to
`server/sources/my_facility.py`, change the CSS selectors to fit your page and set
`source: my_facility`. Only scrape pages you are allowed to read automatically.

## Writing your own

A source is a module in `server/sources/` with one function:

```python
from datetime import datetime

def fetch(cfg: dict, day) -> list[dict]:
    """cfg = settings.yaml -> booking.<source name>; day = datetime.date"""
    return [{
        'instrument': 'Confocal 1',        # matched via instruments.yaml -> match
        'instrument_alt': 'abc-123',       # optional 2nd key (e.g. an id)
        'start': datetime(2026, 1, 15, 8, 0),
        'end': datetime(2026, 1, 15, 10, 0),
        'user': 'Jane Doe',                # text shown
        'type': '',                        # '' | 'M' | 'B' | 'S'
    }]
```

Return every reservation that overlaps `day`. Clipping to the day, merging and sorting are done for you.
Raise an exception on failure so the old wallpapers are kept.
Test it with `python server/generate.py --only <instrument id>`.
