"""
HTML scraper - an EXAMPLE to copy when your booking system has no API or
calendar feed, only a web page listing today's reservations.

It reads a page like examples/demo/schedule.html:

    <div class="instrument" data-name="Confocal LSM 880">
      <ul>
        <li class="reservation" data-type="">
          <span class="time">08:00 - 11:30</span>
          <span class="user">Jane Doe</span>
        </li>
        ...

Your booking page will look different. Copy this file to
sources/my_facility.py, adapt the CSS selectors in `parse()` to your page
(open the page, F12 -> Elements to see its structure), and set

    booking:
      source: my_facility
      my_facility:
        url: 'https://booking.example.org/today'

Only scrape pages you are allowed to read automatically, and keep the
interval reasonable (every 2-5 minutes is plenty).
"""

import re
from datetime import datetime

import requests
from bs4 import BeautifulSoup

from config import resolve_path

TIME_RANGE = re.compile(r'(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2})')


def load_html(cfg):
    if cfg.get('url'):
        resp = requests.get(cfg['url'], timeout=20, headers={'User-Agent': 'facility-wallpaper/1.0'})
        resp.raise_for_status()
        return resp.text
    with open(resolve_path(cfg.get('path', '')), 'r', encoding='utf-8') as f:
        return f.read()


def parse(html, day):
    soup = BeautifulSoup(html, 'html.parser')
    result = []
    for block in soup.select('.instrument'):                       # one block per instrument
        name = block.get('data-name') or block.select_one('h2').get_text(strip=True)
        for row in block.select('.reservation'):                   # one row per booking
            m = TIME_RANGE.search(row.select_one('.time').get_text())
            if not m:
                continue
            h1, m1, h2, m2 = map(int, m.groups())
            start = datetime(day.year, day.month, day.day, h1, m1)
            end = datetime(day.year, day.month, day.day, min(h2, 23), m2 if h2 < 24 else 59)
            user = row.select_one('.user')
            result.append({
                'instrument': name,
                'start': start,
                'end': end,
                'user': user.get_text(strip=True) if user else '',
                'type': (row.get('data-type') or '').upper()[:1],
            })
    return result


def fetch(cfg, day):
    return parse(load_html(cfg), day)
