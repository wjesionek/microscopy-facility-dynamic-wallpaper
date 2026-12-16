"""
Booking-system connectors.

Every connector is a module with one function:

    fetch(cfg: dict, day: datetime.date) -> list[dict]

`cfg` is the connector's own section of settings.yaml (booking.<source>),
`day` is the day to show. Each returned reservation is a dict:

    {
      'instrument': 'Zeiss LSM 880',   # name or id as the booking system knows it
      'instrument_alt': '...',         # optional second key (e.g. internal id)
      'start': datetime,               # local time, naive
      'end': datetime,
      'user': 'Jane Doe',              # text shown on the wallpaper
      'type': '',                      # '' regular, 'M' maintenance, 'B' blocked, 'S' service
    }

The generator maps 'instrument' / 'instrument_alt' to your instruments via the
`match` lists in config/instruments.yaml, clips reservations to the day,
merges consecutive bookings and draws them. See docs/BOOKING_SOURCES.md for
how to write your own connector.
"""

import importlib

AVAILABLE = {
    'csv': 'csv_source',
    'ics': 'ics_source',
    'ideaelan': 'ideaelan',
    'html_example': 'html_example',
}


def get_source(name):
    """Returns the connector module for a source name from settings.yaml.
    Any other name is imported as sources.<name>, so a custom connector only
    needs a new file in this folder."""
    module = AVAILABLE.get(name, name)
    return importlib.import_module(f'sources.{module}')
