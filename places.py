# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant, 28 December 2026: which city is near which, for a homeowner in a city without an architect.

The project owner wrote "Bannu", read that nobody is there, wrote "Lahore", and read the same again. Nothing told him that an architect
from another city can take the project (rulebook, other-city). Now the search shows the architects of the other cities at once, the
nearest city first. Only for this order: a place in degrees, good to a few kilometres. Build Smart still ranks nobody.
"""
import math
import re

PLACES = {
    # Khyber Pakhtunkhwa
    "Peshawar": (34.01, 71.58), "Mardan": (34.20, 72.05), "Swabi": (34.12, 72.47), "Nowshera": (34.01, 71.98), "Charsadda": (34.15, 71.73),
    "Kohat": (33.58, 71.44), "Hangu": (33.53, 71.06), "Karak": (33.12, 71.09), "Bannu": (32.99, 70.60), "Lakki Marwat": (32.61, 70.91),
    "Dera Ismail Khan": (31.83, 70.90), "Tank": (32.22, 70.38), "Abbottabad": (34.15, 73.22), "Haripur": (33.99, 72.93),
    "Mansehra": (34.33, 73.20), "Battagram": (34.68, 73.02), "Swat": (34.78, 72.36), "Buner": (34.51, 72.48), "Shangla": (34.89, 72.76),
    "Malakand": (34.57, 71.93), "Batkhela": (34.62, 71.97), "Dir": (35.21, 71.88), "Timergara": (34.83, 71.84), "Chitral": (35.85, 71.79),
    "Parachinar": (33.90, 70.10), "Miranshah": (33.00, 70.07), "Wana": (32.30, 69.57), "Landi Kotal": (34.10, 71.15), "Bajaur": (34.73, 71.53),
    # Punjab and Islamabad
    "Islamabad": (33.68, 73.05), "Rawalpindi": (33.60, 73.04), "Lahore": (31.55, 74.34), "Attock": (33.77, 72.36), "Taxila": (33.74, 72.80),
    "Wah Cantt": (33.77, 72.75), "Murree": (33.91, 73.39), "Jhelum": (32.94, 73.73), "Chakwal": (32.93, 72.86), "Gujrat": (32.57, 74.08),
    "Gujranwala": (32.19, 74.19), "Sialkot": (32.49, 74.53), "Narowal": (32.10, 74.87), "Sheikhupura": (31.71, 73.99), "Kasur": (31.12, 74.45),
    "Okara": (30.81, 73.45), "Sahiwal": (30.67, 73.11), "Faisalabad": (31.42, 73.08), "Jhang": (31.27, 72.32), "Toba Tek Singh": (30.97, 72.48),
    "Sargodha": (32.08, 72.67), "Khushab": (32.30, 72.35), "Mianwali": (32.58, 71.54), "Bhakkar": (31.63, 71.06), "Layyah": (30.96, 70.94),
    "Multan": (30.20, 71.47), "Muzaffargarh": (30.07, 71.19), "Dera Ghazi Khan": (30.06, 70.63), "Rajanpur": (29.10, 70.33),
    "Bahawalpur": (29.40, 71.68), "Bahawalnagar": (29.99, 73.25), "Vehari": (30.05, 72.35), "Khanewal": (30.30, 71.93), "Lodhran": (29.54, 71.63),
    "Rahim Yar Khan": (28.42, 70.30), "Mandi Bahauddin": (32.58, 73.49), "Hafizabad": (32.07, 73.69), "Chiniot": (31.72, 72.98),
    "Pakpattan": (30.34, 73.39),
    # Sindh
    "Karachi": (24.86, 67.01), "Hyderabad": (25.39, 68.37), "Sukkur": (27.70, 68.86), "Larkana": (27.56, 68.21), "Nawabshah": (26.24, 68.41),
    "Mirpur Khas": (25.53, 69.01), "Thatta": (24.75, 67.92), "Khairpur": (27.53, 68.76), "Jacobabad": (28.28, 68.44), "Dadu": (26.73, 67.78),
    "Badin": (24.66, 68.84), "Shikarpur": (27.96, 68.64), "Ghotki": (28.01, 69.32),
    # Balochistan
    "Quetta": (30.18, 67.00), "Gwadar": (25.12, 62.33), "Turbat": (26.00, 63.04), "Khuzdar": (27.81, 66.61), "Chaman": (30.92, 66.45),
    "Zhob": (31.34, 69.45), "Sibi": (29.54, 67.88), "Loralai": (30.37, 68.60), "Hub": (25.03, 66.88), "Ziarat": (30.38, 67.73),
    # Kashmir and Gilgit-Baltistan
    "Muzaffarabad": (34.37, 73.47), "Mirpur": (33.15, 73.75), "Kotli": (33.52, 73.90), "Rawalakot": (33.86, 73.76), "Bagh": (33.98, 73.78),
    "Gilgit": (35.92, 74.31), "Skardu": (35.30, 75.63), "Hunza": (36.32, 74.65),
    # abroad: where our architects work, and where many Pakistanis live
    "Abu Dhabi": (24.45, 54.38), "Dubai": (25.20, 55.27), "Sharjah": (25.35, 55.42), "Saudi Arabia": (24.71, 46.68), "Riyadh": (24.71, 46.68),
    "Jeddah": (21.49, 39.19), "Doha": (25.29, 51.53), "Muscat": (23.59, 58.41),
}
OTHER_NAMES = {"mingora": "Swat", "saidu sharif": "Swat", "pindi": "Rawalpindi", "di khan": "Dera Ismail Khan", "dg khan": "Dera Ghazi Khan",
               "wah": "Wah Cantt", "swat valley": "Swat", "lyallpur": "Faisalabad", "ryk": "Rahim Yar Khan"}


def _plain(name: str) -> str:
    """Only small letters: "D.I. Khan" is "di khan", "Bannu City" is "bannu"."""
    words = re.sub(r"[^a-z ]", "", str(name or "").lower().replace("-", " ")).split()
    return " ".join(words[:-1] if len(words) > 1 and words[-1] in ("city", "district") else words)


_SPOTS = {_plain(name): spot for name, spot in PLACES.items()} | {_plain(other): PLACES[name] for other, name in OTHER_NAMES.items()}


def is_city(name: str) -> bool:
    """A city or district of its own, not a part of one ("Saddar", "Hayatabad") and not a name we do not know."""
    return _plain(name) in _SPOTS


def distance_km(one: str, other: str) -> float | None:
    """In a straight line; None when one of them is not on the list."""
    a, b = _SPOTS.get(_plain(one)), _SPOTS.get(_plain(other))
    if a is None or b is None:
        return None
    lat1, lon1, lat2, lon2 = (math.radians(v) for v in (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def nearest_first(city: str, rows: list[dict]) -> list[dict]:
    """The rows (each with "city"), those of the nearest city first. Within a city, and for a city we do not know, the order stays."""
    if not is_city(city):
        return list(rows)
    return sorted(rows, key=lambda row: (distance_km(city, row["city"]) is None, distance_km(city, row["city"]) or 0.0))
