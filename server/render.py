"""
Drawing code: instrument wallpapers, the server (shared software) wallpaper
and the shared bottom bar. Everything is drawn at 3840x2160 and scaled at the
end if an instrument asks for a different resolution.

Reservations passed in here are already normalized by generate.py:
    {'start': 'HH:MM', 'end': 'HH:MM', 'start_min': int, 'end_min': int,
     'user': str, 'type': '' | 'M' | 'B' | 'S'}
"""

import os
import time
from datetime import datetime

import qrcode
from PIL import Image, ImageDraw, ImageFont

from config import resolve_path

W, H = 3840, 2160
SPLIT = int(W * 0.70)          # left panel 70 %, reservations 30 %
BAR_H = 180                    # bottom bar height
SAFE_BOTTOM = 50               # space kept free for the Windows taskbar
BAR_Y = H - BAR_H - SAFE_BOTTOM
QR = 120                       # size of the QR codes in the bottom bar

COLORS = {
    'background': '#1a1a2e',
    'primary': '#16213e',
    'accent': '#0f3460',
    'text_main': '#ffffff',
    'text_secondary': '#a0a0a0',
    'success': '#4ade80',
    'warning': '#fbbf24',
    'error': '#ef4444',
    'row': '#2d2d44',
    'active_row': (74, 222, 128, 60),
    'badge_M': '#2196F3',
    'badge_B': '#9C27B0',
    'badge_S': '#FF9800',
    'row_M': (247, 111, 159, 100),
    'row_B': (75, 0, 130, 100),
    'row_S': (111, 163, 222, 100),
}


def apply_theme(settings):
    for key, value in (settings.get('theme') or {}).items():
        if isinstance(value, list):
            value = tuple(value)
        COLORS[key] = value


def rgb(color):
    if isinstance(color, tuple):
        return color[:3]
    c = color.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


_font_cache = {}


def font(size, bold=False):
    key = (size, bold)
    if key in _font_cache:
        return _font_cache[key]
    candidates = [
        f"C:/Windows/Fonts/arial{'bd' if bold else ''}.ttf",
        f"C:/Windows/Fonts/segoeui{'b' if bold else ''}.ttf",
        f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf",
        f"/usr/share/fonts/truetype/liberation/LiberationSans-{'Bold' if bold else 'Regular'}.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for path in candidates:
        try:
            f = ImageFont.truetype(path, size)
            _font_cache[key] = f
            return f
        except (IOError, OSError):
            continue
    f = ImageFont.load_default()
    _font_cache[key] = f
    return f


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def qr_version_for(data):
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_L,
                       box_size=1, border=0)
    qr.add_data(data)
    qr.make(fit=True)
    return qr.version


def qr_image(data, size=QR, min_version=None):
    """Crisp QR code: white modules on transparent background, integer module
    size, centred in a size x size square (so codes of equal version line up)."""
    qr = qrcode.QRCode(version=min_version, error_correction=qrcode.constants.ERROR_CORRECT_L,
                       box_size=1, border=0)
    qr.add_data(data)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    n = len(matrix)
    box = max(1, size // n)
    off = (size - box * n) // 2
    slot = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(slot)
    for y, row in enumerate(matrix):
        for x, val in enumerate(row):
            if val:
                x0, y0 = off + x * box, off + y * box
                d.rectangle([x0, y0, x0 + box - 1, y0 + box - 1], fill=(255, 255, 255, 255))
    return slot


def paste_scaled(img, path, box_x, box_y, max_w, max_h, center=True):
    """Pastes an image scaled to fit max_w x max_h. Returns (w, h) or None."""
    try:
        pic = Image.open(path).convert('RGBA')
    except Exception as e:
        print(f"  [WARN] Image not loaded ({path}): {e}")
        return None
    ratio = min(max_w / pic.width, max_h / pic.height)
    pic = pic.resize((max(1, int(pic.width * ratio)), max(1, int(pic.height * ratio))),
                     Image.Resampling.LANCZOS)
    x = box_x + ((max_w - pic.width) // 2 if center else 0)
    y = box_y + ((max_h - pic.height) // 2 if center else 0)
    img.alpha_composite(pic, (x, y))
    return pic.size


def rounded_box(img, coords, fill, radius=12):
    """Rounded rectangle; RGBA fills are alpha-blended."""
    if isinstance(fill, tuple) and len(fill) == 4:
        overlay = Image.new('RGBA', img.size, (0, 0, 0, 0))
        ImageDraw.Draw(overlay).rounded_rectangle(coords, radius=radius, fill=fill)
        img.alpha_composite(overlay)
    else:
        ImageDraw.Draw(img).rounded_rectangle(coords, radius=radius, fill=fill)


def badge(draw, x, y, letter, size=50, font_size=30):
    draw.rounded_rectangle([(x, y), (x + size, y + size)], radius=max(4, size // 5),
                           fill=COLORS.get(f'badge_{letter}', '#666666'))
    draw.text((x + size // 2, y + size // 2), letter, font=font(font_size, True),
              fill='#ffffff', anchor='mm')


def row_fill(res, active):
    if res['type']:
        return COLORS.get(f"row_{res['type']}", COLORS['row'])
    return COLORS['active_row'] if active else COLORS['row']


def remaining_text(minutes, short=False):
    suffix = 'left' if short else 'remaining'
    if minutes >= 60:
        return f"{minutes // 60}h {minutes % 60}min {suffix}"
    return f"{minutes}min {suffix}"


def background(width=W, height=H):
    """Vertical gradient background."""
    r, g, b = rgb(COLORS['background'])
    img = Image.new('RGBA', (width, height))
    d = ImageDraw.Draw(img)
    for y in range(height):
        f = 1 - (y / height) * 0.3
        d.line([(0, y), (width, y)], fill=(int(r * f), int(g * f), int(b * f), 255))
    return img


def save_png_atomic(img, path, retries=20, delay=0.25, optimize=True):
    """Writes to <path>.tmp, then replaces the target in one step, so an HTTP
    client never downloads a half-written file. Retries while Windows keeps
    the old file locked (e.g. the HTTP server is sending it)."""
    tmp = path + '.tmp'
    img.save(tmp, 'PNG', optimize=optimize)
    for _ in range(retries):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(delay)
    raise PermissionError(f"Could not replace {path} (file locked)")


# ---------------------------------------------------------------------------
# Bottom bar (logo, warning, timestamp, announcement, contact QR)
# ---------------------------------------------------------------------------

def _announcement(img, settings, qr_y, version):
    ann = settings.get('announcement') or {}
    url = str(ann.get('url') or '').strip()
    image_rel = str(ann.get('image') or '').strip()
    if not url and not image_rel:
        return
    title = str(ann.get('title') or '').strip()
    subtitle = str(ann.get('subtitle') or '').strip()
    label = str(ann.get('label', 'Try it:') or '').strip()

    draw = ImageDraw.Draw(img)
    center_y = qr_y + QR // 2
    contact_x = W - QR - 80
    gap = 160
    block_left = None

    if image_rel:                                   # banner mode (graphic with its own QR)
        size = None
        try:
            banner = Image.open(resolve_path(image_rel)).convert('RGBA')
            ratio = min(150 / banner.height, 900 / banner.width)
            size = (max(1, int(banner.width * ratio)), max(1, int(banner.height * ratio)))
            banner = banner.resize(size, Image.Resampling.LANCZOS)
            bx = contact_x - gap // 2 - size[0]
            img.alpha_composite(banner, (bx, center_y - size[1] // 2))
            block_left, divider_x = bx, contact_x - gap // 4
        except Exception as e:
            print(f"  [WARN] Announcement image not loaded: {e}")
            if not url:
                return

    if block_left is None:                          # generated QR mode
        qx = contact_x - gap - QR
        img.alpha_composite(qr_image(url, QR, version), (qx, qr_y))
        if label:
            draw.text((qx + QR // 2, qr_y - 28), label, font=font(22),
                      fill=COLORS['text_secondary'], anchor='ma')
        block_left, divider_x = qx, qx + QR + gap // 2

    draw.line([(divider_x, qr_y - 25), (divider_x, qr_y + QR)], fill=COLORS['accent'], width=2)
    sep_x = block_left - 40
    draw.line([(sep_x, qr_y + 10), (sep_x, qr_y + QR - 10)], fill=COLORS['success'], width=3)
    right = sep_x - 30
    if title and subtitle:
        draw.text((right, center_y - 4), title, font=font(26, True), fill=COLORS['text_main'], anchor='rd')
        draw.text((right, center_y + 8), subtitle, font=font(24), fill=COLORS['success'], anchor='ra')
    elif title or subtitle:
        draw.text((right, center_y), title or subtitle, font=font(26, True),
                  fill=COLORS['text_main'], anchor='rm')


def bottom_bar(img, settings, now):
    draw = ImageDraw.Draw(img)
    draw.rectangle([(0, BAR_Y), (W, H)], fill=COLORS['primary'])
    branding = settings['branding']

    # Logo (left)
    logo = resolve_path(branding.get('logo'))
    lh = BAR_H - 10
    if not (logo and os.path.exists(logo) and paste_scaled(img, logo, 60, BAR_Y + 5, 1400, lh, center=False)):
        draw.text((60, BAR_Y + BAR_H // 2), branding.get('facility_name', ''), font=font(40, True),
                  fill=COLORS['text_secondary'], anchor='lm')

    # QR codes (right): contact + optional announcement, same QR version = same size
    contact = str(branding.get('contact_qr') or '').strip()
    ann_url = str((settings.get('announcement') or {}).get('url') or '').strip()
    versions = [qr_version_for(x) for x in (contact, ann_url) if x]
    version = max(versions) if versions else None
    qr_y = BAR_Y + 33
    if contact:
        qx = W - QR - 80
        draw.text((qx + QR // 2, BAR_Y + 5), branding.get('contact_label', 'Contact:'),
                  font=font(22), fill=COLORS['text_secondary'], anchor='ma')
        img.alpha_composite(qr_image(contact, QR, version), (qx, qr_y))
    _announcement(img, settings, qr_y, version)

    # Centre: optional test-mode label, global warning, timestamp
    draw = ImageDraw.Draw(img)
    y = BAR_Y + 60
    test_label = (settings.get('footer') or {}).get('test_mode_label')
    if test_label:
        draw.text((W // 2, y - 35), test_label, font=font(28), fill=COLORS['warning'], anchor='ma')
    warning = str(settings.get('warning') or '').strip()
    if warning:
        draw.text((W // 2, y + 32), warning, font=font(30, True), fill=COLORS['error'], anchor='ma')
        y += 70
    else:
        y += 35
    if (settings.get('footer') or {}).get('show_last_update', True):
        draw.text((W // 2, y), f"Last update: {now.strftime('%A %d.%m.%Y %H:%M:%S')}",
                  font=font(28), fill=COLORS['text_secondary'], anchor='ma')


# ---------------------------------------------------------------------------
# Instrument wallpaper
# ---------------------------------------------------------------------------

def _hardware_list(draw, x, y, title, items, kind):
    """Objectives / filters with a green (mounted) or red (not mounted) dot."""
    if not items:
        return y
    draw.text((x, y), title, font=font(44, True), fill=COLORS['text_main'])
    y += 55
    for item in items:
        if isinstance(item, dict):
            mounted = item.get('mounted', True)
            draw.ellipse([(x + 5, y + 12), (x + 21, y + 28)],
                         fill=COLORS['success'] if mounted else COLORS['error'])
            parts = [str(item.get('name', ''))]
            if kind == 'objective' and item.get('na'):
                parts.append(f"NA {item['na']}")
            if kind == 'filter':
                if item.get('number'):
                    parts.append(f"({item['number']})")
                if item.get('pos') is not None:
                    parts.append(f"pos {item['pos']}")
            draw.text((x + 35, y), '  '.join(parts), font=font(34),
                      fill=COLORS['text_main'] if mounted else COLORS['text_secondary'])
        else:
            draw.ellipse([(x + 5, y + 14), (x + 15, y + 24)], fill=COLORS['accent'])
            draw.text((x + 30, y), str(item), font=font(34), fill=COLORS['text_secondary'])
        y += 45
    return y + 30


def render_instrument(settings, inst, reservations, now):
    img = background()
    draw = ImageDraw.Draw(img)
    left = 80
    col_x = SPLIT - 750 - 40                 # objectives / filters column

    # Optional picture of the instrument (left part of the left panel)
    if inst.get('image'):
        paste_scaled(img, resolve_path(inst['image']), left, 0, col_x - left - 40, H - 250)
        draw = ImageDraw.Draw(img)

    y = _hardware_list(draw, col_x, 60, 'Objectives:', inst.get('objectives'), 'objective')
    _hardware_list(draw, col_x, y, 'Filters:', inst.get('filters'), 'filter')

    ly = 60
    notes = inst.get('notes') or []
    if notes:
        draw.text((left, ly), 'Notes:', font=font(44, True), fill=COLORS['text_main'])
        ly += 55
        for note in notes:
            draw.text((left, ly), '-', font=font(30), fill=COLORS['warning'])
            draw.text((left + 25, ly), str(note), font=font(30), fill=COLORS['text_secondary'])
            ly += 42
        ly += 30

    links = [q for q in (inst.get('qr_codes') or []) if q.get('url')][:3]
    if links:
        draw.text((left, ly), 'Quick Links:', font=font(44, True), fill=COLORS['text_main'])
        ly += 55
        qx = left
        for q in links:
            img.alpha_composite(qr_image(q['url'], 120), (qx, ly))
            draw = ImageDraw.Draw(img)
            if q.get('label'):
                draw.text((qx + 60, ly + 125), q['label'], font=font(26),
                          fill=COLORS['text_secondary'], anchor='ma')
            qx += 160

    draw.line([(SPLIT, 0), (SPLIT, H - 200)], fill=COLORS['accent'], width=5)

    # Right panel: date, name, status, reservations
    pad = 60
    x0 = SPLIT + pad
    wp = settings['wallpaper']
    draw.text((W - pad, 60), now.strftime('%A %d.%m.%Y'), font=font(40),
              fill=COLORS['text_secondary'], anchor='ra')
    draw.text((W - pad, 110), inst.get('display_name') or inst['name'], font=font(80, True),
              fill=COLORS['text_main'], anchor='ra')
    status = str(inst.get('status', 'Operational'))
    draw.text((W - pad, 195), f"(*) {status}", font=font(40),
              fill=COLORS['success'] if status.lower() == 'operational' else COLORS['warning'], anchor='ra')
    draw.line([(SPLIT + 50, 260), (W - 50, 260)], fill=COLORS['accent'], width=5)
    draw.text((x0, 310), wp['reservations_title'], font=font(40), fill=COLORS['text_secondary'])

    list_y = 370
    now_min = now.hour * 60 + now.minute
    # Column positions follow the real width of the time text (fonts differ per OS)
    badge_x = x0 + 25 + int(draw.textlength('00:00 - 00:00', font=font(48, True))) + 25
    name_x = badge_x + 50 + 25
    if not reservations:
        draw.text((x0, list_y), wp['no_reservations_text'], font=font(40), fill=COLORS['text_secondary'])
    for i, res in enumerate(reservations[:10]):
        y = list_y + i * 120
        active = res['start_min'] <= now_min < res['end_min']
        rounded_box(img, [(x0, y), (W - pad, y + (95 if active else 75))], row_fill(res, active))
        draw = ImageDraw.Draw(img)
        draw.text((x0 + 25, y + 10), f"{res['start']} - {res['end']}", font=font(48, True),
                  fill=COLORS['text_main'])
        if res['type']:
            badge(draw, badge_x, y + 8, res['type'])
        if active:
            draw.polygon([(x0 + 3, y + 22), (x0 + 3, y + 40), (x0 + 16, y + 31)], fill=COLORS['success'])
            draw.text((name_x, y + 55), remaining_text(res['end_min'] - now_min), font=font(28),
                      fill=COLORS['success'])
        draw.text((name_x, y + 12), str(res['user'])[:35], font=font(40), fill=COLORS['text_main'])

    bottom_bar(img, settings, now)
    return img


def finish(img, inst):
    """RGBA -> RGB and optional resize to the instrument's screen resolution."""
    out = img.convert('RGB')
    res = inst.get('resolution') or {}
    if res.get('width') and res.get('height'):
        out = out.resize((int(res['width']), int(res['height'])), Image.Resampling.LANCZOS)
    return out


def dual_monitor(single, inst):
    """Two screens side by side: a static picture + the dynamic wallpaper."""
    cfg = inst.get('dual_monitor') or {}
    w, h = single.size
    static_path = resolve_path(cfg.get('static_image'))
    if static_path and os.path.exists(static_path):
        static = Image.open(static_path).convert('RGB').resize((w, h), Image.Resampling.LANCZOS)
    else:
        static = Image.new('RGB', (w, h), rgb(COLORS['background']))
        ImageDraw.Draw(static).text((w // 2, h // 2), inst['name'], font=font(80, True),
                                    fill=COLORS['text_main'], anchor='mm')
    combined = Image.new('RGB', (w * 2, h))
    left_static = cfg.get('static_side', 'left') == 'left'
    combined.paste(static, (0 if left_static else w, 0))
    combined.paste(single, (w if left_static else 0, 0))
    return combined


# ---------------------------------------------------------------------------
# Server wallpaper (shared analysis server / RDS host)
# ---------------------------------------------------------------------------

def _metrics_panel(img, x, y, metrics):
    draw = ImageDraw.Draw(img)
    draw.text((x, y), 'System Status', font=font(44, True), fill=COLORS['text_main'])
    y += 60
    if not metrics:
        draw.text((x, y), 'Metrics not available', font=font(32), fill=COLORS['text_secondary'])
        return

    def bar(label, pct, by, sub=None):
        pct = int(round(float(pct or 0)))
        color = COLORS['error'] if pct >= 90 else COLORS['warning'] if pct >= 70 else COLORS['success']
        bx, bw = x + 100, 420
        draw.text((x, by), label, font=font(32), fill=COLORS['text_secondary'])
        draw.rounded_rectangle([(bx, by + 4), (bx + bw, by + 26)], radius=6, fill=rgb(COLORS['row']))
        draw.rounded_rectangle([(bx, by + 4), (bx + max(4, bw * pct // 100), by + 26)], radius=6, fill=color)
        draw.text((bx + bw + 12, by + 2), f"{pct}%", font=font(32), fill=COLORS['text_main'])
        if sub:
            draw.text((bx, by + 36), sub, font=font(26), fill=COLORS['text_secondary'])
            return by + 70
        return by + 50

    y = bar('CPU', metrics.get('cpu_percent'), y)
    y = bar('RAM', metrics.get('ram_percent'), y,
            f"{metrics.get('ram_used_gb', 0)} / {metrics.get('ram_total_gb', 0)} GB")
    if metrics.get('gpu_name'):
        y = bar('GPU', metrics.get('gpu_percent'), y) - 12
        total = float(metrics.get('gpu_mem_total_gb') or 0)
        used = float(metrics.get('gpu_mem_used_gb') or 0)
        bar('VRAM', used / total * 100 if total else 0, y,
            f"{used} / {total} GB  ({metrics['gpu_name']})")


def render_server(settings, sections, processes, metrics, now):
    """sections: list of {'name', 'status', 'lines': [(label, running, users)], 'reservations'}"""
    cfg = settings['server_wallpaper']
    img = background()
    draw = ImageDraw.Draw(img)
    draw.line([(SPLIT, 0), (SPLIT, H - 200)], fill=COLORS['accent'], width=5)
    col_x = SPLIT - 750 - 40

    if cfg.get('show_metrics', True):
        _metrics_panel(img, col_x, 80, metrics)
        draw = ImageDraw.Draw(img)

    # "Software you need to reserve" + logos + notice lines
    y = BAR_Y - 400
    logos = cfg.get('reserve_logos') or []
    if logos:
        draw.text((col_x, y), cfg.get('reserve_title', 'Software you need to reserve:'),
                  font=font(34, True), fill=COLORS['text_main'])
        lx = col_x
        for path in logos:
            paste_scaled(img, resolve_path(path), lx, y + 50, 120, 120)
            lx += 145
        draw = ImageDraw.Draw(img)
        y += 50 + 120 + 25
    for line in cfg.get('notice') or []:
        if isinstance(line, str):
            line = {'text': line}
        style = line.get('style', 'warning')
        big = style in ('error', 'success')
        draw.text((col_x, y), line.get('text', ''), font=font(38 if big else 32, big),
                  fill=COLORS.get(style, COLORS['warning']))
        y += 50 if big else 38

    # Right panel: one section per software
    pad = 40
    px = SPLIT + pad
    draw.text((W - pad, 40), now.strftime('%A %d.%m.%Y'), font=font(30),
              fill=COLORS['text_secondary'], anchor='ra')
    draw.text((W - pad, 80), cfg.get('title', 'Analysis Server'), font=font(64, True),
              fill=COLORS['text_main'], anchor='ra')

    top = 170
    badge_x = px + 25 + int(draw.textlength('00:00 - 00:00', font=font(34, True))) + 18
    name_x = badge_x + 28 + 18
    sec_h = (BAR_Y - top) // max(1, len(sections))
    now_min = now.hour * 60 + now.minute
    for idx, sec in enumerate(sections):
        sy = top + idx * sec_h
        if idx:
            draw.line([(SPLIT + 30, sy - 5), (W - 30, sy - 5)], fill=COLORS['accent'], width=2)
        draw.text((px, sy + 5), sec['name'], font=font(48, True), fill=COLORS['text_main'])
        ly = sy + 55
        for label, running, users, known in sec['lines']:
            prefix = f"{label}: " if label else ''
            if not known:
                text, color = f"{prefix}Status unknown", COLORS['text_secondary']
            elif running:
                who = f" ({', '.join(users)})" if users else ''
                text, color = f"{prefix}Running{who}", COLORS['success']
            else:
                text, color = f"{prefix}Not running", COLORS['text_secondary']
            draw.text((px, ly), text, font=font(30), fill=color)
            ly += 33
        if sec.get('status'):
            ok = str(sec['status']).lower() == 'operational'
            draw.text((px, ly + 2), f"(*) {sec['status']}", font=font(30),
                      fill=COLORS['success'] if ok else COLORS['warning'])
            ly += 40

        row_y = ly + 5
        max_rows = max(0, (sy + sec_h - row_y - 10) // 70)
        if not sec['reservations']:
            draw.text((px + 10, row_y + 5), settings['wallpaper']['no_reservations_text'],
                      font=font(30), fill=COLORS['text_secondary'])
        for i, res in enumerate(sec['reservations'][:max_rows]):
            y = row_y + i * 70
            active = res['start_min'] <= now_min < res['end_min']
            rounded_box(img, [(px, y), (W - pad, y + 60)], row_fill(res, active), radius=8)
            draw = ImageDraw.Draw(img)
            if active:
                draw.polygon([(px + 5, y + 14), (px + 5, y + 28), (px + 15, y + 21)], fill=COLORS['success'])
                draw.text((W - pad - 10, y + 35), remaining_text(res['end_min'] - now_min, True),
                          font=font(24), fill=COLORS['success'], anchor='ra')
            draw.text((px + 25, y + 8), f"{res['start']} - {res['end']}", font=font(34, True),
                      fill=COLORS['text_main'])
            if res['type']:
                badge(draw, badge_x, y + 15, res['type'], size=28, font_size=18)
            draw.text((name_x, y + 10), str(res['user'])[:20], font=font(30),
                      fill=COLORS['text_secondary'])

    bottom_bar(img, settings, now)
    return img.convert('RGB')
