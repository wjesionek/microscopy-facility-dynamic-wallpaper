# Microscopy facility dynamic wallpaper

Live desktop wallpapers for shared computers, showing what's booked on them today.
Built for the instrument PCs of an imaging core facility, but it works anywhere people
book shared equipment or rooms (see [Not only for microscopes](#not-only-for-microscopes)).

Every few minutes each microscope's desktop shows **today's bookings**, who is on the
instrument right now and how much time they have left, which **objectives and filters are
mounted**, notes, and facility-wide **warnings and announcements**. A shared analysis server
gets its own wallpaper that shows **who is running which licensed software**, live CPU/RAM/GPU load
and software reservations.

It runs on any Windows PC or server with Python. Instrument PCs only need PowerShell, and
users need no admin rights.

![Instrument wallpaper](docs/img/instrument_wallpaper.png)

<details>
<summary>Shared analysis server wallpaper</summary>

![Server wallpaper](docs/img/server_wallpaper.png)

</details>

> All names, instruments and bookings in the pictures are made up (they come from
> `examples/demo`). Your logo goes in the bottom-left corner.

## Why

At our facility, users kept asking the same questions: *Is someone booked after me? Which
objective is on the confocal today? Why is Imaris busy?* Putting the answers on the desktop
(the one screen everyone looks at) cut down on double bookings and licence blocking, and gave us a
channel for urgent notices ("storage is down, save data locally") that people actually read.

We share it as **inspiration for other core facilities**, and for anyone else with shared,
bookable equipment. Take the parts you like.

## Not only for microscopes

Nothing in the code is specific to microscopy. An "instrument" is just something with a
Windows PC and a booking calendar. The objectives/filters panel only appears if you fill it in.
It also fits:

* **Other core facilities and shared labs**: flow cytometers, sequencers, mass spectrometers,
  plate readers, cryo-EM, 3D printers, clean-room tools
* **Shared workstations and licences**: CAD/CAE, GIS, simulation or video-editing PCs,
  GPU workstations, computer rooms
* **Rooms and desks**: meeting-room PCs, hot desks, studios, makerspaces, workshops,
  simulator or training rooms
* **Any workplace with a booking system** that can export CSV or iCalendar, or that has an API
  or a web page you can read

For equipment without a PC, the same wallpaper can run on any screen next to it, for example
a small PC or a signage display showing the image from the HTTP server.

## What it does

| Feature | Details |
|---|---|
| Today's reservations | active booking highlighted, "1h 15min remaining", consecutive bookings of one user merged |
| Booking types | maintenance **M**, blocked **B**, service **S**, with their own colours and badges |
| Display rules | e.g. Friday-afternoon maintenance shows *"Cleaning - please switch off the system"* |
| Instrument details | objectives / filters with mounted (green) or not mounted (red) status, notes, up to 3 QR links, a photo |
| Google Docs sync (optional) | staff colour the table cells in a Google Doc; any shade of green or red is detected |
| Facility-wide messages | a red warning line plus an announcement with a QR code or your own banner |
| Shared server wallpaper | running software per licence and per user, CPU/RAM/GPU averaged over 2 min, a "do not Disconnect, Sign out" notice |
| Robust delivery | atomic writes (a client never gets a half-written PNG), PNG validation on the client, wallpapers kept as they are if the booking system is down |
| Any screen | rendered at 4K and scaled to fit any screen (e.g. 2560×1600); dual-monitor span mode |

## Booking systems

The booking source is a small plug-in (`server/sources/`). Included:

| Source | Use it when |
|---|---|
| `csv` | you can export bookings to CSV (a published Google Sheet works too), or for testing |
| `ics` | your booking system or calendar publishes iCalendar feeds |
| `ideaelan` | you use **iDEA Elan / Infinity X** (reads the public calendar API) |
| `html_example` | template for scraping a booking web page |

Writing your own is ~30 lines: see [docs/BOOKING_SOURCES.md](docs/BOOKING_SOURCES.md).
Pull requests with connectors for other systems (PPMS, Clustermarket, Agendo, LabArchives Scheduler,
Microsoft 365 / Exchange room calendars, Google Calendar, Skedda, ...) are very welcome.

## How it works

```mermaid
flowchart LR
    B[Booking system<br/>CSV / ICS / iDEA Elan / web page] --> G
    D[Google Docs<br/>objectives & filters] -.-> G
    M[monitor_processes.ps1<br/>software & load] -.-> G
    G[generate.py<br/>every 2 min] --> O[(output/*.png)]
    O --> H[http_server.py] --> C[Instrument PCs<br/>wallpaper_client.ps1]
    O --> P[publish copy<br/>C:\Wallpaper\cache\current.png] --> R[RDS server: refresher<br/>in every user session]
```

* **Wallpaper server**: any always-on Windows machine. A scheduled task (SYSTEM) runs
  `server/generate.py`, and a second one serves only the output folder over HTTP.
* **Instrument PCs**: a scheduled task in the logged-on user's session downloads
  `wallpaper_<id>.png` and sets it. Works on Windows 7 to 11.
* **Shared multi-user server (RDS)**: a SYSTEM task can't change wallpapers inside other
  users' sessions, so the image goes to a fixed path set by a GPO, and a small task in every
  session redraws it when the file changes. Details: [docs/RDS_SERVER.md](docs/RDS_SERVER.md).

## Quick start (5 minutes, no booking system needed)

```bash
git clone https://github.com/wjesionek/microscopy-facility-dynamic-wallpaper.git
cd microscopy-facility-dynamic-wallpaper
pip install -r requirements.txt
python server/generate.py --settings examples/demo/settings.yaml --time 11:15
```

Open `examples/demo/output/`. Try the other demo sources too: change `booking: source:` in
`examples/demo/settings.yaml` to `html_example`, or to `ics` and add `--date 2026-01-15`.

## Setting it up for your facility

1. `config/settings.example.yaml` → `config/settings.yaml`: logo, contact, booking source.
2. `config/instruments.example.yaml` → `config/instruments.yaml`: your instruments and the
   names your booking system uses for them (`match`). Optional details per instrument in
   `config/instruments/<id>.yaml`.
3. Run `python server/generate.py` and look at `output/`. The log lists booking names that
   don't match any instrument yet.
4. Install the scheduled tasks on the server and the client on each instrument PC:
   [docs/INSTALL.md](docs/INSTALL.md).

All options are documented in the example files. See also [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Repository layout

```
server/            generator, HTTP server, Google Docs sync, booking sources
config/            *.example.yaml - copy and edit (your real configs are git-ignored)
windows/server/    scheduled tasks for the wallpaper server, process/load monitor
windows/client/    instrument PC client + installer
windows/rds/       refresher for multi-user servers + health check
examples/demo/     fake data to try everything without a booking system
tools/             helpers (list instrument names from iDEA Elan)
assets/            placeholder logo, software logos
```

## Security notes

* `config/settings.yaml` can hold API keys. It is git-ignored; keep it that way.
* The HTTP server exposes **only** the output folder, with directory listings disabled. Allow its port
  for your instrument subnet only (`install_server_tasks.ps1 -FirewallSubnet ...`).
* Users get read-only access to the client/refresher folder and none to the generator folder;
  nothing they can edit is ever executed with higher rights.

## Credits

Developed and run in production at the [**CELLIM core facility**](https://cellim.ceitec.cz/),
[CEITEC Masaryk University](https://www.ceitec.eu/), Brno, Czech Republic.

<a href="https://cellim.ceitec.cz/"><img src="docs/img/ceitec_cellim_logo.png" alt="CEITEC CELLIM" width="320"></a>

Website: https://cellim.ceitec.cz/

### Acknowledgement

Computational resources were provided by the e-INFRA CZ project (ID:90254), supported by the
Ministry of Education, Youth and Sports of the Czech Republic.

If this project helps your facility, we'd be glad to hear about it. Open an issue and tell us.

## License

[MIT](LICENSE). The ZEN, Imaris and LAS X logos in `assets/` are trademarks of their owners
(Carl Zeiss Microscopy, Oxford Instruments / Bitplane, Leica Microsystems). They are included only to show
which software needs a reservation and are not covered by the MIT license. Replace them with
the software your facility uses. This project is not affiliated with or endorsed by these companies,
or by iDEA Elan.
