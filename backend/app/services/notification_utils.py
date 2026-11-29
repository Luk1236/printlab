"""Hilfsfunktionen der Meldungs-Kanäle, aus ``notification_service`` ausgelagert.

Reine Funktionen ohne Zustand: Telegram-Escaping, die Erkennung von
Cloudflare-Herausforderungen, die Prüfung von Kanal-Adressen aus der
Benutzerkonfiguration und das Beispielbild für Testmeldungen. Sie bleiben
dadurch unabhängig testbar und halten ``notification_service.py`` unter dem
Zeilenbudget (``test_file_size_budget.py``).
"""

import logging
import re
from typing import Any

import httpx

logger = logging.getLogger(__name__)


# Telegram (parse_mode="Markdown", legacy): die Zeichen, die Telegram als
# Formatierung liest und an denen ein ungewöhnlich benannter Drucker-
# oder Dateiname die GESAMTE Sendung verwerfen lässt (#T8e-09 — Telegram
# antwortet mit HTTP 400, die Meldung ist dann weg). "(" / ")" / "!" / "."
# sind im legacy-Parsen literal — sie brechen keine Sendung; sie zu escapen
# würde sichtbare Backslashes in jede Meldung schreiben.
_TELEGRAM_SPECIALS = "_*`[\\"
_TELEGRAM_UNESCAPE_RE = re.compile(r"\\([" + re.escape(_TELEGRAM_SPECIALS) + r"])")


def telegram_markdown_escape(message: str) -> str:
    """Escape Telegram-Markdown in freigegebenen Textstellen.

    Die erste Zeile (der Titel) bleibt unberührt — dort sitzt die von den
    Sendestellen gewünschte *fett*-Markierung und der Titel-Template-Text.
    Der Rest wird jedes legacy-Markdown-Sonderzeichen schützen: Namen wie
    "A1_plate_8", "*BOM_2*" oder "[backup].gcode" dürfen die Sendung nicht
    brechen (#T8e-09). Wird dieselbe Funktion auf bereits escapeten Text
    angewendet (der Reaktions-Poller schickt den gespeicherten Prompt-Körper
    erneut durch, #3046), wird vorher einmal ab-escapet — die Funktion ist
    damit gegen Doppel-Escaping idempotent.
    """
    if "\n" in message:
        title_part, body_part = message.split("\n", 1)
    else:
        title_part, body_part = message, ""
    escaped = _TELEGRAM_UNESCAPE_RE.sub(r"\1", body_part)
    specials = re.escape(_TELEGRAM_SPECIALS)
    escaped = re.sub(f"([{specials}])", lambda m: "\\" + m.group(1), escaped)
    if "\n" in message:
        return f"{title_part}\n{escaped}"
    return escaped


def clean_header_value(value: str, max_length: int = 998) -> str:
    """Text für RFC-822-Kopfpositionen (Subject/From/To) säubern (#T8e-11).

    Ein Zeilenumbruch in einem editierbaren Vorlagetitel ist klassische
    Header-Injection (ein zweiter Kopf, eine weitere Empfängerzeile). CR- und
    LF-Folgen werden zu einem Leerzeichen zusammengefasst, überlange Kopf-
    werte auf die RFC-Grenze gestutzt.
    """
    cleaned = re.sub(r"[\r\n]+", " ", str(value or "")).strip()
    return cleaned[:max_length]


# Gemeinsamer Platzhalter-Matcher: restliche `{platzhalter}` werden entfernt.
# Vor T8e-11 erlaubten die drei Renderer verschiedene Zeichenmengen
# ([a-z_]+ in notification_service und der Vorschau, [a-zA-Z0-9_]+ hier) —
# ein gemischter Platzhalter blieb dann als sichtbares {X_y}-Fragment stehen.
_TEMPLATE_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


def render_template_text(template_str: str, variables: dict[str, Any]) -> str:
    """Vorlage in einem Durchgang rendern.

    ``re.sub`` scannt ersetzte Text nicht erneut: ein Variablenwert wie ein
    Dateiname, der selbst "{printer}" enthält, wird nicht mehr vom späteren
    Replace nachgeschoben (Kreuzinjektion #T8e-11). Fehlende Variablen
    werden leer eingefügt.
    """

    def _replace(match: re.Match) -> str:
        value = variables.get(match.group(1))
        return str(value) if value is not None else ""

    return _TEMPLATE_PLACEHOLDER_RE.sub(_replace, template_str or "")


def config_int(config: dict, key: str, default: int) -> int:
    """Zahl aus Provider-Config lesen, ohne den Kanalversand zu sprengen (#T8e-15).

    Vorher lag ``int(config.get("smtp_port", 587))`` außerhalb des try-Blocks:
    ein nichtnumerischer Port war im Regelversand „irgendeine fehlgeschlagene
    Meldung“. Fehlt der Wert oder ist er unsinnig, zählt der Default.
    """
    raw = config.get(key, default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def redact_secret(text: str, secret: str | None, mask: str = "***") -> str:
    """Ein Geheimnis aus Fehlketten entfernen (#T8e-10).

    Verbindungsaufbaufehler von httpx enthalten die URL — bei Telegram also
    ``https://api.telegram.org/bot<token>/…`` — und landen über die
    Testantworten und ``last_error`` im Provider-Management und im Log. Der
    Reaktions-Poller nennt den Bot nur über ``_bot_label``; der Meldungspfad
    redigiert die Zeichenketten jetzt gleichermaßen.
    """
    if not secret or not text:
        return text
    return text.replace(str(secret), mask)


def _looks_like_cloudflare_challenge(response: httpx.Response) -> bool:
    """Return True if ``response`` looks like a Cloudflare mitigation
    interstitial (JS challenge / managed challenge / block page) rather
    than a legitimate response passed through Cloudflare.

    Self-hosted servers behind Cloudflare (Tunnel, "Bot Fight Mode", or
    "Under Attack" mode) intercept non-browser clients at the edge and
    return a challenge HTML page instead of forwarding to the origin —
    so we never reach the user's actual ntfy / webhook backend.
    Cloudflare cannot be defeated from a Python client; the user has to
    add a security-skip rule on their side. We detect the shape so the
    UI can tell them that, instead of dumping the raw HTML.

    Detection deliberately does NOT rely on ``Server: cloudflare`` alone
    — Cloudflare adds that header to every response it proxies (success
    AND legitimate origin errors), so a real 401 "wrong token" from a
    CF-fronted ntfy would false-positive into a misleading "your CF is
    blocking" message. Reliable signals: the ``cf-mitigated`` header
    (set only when CF actively mitigates) and the challenge body shape.
    """
    if response.headers.get("cf-mitigated"):
        return True
    content_type = (response.headers.get("content-type") or "").lower()
    if "html" not in content_type:
        return False
    body = (response.text or "")[:1024].lower()
    # "Just a moment..." is Cloudflare's universal challenge-page title
    # (managed challenge, JS challenge, Under Attack mode). Combined with
    # an HTML content-type this is unambiguous — no legitimate ntfy or
    # webhook backend returns HTML with that title. ``cf-chl-*`` and
    # ``challenge-platform`` cover newer / non-default CF templates.
    return "just a moment" in body or "cf-chl-bypass" in body or "cf-chl-opt" in body or "challenge-platform" in body


def _assert_safe_provider_url(url: str, *, label: str) -> str | None:
    """Validate a provider URL taken from user-supplied config.

    Returns an error message on rejection, or None when the URL is
    acceptable — the ``_send_*`` methods return ``tuple[bool, str]`` rather
    than raising, so a message is more useful here than an exception.

    Uses the LAN-service policy: self-hosting ntfy, Bark, Gotify or a webhook
    receiver on the home LAN is normal and must keep working, so loopback and
    RFC-1918 stay permitted. Cloud-metadata endpoints, numeric-encoded IPs and
    non-HTTP schemes are rejected.
    """
    from backend.app.api.routes._url_safety import assert_safe_lan_service_url

    try:
        assert_safe_lan_service_url(url, label=label)
    except ValueError as exc:
        return str(exc)
    return None


def _opaque_http_failure(response: httpx.Response, *, label: str) -> str:
    """Failure message for a provider whose destination host the user supplies.

    The response body is deliberately **not** returned to the caller. Provider
    URLs are configurable by anyone holding ``NOTIFICATIONS_CREATE`` — which
    the default Operators group carries and which does not imply
    ``SETTINGS_UPDATE`` — and ``POST /notifications/test-config`` accepts a URL
    straight from the request body without persisting anything. Echoing the
    response body there turned an intended "does my webhook work?" check into
    an authenticated read primitive against any host the PrintLab process can
    reach, including services that are not exposed to the network at all.

    Providers whose host PrintLab hardcodes (Pushover, Telegram, CallMeBot)
    keep returning the upstream body — there is no trust boundary to cross
    when the destination cannot be influenced.

    The body is logged at debug level, where it stays available to whoever
    already administers the host without being handed back over the API.
    """
    logger.debug(
        "%s delivery failed with HTTP %s; body: %s",
        label,
        response.status_code,
        (response.text or "")[:200],
    )
    return f"HTTP {response.status_code} from the configured {label} (see server logs at debug level for details)"


_sample_notification_image: bytes | None = None
_sample_notification_image_loaded = False


def _load_sample_notification_image() -> bytes | None:
    """Render the bundled app screenshot as a small JPEG.

    Stands in for a real camera snapshot on Test Configuration / test-all,
    since there's no live print to capture one from. Cached after the first
    call so we're not re-reading and resizing the file on every click.
    """
    global _sample_notification_image, _sample_notification_image_loaded
    if _sample_notification_image_loaded:
        return _sample_notification_image
    _sample_notification_image_loaded = True
    try:
        from io import BytesIO

        from PIL import Image

        from backend.app.core.config import settings

        source_path = settings.static_dir / "img" / "screenshot-desktop.png"
        with Image.open(source_path) as img:
            resized = img.convert("RGB")
            resized.thumbnail((640, 640))
            buffer = BytesIO()
            resized.save(buffer, format="JPEG", quality=85)
            _sample_notification_image = buffer.getvalue()
    except Exception as e:
        logger.warning("Failed to build sample notification image: %s", e)
        _sample_notification_image = None
    return _sample_notification_image
