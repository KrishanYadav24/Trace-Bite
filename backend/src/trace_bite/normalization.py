"""Deterministic normalization for investigation observations."""

from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
import re
from unicodedata import normalize
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SYMPTOMS = {
    "diarrhea": "diarrhoea", "loose stools": "diarrhoea", "loose motions": "diarrhoea",
    "emesis": "vomiting", "vomit": "vomiting", "abdominal pain": "abdominal cramps",
    "stomach pain": "abdominal cramps", "stomach cramps": "abdominal cramps",
    "feverish": "fever",
}
INGREDIENTS = {"curd": "yogurt", "yoghurt": "yogurt", "tomatoes": "tomato",
               "garbanzo beans": "chickpea", "chickpeas": "chickpea"}
UNITS = {
    "kg": ("g", Decimal(1000)), "kilogram": ("g", Decimal(1000)), "kilograms": ("g", Decimal(1000)),
    "g": ("g", Decimal(1)), "gram": ("g", Decimal(1)), "grams": ("g", Decimal(1)),
    "mg": ("g", Decimal("0.001")), "l": ("ml", Decimal(1000)), "litre": ("ml", Decimal(1000)),
    "liter": ("ml", Decimal(1000)), "litres": ("ml", Decimal(1000)), "liters": ("ml", Decimal(1000)),
    "ml": ("ml", Decimal(1)), "millilitres": ("ml", Decimal(1)), "milliliters": ("ml", Decimal(1)),
    "pcs": ("count", Decimal(1)), "piece": ("count", Decimal(1)), "pieces": ("count", Decimal(1)),
    "count": ("count", Decimal(1)),
}
UNKNOWN = {"unknown", "not known", "not reported", "n a", "unsure", "unspecified"}


def spelling(value):
    if not isinstance(value, str):
        return ""
    return " ".join(re.findall(r"[^\W_]+", normalize("NFKC", value).casefold()))


def label(value, kind="name"):
    normal = spelling(value)
    if not normal:
        return {"raw": value, "normalized": None, "state": "missing"}
    if normal in UNKNOWN:
        return {"raw": value, "normalized": None, "state": "unknown"}
    aliases = SYMPTOMS if kind == "symptom" else INGREDIENTS if kind == "ingredient" else {}
    return {"raw": value, "normalized": aliases.get(normal, normal), "state": "known"}


def time_value(value, zone=None):
    """Convert trusted ISO fields only. A date-only input is never promoted to an exact time."""
    if value is None:
        return None
    if isinstance(value, dict):
        zone = value.get("timezone") or zone
        value = value.get("start")
    try:
        if isinstance(value, str) and len(value) == 10:
            if not zone:
                return None
            instant = datetime.combine(date.fromisoformat(value), time.min, ZoneInfo(zone))
        elif isinstance(value, str):
            instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        elif isinstance(value, datetime):
            instant = value
        else:
            return None
        if instant.tzinfo is None:
            if not zone:
                return None
            first = instant.replace(tzinfo=ZoneInfo(zone), fold=0)
            second = instant.replace(tzinfo=ZoneInfo(zone), fold=1)
            if first.utcoffset() != second.utcoffset():
                return None
            instant = first
        return instant.astimezone(timezone.utc)
    except (ValueError, ZoneInfoNotFoundError, OverflowError):
        return None


def interval(start, end, precision, zone=None):
    lower, upper = time_value(start, zone), time_value(end, zone)
    state = precision if precision in {"unknown", "missing"} else "known"
    if state == "known" and (lower is None or upper is None or upper < lower):
        state = "invalid"
    return {"raw": {"start": start, "end": end, "precision": precision, "timezone": zone},
            "start": lower if state == "known" else None, "end": upper if state == "known" else None,
            "precision": precision, "state": state}


def quantity(value, unit):
    raw = {"quantity": str(value) if value is not None else None, "unit": unit}
    if value is None or not spelling(unit):
        return {"raw": raw, "normalized": None, "state": "missing"}
    try:
        numeric = Decimal(str(value))
        if not numeric.is_finite() or numeric <= 0:
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        return {"raw": raw, "normalized": None, "state": "invalid"}
    conversion = UNITS.get(spelling(unit))
    return {"raw": raw, "normalized": {"quantity": format(numeric * conversion[1], "f"), "unit": conversion[0]}
            if conversion else None, "state": "known" if conversion else "unknown_unit"}


def coordinates(lat, lon):
    raw = {"latitude": lat, "longitude": lon}
    if lat is None or lon is None:
        return {"raw": raw, "normalized": None, "state": "missing"}
    try:
        valid = -90 <= float(lat) <= 90 and -180 <= float(lon) <= 180
    except (TypeError, ValueError, OverflowError):
        valid = False
    return {"raw": raw, "normalized": {"latitude": float(lat), "longitude": float(lon)} if valid else None,
            "state": "known" if valid else "invalid"}


def resolve_name(raw, entities, *, kind="name"):
    """Resolve one canonical label or scoped alias. Similar spellings are suggestions only."""
    observation = label(raw, kind)
    sought = observation["normalized"]
    if not sought:
        return {**observation, "id": None, "candidates": []}
    exact, possible = set(), {}
    for identifier, names in entities:
        for name in names:
            target = label(name, kind)["normalized"]
            if not target:
                continue
            if sought == target:
                exact.add(identifier)
            elif len(sought) >= 4 and len(target) >= 4:
                score = SequenceMatcher(None, sought, target, autojunk=False).ratio()
                if score >= 0.82:
                    possible[identifier] = max(possible.get(identifier, 0), score)
    if len(exact) == 1:
        return {**observation, "id": next(iter(exact)), "state": "exact", "candidates": sorted(exact)}
    alternatives = sorted(exact) if exact else [key for key, _ in sorted(possible.items(), key=lambda pair: (-pair[1], pair[0]))[:8]]
    return {**observation, "id": None, "state": "ambiguous" if alternatives else "unresolved", "candidates": alternatives}


def batch_reference(raw, entities, *, product_id=None, supplier_id=None):
    """Preserve product/supplier context because identical lot labels may be reused."""
    subset = [
        (item["id"], [item["label"]]) for item in entities
        if (product_id is None or item["product_id"] == product_id)
        and (supplier_id is None or item["supplier_id"] == supplier_id)
    ]
    found = resolve_name(raw, subset)
    if found["state"] == "exact" and product_id is None and supplier_id is None:
        return {**found, "id": None, "state": "unscoped_candidate"}
    return found
