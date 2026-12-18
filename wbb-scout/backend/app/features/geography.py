"""Geography: Census regions/divisions, states, recruiting metros (with coordinates) and countries.

Cities are placed with US Census Gazetteer coordinates, then assigned to the nearest
recruiting metro within METRO_RADIUS_MI (else "Rest of <state>").
"""

from __future__ import annotations

import math
from functools import lru_cache

REGIONS = {
    "West": ["CA", "OR", "WA", "NV", "AZ", "UT", "ID", "MT", "WY", "CO", "NM", "AK", "HI"],
    "Midwest": ["ND", "SD", "NE", "KS", "MN", "IA", "MO", "WI", "IL", "IN", "MI", "OH"],
    "South": ["TX", "OK", "AR", "LA", "MS", "AL", "TN", "KY", "GA", "FL", "SC", "NC", "VA", "WV", "DE", "MD", "DC"],
    "Northeast": ["PA", "NY", "NJ", "CT", "RI", "MA", "VT", "NH", "ME"],
}
DIVISIONS = {
    "New England": ["CT", "ME", "MA", "NH", "RI", "VT"],
    "Mid-Atlantic": ["NJ", "NY", "PA"],
    "East North Central": ["IL", "IN", "MI", "OH", "WI"],
    "West North Central": ["IA", "KS", "MN", "MO", "NE", "ND", "SD"],
    "South Atlantic": ["DE", "DC", "FL", "GA", "MD", "NC", "SC", "VA", "WV"],
    "East South Central": ["AL", "KY", "MS", "TN"],
    "West South Central": ["AR", "LA", "OK", "TX"],
    "Mountain": ["AZ", "CO", "ID", "MT", "NV", "NM", "UT", "WY"],
    "Pacific": ["AK", "CA", "HI", "OR", "WA"],
}
STATE_TO_REGION = {st: r for r, sts in REGIONS.items() for st in sts}
STATE_TO_DIVISION = {st: d for d, sts in DIVISIONS.items() for st in sts}

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky",
    "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire",
    "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
STATE_FIPS = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08", "CT": "09", "DE": "10", "DC": "11",
    "FL": "12", "GA": "13", "HI": "15", "ID": "16", "IL": "17", "IN": "18", "IA": "19", "KS": "20", "KY": "21",
    "LA": "22", "ME": "23", "MD": "24", "MA": "25", "MI": "26", "MN": "27", "MS": "28", "MO": "29", "MT": "30",
    "NE": "31", "NV": "32", "NH": "33", "NJ": "34", "NM": "35", "NY": "36", "NC": "37", "ND": "38", "OH": "39",
    "OK": "40", "OR": "41", "PA": "42", "RI": "44", "SC": "45", "SD": "46", "TN": "47", "TX": "48", "UT": "49",
    "VT": "50", "VA": "51", "WA": "53", "WV": "54", "WI": "55", "WY": "56",
}
NAME_TO_STATE = {v.lower(): k for k, v in STATE_NAMES.items()} | {"washington d.c.": "DC", "washington, d.c.": "DC"}

# Recruiting metros (name, lat, lon). Cities within METRO_RADIUS_MI of a centroid roll up to it.
METROS = [
    ("Bay Area", 37.65, -122.15), ("Los Angeles", 34.05, -118.25), ("Inland Empire", 33.98, -117.37),
    ("Orange County", 33.72, -117.83), ("San Diego", 32.85, -117.12), ("Sacramento", 38.58, -121.49),
    ("Fresno", 36.74, -119.79), ("Portland", 45.52, -122.68), ("Seattle", 47.55, -122.25), ("Spokane", 47.66, -117.43),
    ("Boise", 43.6, -116.2), ("Salt Lake City", 40.7, -111.9), ("Las Vegas", 36.17, -115.14), ("Phoenix", 33.45, -112.07),
    ("Tucson", 32.22, -110.97), ("Albuquerque", 35.08, -106.65), ("Denver", 39.74, -104.99),
    ("Dallas–Fort Worth", 32.85, -97.0), ("Houston", 29.76, -95.37), ("San Antonio", 29.42, -98.49),
    ("Austin", 30.27, -97.74), ("Oklahoma City", 35.47, -97.52), ("Tulsa", 36.15, -95.99), ("Kansas City", 39.1, -94.58),
    ("Wichita", 37.69, -97.34), ("Omaha", 41.26, -95.94), ("Des Moines", 41.59, -93.62),
    ("Minneapolis–St. Paul", 44.97, -93.2), ("Milwaukee", 43.04, -87.91), ("Madison", 43.07, -89.4),
    ("Chicago", 41.88, -87.75), ("Indianapolis", 39.77, -86.16), ("Detroit", 42.4, -83.2), ("Grand Rapids", 42.96, -85.67),
    ("Columbus", 39.96, -83.0), ("Cleveland", 41.45, -81.69), ("Cincinnati", 39.1, -84.51), ("Pittsburgh", 40.44, -79.99),
    ("St. Louis", 38.63, -90.2), ("Louisville", 38.25, -85.76), ("Lexington", 38.04, -84.5), ("Nashville", 36.16, -86.78),
    ("Memphis", 35.15, -90.05), ("Knoxville", 35.96, -83.92), ("Birmingham", 33.52, -86.8), ("Huntsville", 34.73, -86.59),
    ("Jackson (MS)", 32.3, -90.18), ("New Orleans", 29.95, -90.07), ("Baton Rouge", 30.45, -91.15),
    ("Little Rock", 34.75, -92.29), ("Atlanta", 33.75, -84.39), ("Charlotte", 35.23, -80.84),
    ("Raleigh–Durham", 35.9, -78.75), ("Greensboro", 36.07, -79.79), ("Columbia (SC)", 34.0, -81.03),
    ("Greenville (SC)", 34.85, -82.4), ("Charleston (SC)", 32.78, -79.93), ("Jacksonville", 30.33, -81.66),
    ("Orlando", 28.54, -81.38), ("Tampa Bay", 27.95, -82.46), ("South Florida", 26.1, -80.2),
    ("Richmond", 37.54, -77.44), ("Hampton Roads", 36.85, -76.29), ("DMV", 38.9, -77.03), ("Baltimore", 39.29, -76.61),
    ("Philadelphia", 39.95, -75.17), ("New York City", 40.71, -74.0), ("North Jersey", 40.85, -74.3),
    ("Long Island", 40.8, -73.3), ("Hartford", 41.76, -72.68), ("Boston", 42.36, -71.06), ("Buffalo", 42.89, -78.88),
    ("Rochester (NY)", 43.16, -77.61), ("Albany", 42.65, -73.75), ("Honolulu", 21.31, -157.86),
]
METRO_RADIUS_MI = 45
METRO_COORDS = {m[0]: (m[1], m[2]) for m in METROS}

# Grassroots/exposure hubs (subset of metros) used for the exposure-bias hypothesis
EXPOSURE_HUBS = {"Bay Area", "Los Angeles", "Orange County", "Inland Empire", "DMV", "Chicago",
                 "Dallas–Fort Worth", "Houston", "Atlanta", "New York City", "North Jersey"}


def region(state: str | None) -> str:
    return STATE_TO_REGION.get((state or "").upper(), "Unknown")


def division(state: str | None) -> str:
    return STATE_TO_DIVISION.get((state or "").upper(), "Unknown")


def _miles(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def nearest_metro(lat: float | None, lon: float | None) -> str | None:
    if lat is None or lon is None:
        return None
    best = min(METROS, key=lambda m: _miles((lat, lon), (m[1], m[2])))
    return best[0] if _miles((lat, lon), (best[1], best[2])) <= METRO_RADIUS_MI else None


@lru_cache(maxsize=1)
def _gaz() -> dict[tuple[str, str], tuple[float, float]]:
    from app.etl.ingest_hometowns import GAZ_FILE

    if not GAZ_FILE.exists():
        return {}
    import pandas as pd

    g = pd.read_parquet(GAZ_FILE)
    return {(r.state, r.city.lower()): (r.lat, r.lon) for r in g.itertuples()}


def normalize_state(state: str | None) -> str | None:
    if not state:
        return None
    s = state.strip()
    if len(s) == 2:
        return s.upper()
    return NAME_TO_STATE.get(s.lower())


def place(city: str | None, state: str | None, country: str | None = "USA") -> dict:
    """city/state/country -> {state, region, division, metro, lat, lon, country, intl}."""
    country = (country or "USA").strip()
    intl = country not in ("USA", "United States", "US", "")
    st = None if intl else normalize_state(state)
    lat = lon = None
    if st and city:
        c = city.split(",")[0].strip().lower().replace("saint ", "st. ").replace("st ", "st. ")
        lat, lon = _gaz().get((st, c), _gaz().get((st, city.split(",")[0].strip().lower()), (None, None)))
    metro = nearest_metro(lat, lon) if lat is not None else None
    return {
        "state": st, "region": "International" if intl else region(st), "division": "International" if intl else division(st),
        "metro": metro or (f"Rest of {STATE_NAMES.get(st, st)}" if st else (country if intl else None)),
        "in_metro": metro is not None, "hub": metro in EXPOSURE_HUBS if metro else False,
        "lat": lat, "lon": lon, "country": "USA" if not intl else country, "intl": intl,
    }


def exposure_hub(hometown: str | None) -> str | None:
    """Back-compat for the recruit board: 'City, ST' -> hub metro name or None."""
    if not hometown or "," not in hometown:
        return None
    city, st = hometown.rsplit(",", 1)
    p = place(city, st.strip())
    return p["metro"] if p["hub"] else None
