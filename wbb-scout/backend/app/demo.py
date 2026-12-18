"""Synthetic demo dataset so the UI works before real data is ingested.

Every name is randomly generated — no real players. The generator plants the
hypotheses from the Sean meeting (under-ranked West/non-hub players,
under-valued rim-running bigs, high-usage inefficient guards who flop after
moving up) so the dashboards have something to find. Wipe it with
`wbb reset-demo` once real data is in.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.db import connect, set_meta, upsert_df

FIRST = ["Ava", "Mila", "Jada", "Kiki", "Sasha", "Olivia", "Taylor", "Nia", "Reese", "Hannah", "Aaliyah", "Paige",
         "Madison", "Zoe", "Sienna", "Laila", "Kendall", "Brooke", "Imani", "Talia", "Jordan", "Riley", "Camryn",
         "Lexi", "Maya", "Gabby", "Destiny", "Emma", "Sofia", "Kayla", "Amari", "Juju", "Tessa", "Ari", "Danae"]
LAST = ["Holloway", "Bennett", "Okafor", "Reyes", "Lindqvist", "Carter", "Whitfield", "Moreno", "Adeyemi",
        "Sullivan", "Park", "Novak", "Hayes", "Brooks", "Delgado", "Fischer", "Mbeki", "Harlan", "Quinn", "Ellison",
        "Vaughn", "Castillo", "Pryor", "Sorensen", "Ibekwe", "Tran", "Marsh", "Kowalski", "Greer", "Lockhart"]

HOMETOWNS = [  # (city, state, is_exposure_hub)
    ("San Jose", "CA", 1), ("Oakland", "CA", 1), ("Los Angeles", "CA", 1), ("Corona", "CA", 1),
    ("Bend", "OR", 0), ("Medford", "OR", 0), ("Spokane", "WA", 0), ("Boise", "ID", 0), ("Billings", "MT", 0),
    ("Dallas", "TX", 1), ("Houston", "TX", 1), ("Lubbock", "TX", 0), ("Atlanta", "GA", 1), ("Macon", "GA", 0),
    ("Chicago", "IL", 1), ("Peoria", "IL", 0), ("Des Moines", "IA", 0), ("Sioux Falls", "SD", 0),
    ("Washington", "DC", 1), ("Silver Spring", "MD", 1), ("Brooklyn", "NY", 1), ("Buffalo", "NY", 0),
    ("Indianapolis", "IN", 0), ("Columbus", "OH", 0), ("Charlotte", "NC", 0), ("Tampa", "FL", 0),
]
CIRCUITS = ["Nike EYBL", "Adidas 3SSB", "Under Armour UAA", "Independent"]
ROLES = {  # role -> (position, height mean, true-value bias, ESPN bias)
    "ScoringBallHandler": ("G", 68, 0.0, +0.45),
    "PlaymakingBallHandler": ("G", 67, 0.10, +0.10),
    "SecondaryBallHandler": ("G", 69, 0.05, 0.0),
    "SlashingWing": ("W", 71, 0.0, +0.15),
    "DynamicShootingWing": ("W", 71, 0.05, +0.05),
    "SpotUpShootingWing": ("W", 71, 0.05, -0.15),
    "PlaymakingBig": ("F", 74, 0.10, 0.0),
    "StretchBig": ("F", 75, 0.05, 0.0),
    "PostUpBig": ("C", 76, -0.05, 0.0),
    "RimFinishingBig": ("C", 76, 0.20, -0.45),
}
TEAMS = {
    "SEC": ["South Carolina", "LSU", "Tennessee", "Texas", "Oklahoma", "Kentucky", "Ole Miss", "Alabama"],
    "Big Ten": ["UCLA", "USC", "Iowa", "Ohio State", "Maryland", "Michigan", "Indiana", "Oregon", "Rutgers", "Nebraska"],
    "ACC": ["Notre Dame", "NC State", "Duke", "Stanford", "Cal", "Louisville", "North Carolina", "Virginia Tech"],
    "Big 12": ["TCU", "Baylor", "Kansas State", "Iowa State", "West Virginia", "Utah", "Arizona"],
    "Big East": ["UConn", "Creighton", "Villanova", "Marquette", "Seton Hall"],
    "WCC": ["Gonzaga", "Portland", "Santa Clara", "San Diego"],
    "Mountain West": ["UNLV", "Boise State", "Colorado State", "Wyoming"],
    "MAC": ["Ball State", "Toledo", "Kent State", "Buffalo"],
    "Big Sky": ["Montana", "Idaho", "Northern Arizona", "Eastern Washington"],
    "Summit": ["South Dakota State", "North Dakota State", "Oral Roberts"],
}
POWER = {"SEC", "Big Ten", "ACC", "Big 12", "Big East"}
TEAM_CONF = {t: c for c, ts in TEAMS.items() for t in ts}
PLAY_TYPES = ["Iso", "PostUp", "PandRBallHandler", "PandRRollMan", "Cut", "Transition", "SpotUp",
              "OffensiveRebound", "OffScreen", "HandOff"]
ROLE_PT = {
    "ScoringBallHandler": {"PandRBallHandler": .32, "Iso": .2, "Transition": .18, "SpotUp": .12},
    "PlaymakingBallHandler": {"PandRBallHandler": .38, "Transition": .2, "SpotUp": .15, "Iso": .1},
    "SecondaryBallHandler": {"PandRBallHandler": .22, "SpotUp": .25, "Transition": .18, "HandOff": .08},
    "SlashingWing": {"Transition": .25, "Cut": .18, "Iso": .15, "SpotUp": .18},
    "DynamicShootingWing": {"SpotUp": .3, "OffScreen": .18, "HandOff": .12, "Transition": .15},
    "SpotUpShootingWing": {"SpotUp": .45, "Transition": .18, "OffScreen": .1},
    "PlaymakingBig": {"PostUp": .2, "PandRRollMan": .18, "Cut": .15, "HandOff": .1},
    "StretchBig": {"SpotUp": .32, "PandRRollMan": .2, "PostUp": .14},
    "PostUpBig": {"PostUp": .42, "OffensiveRebound": .16, "Cut": .14},
    "RimFinishingBig": {"PandRRollMan": .28, "Cut": .26, "OffensiveRebound": .24, "PostUp": .08},
}


def build(seed: int = 7, classes: range = range(2019, 2025), per_class: int = 100) -> dict:
    rng = np.random.default_rng(seed)
    teams = list(TEAM_CONF)
    team_strength = {t: rng.normal(0.12 if TEAM_CONF[t] in POWER else -0.08, 0.09) for t in teams}

    recruits, seasons, pts, transfers = [], [], [], []
    used = set()
    pid = 0
    for cy in classes:
        pool = []
        for _ in range(int(per_class * 1.6)):
            role = rng.choice(list(ROLES), p=[.13, .1, .1, .11, .1, .09, .08, .09, .08, .12])
            pos, h_mu, val_bias, espn_bias = ROLES[role]
            city, st, hub = HOMETOWNS[rng.integers(len(HOMETOWNS))]
            circuit = rng.choice(CIRCUITS, p=[.34, .22, .2, .24])
            talent = rng.normal(0, 1)
            true_value = talent + val_bias + rng.normal(0, 0.55)
            exposure = 0.45 * hub + (0.35 if circuit == "Nike EYBL" else 0.15 if circuit != "Independent" else -0.3)
            perceived = talent + espn_bias + exposure + rng.normal(0, 0.45)
            while True:
                name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
                if name not in used:
                    used.add(name)
                    break
            pool.append(dict(role=role, pos=pos, h=int(rng.normal(h_mu, 1.6)), city=city, st=st, hub=hub,
                             circuit=circuit, true_value=true_value, perceived=perceived, name=name))
        pool.sort(key=lambda p: -p["perceived"])
        for rank, p in enumerate(pool, 1):
            pid += 1
            p["pid"] = f"demo-{pid:05d}"
            ranked = rank <= per_class
            # better-ranked players land at better programs
            pref = sorted(teams, key=lambda t: -team_strength[t] + rng.normal(0, 0.03 + rank / 900))
            school = pref[min(int(rank / 5 + rng.integers(0, 3)), len(pref) - 1)]
            if ranked:
                recruits.append({
                    "source": "demo", "class_year": cy, "rank": rank,
                    "grade": int(np.clip(98 - rank * 0.12 + rng.normal(0, .6), 88, 99)),
                    "stars": 5 if rank <= 25 else 4 if rank <= 75 else 3,
                    "name": p["name"], "position": p["pos"], "height_in": p["h"],
                    "hometown": f'{p["city"]}, {p["st"]}', "state": p["st"],
                    "high_school": f'{p["city"]} {rng.choice(["Prep", "HS", "Academy", "Central"])}',
                    "aau_program": f'{rng.choice(["Cal Stars", "Lady Rebels", "Team Elite", "Philly Triple Threat", "Cy-Fair Shock", "Oregon Elite", "Midwest Elite", "Boo Williams"])}',
                    "aau_circuit": p["circuit"], "committed_school": school, "synergy_player_id": p["pid"],
                    "match_score": 100.0,
                })
            # college career
            team = school
            transfer_year = None
            if rng.random() < 0.40:
                transfer_year = cy + int(rng.integers(1, 4))
            for k in range(1, 5):
                yr = cy + k
                if yr > 2026:
                    break
                dev = 0.18 * (k - 1) + rng.normal(0, 0.25)
                v = p["true_value"] + dev
                minutes = float(np.clip(380 + 210 * v + 120 * k + rng.normal(0, 90), 20, 1150))
                usage = float(np.clip(0.2 + 0.05 * (p["role"] == "ScoringBallHandler") + 0.025 * v + rng.normal(0, .02), .1, .36))
                conf = TEAM_CONF[team]
                level = 0.0 if conf in POWER else 0.07
                ppp = float(np.clip(0.86 + 0.06 * v + level - 1.1 * max(usage - 0.25, 0) + rng.normal(0, .045), .55, 1.25))
                if transfer_year and yr == transfer_year + 1 and p["role"] in ("ScoringBallHandler", "SlashingWing") and usage > 0.24:
                    ppp -= 0.08  # the inefficient-guard-moves-up penalty
                poss = int(minutes * 1.15 * usage * 2.2)
                impact = float(0.9 * v + 0.6 * (ppp - 0.88) / 0.08 + rng.normal(0, .5))
                wa = float(impact * minutes / 900 + team_strength[team] * 2)
                seasons.append({
                    "player_id": p["pid"], "season_id": f"demo-s{yr}", "season_year": yr, "name": p["name"],
                    "team_id": team, "team_name": team, "conference": conf, "games": int(np.clip(minutes / 20, 4, 36)),
                    "minutes": round(minutes, 1), "possessions": poss, "points": int(poss * ppp), "ppp": round(ppp, 3),
                    "usage_proxy": round(usage, 3), "shot_quality": round(0.95 + rng.normal(0, .05), 3),
                    "shot_making": round(rng.normal(0, .06) + 0.4 * (ppp - .88), 3),
                    "off_reb": int(minutes / 30 * (2.2 if p["pos"] in "CF" else .7)),
                    "def_reb": int(minutes / 30 * (4.8 if p["pos"] in "CF" else 2.6)),
                    "assists": int(minutes / 30 * (3.8 if "BallHandler" in p["role"] else 1.4)),
                    "blocks": int(minutes / 30 * (1.6 if p["pos"] == "C" else .3)),
                    "steals": int(minutes / 30 * 1.1), "turnovers": int(poss * rng.uniform(.12, .2)),
                    "impact": round(impact, 2), "off_impact": round(impact * .6, 2), "def_impact": round(impact * .4, 2),
                    "wins_added": round(wa, 2), "offensive_role": p["role"], "height_in": p["h"],
                })
                mix = ROLE_PT[p["role"]]
                rest = (1 - sum(mix.values())) / (len(PLAY_TYPES) - len(mix))
                for pt in PLAY_TYPES:
                    share = mix.get(pt, rest)
                    pts.append({"player_id": p["pid"], "season_id": f"demo-s{yr}", "play_type": pt, "defensive": False,
                                "possessions": int(poss * share), "ppp": round(float(np.clip(ppp + rng.normal(0, .12), .3, 1.6)), 3),
                                "time_pct": round(share * 100, 1), "ppp_rank": None})
                if transfer_year == yr:
                    new = rng.choice([t for t in teams if t != team],
                                     p=None)
                    if TEAM_CONF[team] not in POWER and rng.random() < (0.85 if v > 0.3 else 0.55):
                        new = rng.choice([t for t in teams if TEAM_CONF[t] in POWER])
                    transfers.append({
                        "source": "demo", "cycle_year": yr, "name": p["name"], "position": p["pos"], "height_in": p["h"],
                        "eligibility": ["Freshmen", "Sophomore", "Junior", "Senior"][min(k - 1, 3)],
                        "from_team": team, "from_conference": TEAM_CONF[team], "to_team": new,
                        "to_conference": TEAM_CONF[new], "status": "Committed", "portal_rank": None,
                        "synergy_player_id": p["pid"],
                    })
                    team = new

    team_seasons = [{"team_id": t, "season_id": f"demo-s{y}", "net_ppp": round(team_strength[t] + rng.normal(0, .03), 3),
                     "off_ppp": None, "def_ppp": None} for t in teams for y in range(2020, 2027)]

    with connect() as con:
        for tbl in ["recruits", "transfers", "syn_player_seasons", "syn_play_types", "syn_team_seasons"]:
            con.execute(f"DELETE FROM {tbl} WHERE " + ("source = 'demo'" if tbl in ("recruits", "transfers") else "player_id LIKE 'demo-%' OR season_id LIKE 'demo-%'" if tbl != "syn_team_seasons" else "season_id LIKE 'demo-%'"))
        counts = {
            "recruits": upsert_df(con, "recruits", pd.DataFrame(recruits)),
            "transfers": upsert_df(con, "transfers", pd.DataFrame(transfers).drop_duplicates(["cycle_year", "name", "from_team"])),
            "player_seasons": upsert_df(con, "syn_player_seasons", pd.DataFrame(seasons)),
            "play_types": upsert_df(con, "syn_play_types", pd.DataFrame(pts)),
            "team_seasons": upsert_df(con, "syn_team_seasons", pd.DataFrame(team_seasons)),
        }
        upsert_df(con, "syn_teams", pd.DataFrame([{"team_id": t, "name": t, "full_name": t, "conference": TEAM_CONF[t],
                                                    "division": "D1", "league_id": "demo"} for t in teams]))
        set_meta(con, "demo_loaded", pd.Timestamp.utcnow().isoformat())
    return counts


def wipe() -> None:
    with connect() as con:
        con.execute("DELETE FROM recruits WHERE source='demo'")
        con.execute("DELETE FROM transfers WHERE source='demo'")
        con.execute("DELETE FROM syn_player_seasons WHERE player_id LIKE 'demo-%'")
        con.execute("DELETE FROM syn_play_types WHERE player_id LIKE 'demo-%'")
        con.execute("DELETE FROM syn_team_seasons WHERE season_id LIKE 'demo-%'")
        con.execute("DELETE FROM syn_teams WHERE league_id='demo'")
        con.execute("DELETE FROM meta WHERE key='demo_loaded'")
