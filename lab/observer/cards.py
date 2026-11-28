"""Read-only card presentation data from the pinned local catalog.

Rules-facing text and stats come from compiled canonical definitions. Artwork
references come only from matching printings in data/allCards.json and point at
Ravensburger's image service. This module never downloads artwork or imports an
engine. An image is presentation, not an alternative source of current rules text.
"""
from functools import lru_cache
import json
from pathlib import Path
import re
from urllib.parse import urlsplit


OFFICIAL_IMAGE_HOSTS = frozenset({"api.lorcana.ravensburger.com"})
IMAGE_CSP_SOURCES = tuple("https://" + host for host in sorted(OFFICIAL_IMAGE_HOSTS))
CARD_ID = re.compile(r"card:[0-9]+\Z")
IMAGE_PATH = re.compile(r"/images/[A-Za-z0-9_/-]+\.(?:jpg|jpeg|png|webp)\Z", re.IGNORECASE)
MAX_SOURCE_BYTES = 64 * 1024 * 1024


def safe_card_image_reference(value):
    """Return an approved absolute HTTPS image URL, or None.

    The allowlist is exact, not a suffix check. Credentials, ports, query strings,
    fragments, encoded paths, SVGs and path traversal are rejected. These are URLs
    to render directly in an image element, never arbitrary server proxy targets.
    """
    if not isinstance(value, str) or not value or len(value) > 2048:
        return None
    if not value.isascii() or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    if any(c in value for c in ("%", "\\", "?", "#")):
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname
        if (parts.scheme != "https" or host not in OFFICIAL_IMAGE_HOSTS
                or parts.username is not None or parts.password is not None or parts.port is not None
                or parts.query or parts.fragment):
            return None
    except ValueError:
        return None
    if not IMAGE_PATH.fullmatch(parts.path) or "//" in parts.path:
        return None
    if any(segment in {".", "..", ""} for segment in parts.path.split("/")[1:]):
        return None
    return "https://" + host + parts.path


def _stamp(root, relative):
    p = root / relative
    try:
        if not p.resolve().is_relative_to(root) or not p.is_file():
            return None
        stat = p.stat()
        if stat.st_size > MAX_SOURCE_BYTES:
            return None
        return stat.st_mtime_ns, stat.st_size
    except (OSError, RuntimeError):
        return None


def _load(root, relative, stamp):
    if stamp is None:
        return {}
    try:
        with (root / relative).open("rb") as stream:
            raw = stream.read(MAX_SOURCE_BYTES + 1)
        if len(raw) > MAX_SOURCE_BYTES:
            return {}
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, UnicodeError):
        return {}


def _source_id(value):
    if isinstance(value, bool):
        return None
    text = str(value)
    if text.startswith("card:"):
        return text if CARD_ID.fullmatch(text) else None
    return "card:" + text if text.isascii() and text.isdigit() else None


def _aliases(cid, card, raw_by_id):
    aliases = {cid, card.get("label", "")}
    for alias in card.get("printed_name_aliases", []):
        if isinstance(alias, str):
            aliases.add(alias)
    for printing in card.get("printing_aliases", []):
        if not isinstance(printing, dict):
            continue
        pid = _source_id(printing.get("id")) or _source_id(printing.get("source_id"))
        if pid:
            aliases.add(pid)
            raw_name = raw_by_id.get(pid, {}).get("fullName")
            if isinstance(raw_name, str):
                aliases.add(raw_name)
        if isinstance(printing.get("label"), str):
            aliases.add(printing["label"])
    raw_name = raw_by_id.get(cid, {}).get("fullName")
    if isinstance(raw_name, str):
        aliases.add(raw_name)
    # Bare character names are deliberately not aliases: several versions share them.
    return sorted(a for a in aliases if isinstance(a, str) and a)


@lru_cache(maxsize=2)
def _catalog(root_text, raw_stamp, compiled_stamp):
    root = Path(root_text)
    raw = _load(root, "data/allCards.json", raw_stamp)
    compiled = _load(root, "output/core/executable.json", compiled_stamp)
    definitions = compiled.get("definitions", {})
    if not isinstance(definitions, dict):
        return {}
    raw_by_id = {}
    for card in raw.get("cards", []) if isinstance(raw.get("cards"), list) else []:
        if isinstance(card, dict) and (cid := _source_id(card.get("id"))):
            raw_by_id[cid] = card
    result = {}
    for cid, card in sorted(definitions.items()):
        if not isinstance(cid, str) or not CARD_ID.fullmatch(cid) or not isinstance(card, dict):
            continue
        name = card.get("label") or raw_by_id.get(cid, {}).get("fullName") or cid
        aliases = _aliases(cid, card, raw_by_id)
        # Prefer this canonical printing; if it has no safe artwork, try a known
        # alternate printing. Preserve the image's actual printing identity.
        printing_ids = [cid] + sorted(a for a in aliases if CARD_ID.fullmatch(a) and a != cid)
        image_url, printing_id, printing_identifier = None, None, None
        for pid in printing_ids:
            printing = raw_by_id.get(pid, {})
            images = printing.get("images", {})
            if not isinstance(images, dict):
                continue
            image_url = safe_card_image_reference(images.get("full"))
            if image_url:
                printing_id, printing_identifier = pid, printing.get("fullIdentifier")
                break
        colors = card.get("colors", [])
        colors = [c for c in colors if isinstance(c, str)] if isinstance(colors, list) else []
        result[cid] = {
            "id": cid, "name": name, "aliases": aliases,
            "image_url": image_url, "image_alt": name,
            "image_printing_id": printing_id, "image_printing_identifier": printing_identifier,
            "fallback_label": f"{name} — card image unavailable",
            "cost": card.get("cost"), "type": card.get("type"),
            "colors": colors, "inks": colors,
            "inkable": card.get("inkable"), "lore": card.get("lore"),
            "strength": card.get("strength"), "willpower": card.get("willpower"),
            "text": card.get("source_text", ""),
        }
    return result


def card_catalog(root):
    """Return canonical-card-id -> presentation metadata, cached by source mtimes/size.

    Treat the returned mapping as read-only. Missing/corrupt raw artwork data keeps
    compiled metadata with image_url=None and an accessible fallback label. A
    missing compiled catalog returns an empty mapping rather than changing scope.
    """
    root = Path(root).resolve()
    return _catalog(str(root), _stamp(root, "data/allCards.json"), _stamp(root, "output/core/executable.json"))


def alias_index(catalog):
    """Return exact full-name and printing-id aliases to canonical ids.

    Ambiguous names are omitted; a canonical card id always identifies itself.
    This prevents a common base name from resolving to an arbitrary version.
    """
    choices = {}
    for cid, card in catalog.items():
        for alias in card.get("aliases", []):
            choices.setdefault(alias, set()).add(cid)
    result = {a: next(iter(ids)) for a, ids in choices.items() if len(ids) == 1}
    result.update({cid: cid for cid in catalog})
    return result


def resolve_card(catalog, reference, aliases=None):
    """Resolve a canonical/printing id or exact full card name, else return None."""
    if not isinstance(reference, (str, int)) or isinstance(reference, bool):
        return None
    key = str(reference)
    cid = _source_id(key)
    index = aliases if aliases is not None else alias_index(catalog)
    canonical = key if key in catalog else index.get(key)
    if canonical is None and cid:
        canonical = cid if cid in catalog else index.get(cid)
    return catalog.get(canonical) if canonical else None
