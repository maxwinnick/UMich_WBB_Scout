"""What a local install can do, by dataset. `wbb setup --with ...` builds these; /api/status reports which are ready.

Each capability names the tables it fills and the pages those tables feed, so a user who has only run the core build
can see why (say) Coaching Universe is empty and which command fills it.
"""

from __future__ import annotations

CAPABILITIES: dict[str, dict] = {
    "core": {
        "label": "Core scouting",
        "what": "Recruits, transfers, player and team seasons, play types, hometowns",
        "pages": ["Overview", "Recruit Board", "Transfer Portal", "Teams", "Pipelines", "Calibration", "AI Assistant"],
        "tables": ["recruits", "transfers", "syn_player_seasons", "syn_team_seasons", "syn_play_types"],
    },
    "events": {
        "label": "Possession detail",
        "what": "Possession events: shot charts, defense, lineup context (the largest download)",
        "pages": ["Player shot charts and deep analytics", "Team deep analytics"],
        "tables": ["syn_events"],
    },
    "rosters": {
        "label": "Official rosters and coaches",
        "what": "Roster pages from team sites (Wayback for past seasons), coaching staffs, coaching trees",
        "pages": ["Official Rosters", "Coaching Universe", "Programs", "War Room"],
        "tables": ["official_rosters", "official_staff", "coaches"],
    },
    "grassroots": {
        "label": "Grassroots and high school",
        "what": "Girls' shoe circuits (Nike EYBL, Adidas, Under Armour, P32, PRO16) and high school, from Synergy",
        "pages": ["Recruit board (current classes)", "Prospect pages", "Player pages (before college)"],
        "tables": ["path_players"], "levels": "grassroots,high_school",
    },
    "college": {
        "label": "Junior college and college history",
        "what": "Junior college, college in every division, and D1 seasons before 2019-20",
        "pages": ["Player pages (college history)", "Transfer portal (JUCO and lower-division players)"],
        "tables": ["path_players"], "levels": "juco,college",
    },
    "pro": {
        "label": "Clubs and the WNBA",
        "what": "Club seasons outside the US and every WNBA season since 2010",
        "pages": ["Player pages (WNBA, club)", "Player search"],
        "tables": ["path_players"], "levels": "club,pro",
    },
    "intl": {
        "label": "International",
        "what": "FIBA women's competitions and the D1 translation model",
        "pages": ["International"],
        "tables": ["syn_intl_box", "intl_players"],
    },
}
# older names: the scraped shoe-circuit build, and the one "pathways" dataset before it was split in three
ALIASES = {"circuits": ["grassroots"], "pathways": ["grassroots", "college", "pro"]}
BASIC = ["core", "events", "rosters"]   # what a staff member needs day to day; everything else is optional
DEFAULT = ["core", "events"]  # what `wbb setup` built before capabilities existed


def parse(spec: str | None) -> list[str]:
    """'rosters,intl' -> ['core', 'rosters', 'intl'] in build order; 'all' -> everything. Core is always included."""
    names = DEFAULT if not spec else list(CAPABILITIES) if spec.strip() == "all" else [x.strip() for x in spec.split(",") if x.strip()]
    names = [x for n in names for x in ALIASES.get(n, [n])]
    unknown = [n for n in names if n not in CAPABILITIES]
    if unknown:
        raise ValueError(f"Unknown capability {', '.join(unknown)}. Choose from: {', '.join(CAPABILITIES)}, or all.")
    return [c for c in CAPABILITIES if c == "core" or c in names]


def row_counts(names: list[str] | None = None) -> dict[str, dict[str, int]]:
    from app.db import query_df

    out: dict[str, dict[str, int]] = {}
    for name in names or list(CAPABILITIES):
        # demo rows never count as a built capability
        out[name] = {t: int(query_df(f"SELECT count(*) n FROM {t}" + (
            " WHERE player_id NOT LIKE 'demo-%'" if t == "syn_player_seasons" else
            " WHERE source <> 'demo'" if t in ("recruits", "transfers") else ""))["n"][0]) for t in CAPABILITIES[name]["tables"]}
    return out


def readiness() -> list[dict]:
    """Per capability: is every table it needs non-empty? 'partial' means some are, i.e. a build stopped midway."""
    counts = row_counts()
    out = []
    for name, c in CAPABILITIES.items():
        filled = [n > 0 for n in counts[name].values()]
        if name == "core" and not counts[name]["syn_player_seasons"]:
            filled = [False]  # demo mode fills the team tables with synthetic rows; that is not a built capability
        out.append({"name": name, "label": c["label"], "what": c["what"], "pages": c["pages"], "rows": counts[name],
                    "state": "ready" if all(filled) else "partial" if any(filled) else "missing",
                    "command": "wbb setup --quick" + ("" if name in DEFAULT else f" --with {name}")})
    return out
