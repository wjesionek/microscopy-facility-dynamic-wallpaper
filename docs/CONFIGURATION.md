# Configuration

| File | Purpose | In git? |
|---|---|---|
| `config/settings.yaml` | paths, branding, booking source (+ keys), warning, announcement, server wallpaper | no (template: `settings.example.yaml`) |
| `config/instruments.yaml` | instruments, booking-system names (`match`), status, resolution | no (template: `instruments.example.yaml`) |
| `config/instruments/<id>.yaml` | objectives, filters, notes, QR links, photo, dual monitor | no (template: `confocal-1.example.yaml`) |
| `config/process_monitor.json` | process names for the server wallpaper | no (template: `process_monitor.example.json`) |
| `state/*.json` | written by the process monitor and the Google Docs sync | no |

Every option is explained in comments in the example files. Use another settings file with
`--settings path` or the `WALLPAPER_SETTINGS` environment variable.

## Everyday changes

The generator reads everything on every run, so changes show up within one interval.
No restart is needed.

**Urgent message on every screen**
```yaml
warning: 'Network storage is down. Save data locally and copy it after imaging.'
```

**Announcement with QR code**
```yaml
announcement:
  title: 'Image analysis workshop - 15 January'
  subtitle: 'Scan to register'
  url: 'https://example.org/workshop'
```
Or use a ready-made banner: `image: 'assets/banner.png'`, 3:1 aspect ratio (e.g. 1200×400), a QR code
on its right side filling the height, dark QR on a light background with a quiet zone. It is shown at
most 150 px high on the 4K wallpaper, so keep the text big and short.

**Instrument out of order**: in `instruments.yaml`, `status: 'Out of order - laser service'` (shown in amber).

**Keep hand-written filters while syncing objectives from Google Docs**: `skip_filters: true`
in `config/instruments/<id>.yaml`.

**A screen that is not 4K**: `resolution: {width: 2560, height: 1600}`. The wallpaper is
drawn at 4K and scaled down, so the layout stays the same.

## Testing

```
python server/generate.py --only confocal-1              # one instrument
python server/generate.py --date 2026-01-15 --time 14:30 # another day / time
```
