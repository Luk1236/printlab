"""Direktdruck-Engine fuer Thermodrucker & CUPS-Etikettendrucker.

Unterstuetzt ohne zusaetzliche Treiber-Pakete:
- ``brother_ql_tcp``: Brother QL-Serie (z. B. QL-820NWBc, QL-810W, QL-1110NWB) per Raw-TCP Port 9100 (Raster-Protokoll)
- ``zpl_tcp``: Zebra Desktop-Serie (z. B. ZD421, ZD220, GK420d) per ZPL II ``^GFA`` auf Port 9100
- ``tspl_tcp``: TSPL-kompatible Thermodrucker (z. B. Munbyn, Rollo, iDPRT, Bixolon) per TCP Port 9100
- ``cups``: Lokal am Raspberry Pi / Linux-Host via USB angeschlossene Drucker ueber ``lp`` (CUPS)
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import shutil
import socket
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Literal

import qrcode
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

ProtocolType = Literal["brother_ql_tcp", "zpl_tcp", "tspl_tcp", "cups"]

_QUEUE_NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")

# 62 mm Breite auf 300 DPI = 720 Pixel (90 Bytes je Rasterzeile) bei Brother QL-7xx/8xx
_BROTHER_QL_62_PX = 720
_BROTHER_QL_62_BYTES = _BROTHER_QL_62_PX // 8

_MEDIA_SPEC_MM: dict[str, tuple[int, int, bool]] = {
    "62x29": (62, 29, False),  # Brother DK-11209 / Standard-Adresse
    "62": (62, 29, True),  # Brother DK-22205 Endlosrolle (Laufzeit-Hoehe)
    "40x30": (40, 30, False),  # Box / Filamentbeutel
    "74x33": (74, 33, False),  # AMS Holder klein
    "75x55": (75, 55, False),  # AMS Holder gross
    "100x150": (100, 150, False),  # DHL/Versandlabel
}

HARDWARE_PRESETS: list[dict[str, Any]] = [
    {
        "id": "brother_ql820_dk11209",
        "label": "Brother QL-820NWBc / QL-810W (DK-11209 · 62×29 mm WLAN/LAN)",
        "protocol": "brother_ql_tcp",
        "port": 9100,
        "media": "62x29",
        "dpi": 300,
        "auto_cut": True,
    },
    {
        "id": "brother_ql_endless",
        "label": "Brother QL-820NWBc / QL-810W (DK-22205 · 62 mm Endlosrolle)",
        "protocol": "brother_ql_tcp",
        "port": 9100,
        "media": "62",
        "dpi": 300,
        "auto_cut": True,
    },
    {
        "id": "zebra_zd421_lan",
        "label": "Zebra ZD421 / ZD220 (LAN · ZPL II Port 9100)",
        "protocol": "zpl_tcp",
        "port": 9100,
        "media": "62x29",
        "dpi": 300,
        "auto_cut": False,
    },
    {
        "id": "tspl_thermal_lan",
        "label": "TSPL Thermodrucker (Munbyn / Rollo LAN · Port 9100)",
        "protocol": "tspl_tcp",
        "port": 9100,
        "media": "40x30",
        "dpi": 203,
        "auto_cut": False,
    },
    {
        "id": "pi_cups_usb",
        "label": "Raspberry Pi USB-Drucker (lokal ueber CUPS / lp)",
        "protocol": "cups",
        "port": 631,
        "media": "62x29",
        "dpi": 300,
        "auto_cut": True,
    },
]

DEFAULT_LABEL_PRINTER_CONFIG: dict[str, Any] = {
    "enabled": False,
    "name": "Brother QL-820NWBc",
    "protocol": "brother_ql_tcp",
    "host": "",
    "port": 9100,
    "cups_queue": "",
    "media": "62x29",
    "dpi": 300,
    "auto_cut": True,
    "default_copies": 1,
}


def _config_path(store_file: Path | None = None) -> Path:
    if store_file is not None:
        return store_file
    return Path(settings.base_dir) / "label_printer_config.json"


def normalize_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Bereinigt und validiert die Etikettendrucker-Konfiguration."""
    merged = dict(DEFAULT_LABEL_PRINTER_CONFIG)
    if raw:
        for key in DEFAULT_LABEL_PRINTER_CONFIG:
            if key in raw and raw[key] is not None:
                merged[key] = raw[key]

    proto = str(merged["protocol"]).strip().lower()
    if proto not in ("brother_ql_tcp", "zpl_tcp", "tspl_tcp", "cups"):
        proto = "brother_ql_tcp"
    merged["protocol"] = proto
    merged["enabled"] = bool(merged["enabled"])
    merged["name"] = str(merged["name"] or "Etikettendrucker").strip()[:80]
    merged["host"] = str(merged["host"] or "").strip()[:253]
    try:
        port = int(merged["port"])
    except (TypeError, ValueError):
        port = 9100
    merged["port"] = max(1, min(65535, port))
    merged["cups_queue"] = str(merged["cups_queue"] or "").strip()[:128]
    media = str(merged["media"] or "62x29").strip()
    merged["media"] = media if media in _MEDIA_SPEC_MM else "62x29"
    try:
        dpi = int(merged["dpi"])
    except (TypeError, ValueError):
        dpi = 300
    merged["dpi"] = 203 if dpi == 203 else 300
    merged["auto_cut"] = bool(merged["auto_cut"])
    try:
        copies = int(merged["default_copies"])
    except (TypeError, ValueError):
        copies = 1
    merged["default_copies"] = max(1, min(20, copies))
    return merged


def load_label_printer_config(store_file: Path | None = None) -> dict[str, Any]:
    """Laedt die gespeicherte Etikettendrucker-Konfiguration."""
    path = _config_path(store_file)
    if not path.is_file():
        return dict(DEFAULT_LABEL_PRINTER_CONFIG)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return normalize_config(raw if isinstance(raw, dict) else {})
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Konnte label_printer_config.json nicht lesen (%s); nutze Standard.", exc)
        return dict(DEFAULT_LABEL_PRINTER_CONFIG)


def save_label_printer_config(config: dict[str, Any], store_file: Path | None = None) -> dict[str, Any]:
    """Speichert die Etikettendrucker-Konfiguration atomar."""
    cleaned = normalize_config(config)
    path = _config_path(store_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(cleaned, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_path, path)
    return cleaned


def _prepare_mono_bitmap(image: Image.Image, target_width_px: int | None = None) -> tuple[bytes, int, int]:
    """Skaliert optional auf ``target_width_px`` und liefert gepackte 1-Bit-Bytes (MSB first)."""
    gray = image.convert("L")
    if target_width_px and gray.width > 0:
        if gray.width > target_width_px:
            scale = target_width_px / gray.width
            new_h = max(1, int(round(gray.height * scale)))
            gray = gray.resize((target_width_px, new_h), Image.Resampling.LANCZOS)
        # Zentriert oder buendig in Zielbreite einbetten
        canvas_img = Image.new("L", (target_width_px, gray.height), 255)
        offset_x = max(0, (target_width_px - gray.width) // 2)
        canvas_img.paste(gray, (offset_x, 0))
        gray = canvas_img

    # Schwelle 180: schwarzer Punkt = 1
    mono = gray.point(lambda px: 1 if px < 180 else 0, mode="1")
    width, height = mono.size
    row_bytes = (width + 7) // 8
    raw = bytearray(height * row_bytes)
    pixels = mono.load()
    for y in range(height):
        row_offset = y * row_bytes
        for x in range(width):
            if pixels[x, y]:
                raw[row_offset + (x >> 3)] |= 0x80 >> (x & 7)
    return bytes(raw), width, height


def encode_brother_ql_raster(
    image: Image.Image,
    *,
    media: str = "62x29",
    auto_cut: bool = True,
    copies: int = 1,
) -> bytes:
    """Erzeugt nativen Brother-QL-Rasterstrom fuer QL-800/QL-810W/QL-820NWBc (Port 9100)."""
    width_mm, length_mm, is_continuous = _MEDIA_SPEC_MM.get(media, (62, 29, False))
    # Brother QL erwartet horizontale Spiegelung im 720-px-Raster
    mirrored = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    packed, _, height = _prepare_mono_bitmap(mirrored, target_width_px=_BROTHER_QL_62_PX)

    buf = bytearray()
    # 200-Byte Invalidate + ESC @ Reset
    buf.extend(b"\x00" * 200)
    buf.extend(b"\x1b@")
    # Switch dynamic command mode -> Raster (ESC i a 0x01)
    buf.extend(b"\x1bia\x01")

    page_count = max(1, min(20, int(copies)))
    for copy_idx in range(page_count):
        # Print information command: ESC i z
        # Flags: 0x80 (quality unused=0), 0x02 media type valid, 0x04 width valid, 0x08 length valid
        media_type = 0x0A if is_continuous else 0x0B
        len_val = 0 if is_continuous else length_mm
        flags = 0x8E if not is_continuous else 0x86
        buf.extend(b"\x1biz")
        buf.extend(
            struct.pack("<BBBBIBBB", flags, media_type, width_mm, len_val, height, 0 if copy_idx == 0 else 1, 0, 0)
        )

        # Various mode settings: auto cut bit 0x40
        buf.extend(b"\x1biM" + (b"\x40" if auto_cut else b"\x00"))
        # Expanded mode: cut at end (0x08)
        buf.extend(b"\x1biK" + (b"\x08" if auto_cut else b"\x00"))
        # Margin: 35 dots (0x23) for continuous, 0 for die-cut
        buf.extend(b"\x1bid" + (b"\x23\x00" if is_continuous else b"\x00\x00"))

        for y in range(height):
            row = packed[y * _BROTHER_QL_62_BYTES : (y + 1) * _BROTHER_QL_62_BYTES]
            buf.extend(b"g\x00")
            buf.append(_BROTHER_QL_62_BYTES)
            buf.extend(row)

        # Form feed / Print with feeding at final copy
        buf.append(0x1A if copy_idx == page_count - 1 else 0x0C)

    return bytes(buf)


def encode_zpl_graphic(image: Image.Image, *, copies: int = 1) -> bytes:
    """Erzeugt ZPL II ``^XA...^GFA...^XZ`` fuer Zebra ZD421 / ZD220 / GK420d."""
    packed, width, height = _prepare_mono_bitmap(image)
    row_bytes = (width + 7) // 8
    total_bytes = len(packed)
    hex_payload = packed.hex().upper()
    copy_count = max(1, min(20, int(copies)))
    zpl = (
        f"^XA\n"
        f"^PW{width}\n"
        f"^LL{height}\n"
        f"^FO0,0^GFA,{total_bytes},{total_bytes},{row_bytes},{hex_payload}^FS\n"
        f"^PQ{copy_count},0,1,Y\n"
        f"^XZ\n"
    )
    return zpl.encode("ascii")


def encode_tspl_bitmap(
    image: Image.Image,
    *,
    width_mm: int = 62,
    height_mm: int = 29,
    copies: int = 1,
) -> bytes:
    """Erzeugt TSPL-Druckbefehle (``BITMAP``) fuer Munbyn / Rollo / iDPRT."""
    packed, width, height = _prepare_mono_bitmap(image)
    row_bytes = (width + 7) // 8
    # TSPL BITMAP erwartet 0 = schwarzer Punkt, 1 = weiss (Invertierung von packed)
    inverted = bytes(b ^ 0xFF for b in packed)
    copy_count = max(1, min(20, int(copies)))
    header = (
        f"SIZE {int(width_mm)} mm, {int(height_mm)} mm\r\n"
        f"GAP 2 mm, 0 mm\r\n"
        f"DIRECTION 1\r\n"
        f"CLS\r\n"
        f"BITMAP 0,0,{row_bytes},{height},0,"
    ).encode("ascii")
    footer = f"\r\nPRINT {copy_count},1\r\n".encode("ascii")
    return header + inverted + footer


def _load_label_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
    ]
    for cand in candidates:
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def render_custom_label_image(
    title: str,
    subtitle: str = "",
    qr_payload: str = "",
    *,
    width_mm: int = 62,
    height_mm: int = 29,
    dpi: int = 300,
) -> Image.Image:
    """Rendert ein scharfes 1-Bit-freundliches Etikett (Lagerort, Box, Test) per Pillow + QRCode."""
    px_per_mm = dpi / 25.4
    w_px = max(200, int(round(width_mm * px_per_mm)))
    h_px = max(120, int(round(height_mm * px_per_mm)))

    img = Image.new("RGB", (w_px, h_px), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    pad = max(10, h_px // 14)
    text_x = pad
    qr_box_size = 0
    if qr_payload.strip():
        qr = qrcode.QRCode(border=1, box_size=1, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(qr_payload.strip())
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        qr_box_size = max(64, h_px - pad * 2)
        qr_img = qr_img.resize((qr_box_size, qr_box_size), Image.Resampling.NEAREST)
        img.paste(qr_img, (pad, pad))
        text_x = pad * 2 + qr_box_size

    title_font = _load_label_font(max(18, int(h_px * 0.19)))
    sub_font = _load_label_font(max(13, int(h_px * 0.12)))

    max_chars = max(10, int((w_px - text_x - pad) / max(8, int(h_px * 0.095))))
    clean_title = (title or "PrintLab").strip()[: max_chars * 2]
    clean_sub = (subtitle or "").strip()[: max_chars * 3]

    draw.text((text_x, pad + 2), clean_title[:max_chars], fill=(0, 0, 0), font=title_font)
    second_line_y = pad + int(h_px * 0.28)
    if len(clean_title) > max_chars:
        draw.text((text_x, second_line_y), clean_title[max_chars : max_chars * 2], fill=(0, 0, 0), font=title_font)
        second_line_y += int(h_px * 0.24)
    if clean_sub:
        draw.text((text_x, second_line_y + 4), clean_sub[:max_chars], fill=(35, 35, 35), font=sub_font)
        if len(clean_sub) > max_chars:
            draw.text(
                (text_x, second_line_y + int(h_px * 0.17)),
                clean_sub[max_chars : max_chars * 2],
                fill=(35, 35, 35),
                font=sub_font,
            )

    return img


def render_custom_label_pdf(
    title: str,
    subtitle: str = "",
    qr_payload: str = "",
    *,
    width_mm: int = 62,
    height_mm: int = 29,
    dpi: int = 300,
) -> bytes:
    """Verpackt das gerenderte Etikett in ein exaktes PDF (fuer CUPS / Browser-Download)."""
    img = render_custom_label_image(title, subtitle, qr_payload, width_mm=width_mm, height_mm=height_mm, dpi=dpi)
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")
    img_buf.seek(0)

    pdf_buf = io.BytesIO()
    c = rl_canvas.Canvas(pdf_buf, pagesize=(width_mm * mm, height_mm * mm))
    c.drawImage(ImageReader(img_buf), 0, 0, width=width_mm * mm, height=height_mm * mm)
    c.showPage()
    c.save()
    return pdf_buf.getvalue()


def send_raw_tcp(host: str, port: int, payload: bytes, timeout: float = 8.0) -> None:
    """Sendet rohe Druckdaten (Brother Raster, ZPL oder TSPL) per TCP Socket."""
    clean_host = (host or "").strip()
    if not clean_host:
        raise ValueError("Drucker-IP bzw. Hostname fehlt.")
    if not (1 <= int(port) <= 65535):
        raise ValueError(f"Ungueltiger Port: {port}")
    with socket.create_connection((clean_host, int(port)), timeout=timeout) as sock:
        sock.sendall(payload)


def discover_cups_queues() -> list[str]:
    """Listet lokal ueber CUPS eingerichtete Druckwarteschlangen (via lpstat -p)."""
    lpstat = shutil.which("lpstat")
    if not lpstat:
        return []
    proc = subprocess.run([lpstat, "-p"], capture_output=True, text=True, timeout=5.0, check=False)
    queues: list[str] = []
    for line in (proc.stdout or "").splitlines():
        parts = line.strip().split()
        # Englisch: "printer Brother_QL_820 is idle." / Deutsch: "Drucker Brother_QL_820 ist..."
        if len(parts) >= 2 and parts[0].lower() in ("printer", "drucker"):
            queues.append(parts[1])
    return queues


def send_cups_pdf(queue: str, pdf_bytes: bytes, *, copies: int = 1) -> None:
    """Druckt ein PDF direkt ueber ``lp`` (CUPS) auf einen lokal verbundenen Etikettendrucker."""
    clean_queue = (queue or "").strip()
    if not _QUEUE_NAME_RE.match(clean_queue):
        raise ValueError("Ungueltiger CUPS-Druckername.")
    lp_bin = shutil.which("lp")
    if not lp_bin:
        raise RuntimeError("CUPS CLI 'lp' ist auf diesem System nicht verfuegbar.")

    copy_count = max(1, min(20, int(copies)))
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=True) as tmp:
        tmp.write(pdf_bytes)
        tmp.flush()
        proc = subprocess.run(
            [lp_bin, "-d", clean_queue, "-n", str(copy_count), "-o", "fit-to-page", tmp.name],
            capture_output=True,
            text=True,
            timeout=15.0,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f"lp exit {proc.returncode}").strip()
            raise RuntimeError(f"CUPS-Druck fehlgeschlagen: {err[:240]}")


def _template_to_media(template: str, fallback_media: str) -> str:
    if template == "box_40x30":
        return "40x30"
    if template == "box_62x29":
        return "62x29"
    if template == "ams_holder_74x33":
        return "74x33"
    if template == "ams_holder_75x55":
        return "75x55"
    return fallback_media


def dispatch_label_print(
    config: dict[str, Any],
    *,
    png_images: list[bytes] | None = None,
    pil_images: list[Image.Image] | None = None,
    pdf_bytes: bytes | None = None,
    template: str = "box_62x29",
    copies: int | None = None,
) -> dict[str, Any]:
    """Sendet Etiketten an den konfigurierten Etikettendrucker."""
    cfg = normalize_config(config)
    if not cfg["enabled"]:
        raise ValueError("Etikettendrucker ist deaktiviert. Bitte zuerst in Einstellungen → System aktivieren.")

    copy_count = max(1, min(20, int(copies if copies is not None else cfg["default_copies"])))
    protocol = cfg["protocol"]
    media = _template_to_media(template, cfg["media"])
    w_mm, h_mm, _ = _MEDIA_SPEC_MM.get(media, (62, 29, False))

    if protocol == "cups":
        if not pdf_bytes:
            raise ValueError("CUPS-Druck benoetigt PDF-Daten.")
        send_cups_pdf(cfg["cups_queue"], pdf_bytes, copies=copy_count)
        return {
            "ok": True,
            "protocol": "cups",
            "queue": cfg["cups_queue"],
            "copies": copy_count,
            "pages": 1,
            "bytes_sent": len(pdf_bytes),
        }

    images: list[Image.Image] = list(pil_images or [])
    if not images and png_images:
        for raw_png in png_images:
            images.append(Image.open(io.BytesIO(raw_png)))

    if not images:
        raise ValueError("Keine Etikettenbilder zum Drucken vorhanden.")

    payload = bytearray()
    for img in images:
        if protocol == "brother_ql_tcp":
            payload.extend(encode_brother_ql_raster(img, media=media, auto_cut=cfg["auto_cut"], copies=copy_count))
        elif protocol == "zpl_tcp":
            payload.extend(encode_zpl_graphic(img, copies=copy_count))
        elif protocol == "tspl_tcp":
            payload.extend(encode_tspl_bitmap(img, width_mm=w_mm, height_mm=h_mm, copies=copy_count))

    send_raw_tcp(cfg["host"], int(cfg["port"]), bytes(payload))
    return {
        "ok": True,
        "protocol": protocol,
        "host": cfg["host"],
        "port": cfg["port"],
        "media": media,
        "copies": copy_count,
        "pages": len(images),
        "bytes_sent": len(payload),
    }
