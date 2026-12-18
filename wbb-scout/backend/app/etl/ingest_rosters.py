"""Official rosters from athletic-department sites, falling back to the Wayback Machine.

Politeness is the design constraint:
  * robots.txt is read once per domain (urllib.robotparser) and honored, including Crawl-delay;
  * >= scrape_delay_seconds (2 s) between requests to one domain; domains run in parallel with a
    small worker pool; archive.org is rate-limited globally to <= 1 req/s;
  * /services/ and print=true URLs are never requested;
  * every page is cached under data/raw/rosters/<team_id>/<season_year>.html with a .json sidecar,
    so re-runs only fetch what is missing (misses are remembered too; --refresh retries them).

Fetch writes only files. `load()` parses the cache into official_rosters / roster_coverage in one
short DuckDB write, so a long crawl never holds the database lock.
"""

from __future__ import annotations

import csv
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
import pandas as pd

from app.config import ROOT, get_settings
from app.sources.rosters import parse, season_year_of
from app.sources.rosters.coaches import parse_coaches

RAW = ROOT / "data" / "raw" / "rosters"
SITES_CSV = ROOT / "data" / "reference" / "team_sites.csv"
SEASONS = list(range(2020, 2028))  # 2019-20 .. 2026-27
CURRENT = 2027
# roster paths tried in order: SIDEARM / WMT slugs, Clemson + Arkansas (WMT variants), PrestoSports
ROSTER_PATHS = ["/sports/womens-basketball/roster", "/sports/wbball/roster", "/sports/w-baskbl/roster",
                "/sports/w-basketball/roster", "/sport/w-baskbl/roster/", "/sports/wbkb/{season}/roster",
                "/sports/wbb/roster"]
WAYBACK = "https://web.archive.org"
SITE_COLS = ["team_id", "name", "conference", "domain", "platform", "roster_url", "season_url_pattern", "status", "note"]


def season_label(year: int) -> str:
    return f"{year - 1}-{str(year)[-2:]}"


def _now() -> str:
    return datetime.now(UTC).replace(tzinfo=None).isoformat(timespec="seconds")


def _forbidden(url: str) -> bool:
    u = url.lower()
    return "/services/" in u or "print=true" in u


# ---------------------------------------------------------------------------
# Polite HTTP
# ---------------------------------------------------------------------------

class Polite:
    """Per-domain spacing + robots.txt, shared across worker threads."""

    def __init__(self, delay: float | None = None, wayback_delay: float = 1.05):
        s = get_settings()
        self.ua = s.scrape_user_agent
        self.delay = delay if delay is not None else max(2.0, s.scrape_delay_seconds)
        self.wayback_delay = wayback_delay
        self.client = httpx.Client(timeout=45, follow_redirects=True, headers={"User-Agent": self.ua})
        self._robots: dict[str, RobotFileParser | None] = {}
        self._next: dict[str, float] = {}  # host -> monotonic time of the last request
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock(self, host: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(host, threading.Lock())

    def _wait(self, host: str, gap: float) -> None:
        """Block until `gap` seconds have passed since the last request to `host` actually went out.

        Measured from the real last request (not a pre-booked slot), so a laptop waking from sleep
        can't release a burst of queued requests to one site."""
        with self._lock(host):
            while True:
                left = self._next.get(host, float("-inf")) + gap - time.monotonic()
                if left <= 0:
                    break
                time.sleep(min(left, 5.0))
            self._next[host] = time.monotonic()

    def robots(self, host: str) -> RobotFileParser | None:
        with self._lock("robots:" + host):
            if host in self._robots:
                return self._robots[host]
            rp: RobotFileParser | None = RobotFileParser()
            try:
                self._wait(host, self.delay)
                r = self.client.get(f"https://{host}/robots.txt")
                if r.status_code == 200 and "html" not in r.headers.get("content-type", ""):
                    rp.parse(r.text.splitlines())
                elif r.status_code in (401, 403):
                    rp.disallow_all = True
                else:
                    rp = None  # no robots.txt: everything allowed
            except httpx.HTTPError:
                rp = None
            self._robots[host] = rp
            return rp

    def allowed(self, url: str) -> bool:
        if _forbidden(url):
            return False
        host = urlparse(url).netloc
        rp = self.robots(host)
        return rp is None or rp.can_fetch(self.ua, url)

    def get(self, url: str) -> httpx.Response | None:
        """GET honoring robots + spacing; None when robots disallows."""
        host = urlparse(url).netloc
        is_wb = host == "web.archive.org"
        if not is_wb and not self.allowed(url):
            return None
        gap = self.wayback_delay if is_wb else self.delay
        if not is_wb:
            rp = self._robots.get(host)
            cd = rp.crawl_delay(self.ua) if rp else None
            gap = max(gap, float(cd or 0))
        for attempt in range(3):
            self._wait(host, gap)
            try:
                r = self.client.get(url)
            except httpx.HTTPError:
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code in (429, 503) and attempt < 2:
                time.sleep(30 * (attempt + 1))
                continue
            if _forbidden(str(r.url)):  # redirected somewhere we promised not to go
                return None
            return r
        return None


# ---------------------------------------------------------------------------
# Step 1: team-site directory
# ---------------------------------------------------------------------------

def _platform(html: str, url: str) -> str:
    h = html.lower()
    if "/sports/wbkb/" in url or "prestosports" in h:
        return "presto"
    if '"class_level"' in h or "wmt.digital" in h:
        return "wmt"
    if "sidearm" in h or "__nuxt_data__" in h:
        return "sidearm"
    return "other"


def _season_pattern(platform: str, url: str) -> str:
    """URL template for a past season ('{season}' = '2021-22'), when the platform has one."""
    if platform == "sidearm":
        return url + "/{season}"
    if platform == "wmt":
        return url.rstrip("/") + "/season/{season}"
    if platform == "presto":
        return re.sub(r"/20\d{2}-\d{2}/roster", "/{season}/roster", url)
    return ""


def _bot_wall(html: str) -> bool:
    h = html[:3000].lower()
    return len(html) < 5000 and ("_incapsula_resource" in h or "cf-chl" in h or "captcha" in h)


def _teams() -> pd.DataFrame:
    from app.db import query_df

    return query_df("""SELECT t.team_id, t.full_name AS name, t.conference FROM syn_teams t
                       WHERE t.team_id IN (SELECT team_id FROM syn_team_seasons) ORDER BY t.full_name""")


def read_sites() -> pd.DataFrame:
    return pd.read_csv(SITES_CSV, dtype=str).fillna("") if SITES_CSV.exists() else pd.DataFrame(columns=SITE_COLS)


def _probe(pol: Polite, team: dict, domain: str) -> dict:
    row = {**team, "domain": domain, "platform": "", "roster_url": "", "season_url_pattern": "", "status": "", "note": ""}
    if not domain:
        row["status"] = "no_domain"
        return row
    last = ""
    for path in ROSTER_PATHS:
        url = f"https://{domain}" + path.format(season=season_label(CURRENT))
        try:
            r = pol.get(url)
        except httpx.HTTPError as e:
            last = f"error {type(e).__name__}"
            continue
        if r is None:
            row.update(status="blocked", note=f"robots.txt disallows {url}")
            return row
        if r.status_code == 200 and _bot_wall(r.text):
            row.update(status="bot_wall", roster_url=url, note="bot-protection page (not bypassed): Wayback only")
            return row
        if r.status_code == 200 and "/roster" in str(r.url):
            final = str(r.url).split("?")[0].rstrip("/")
            host = urlparse(final).netloc
            players, season, kind = parse(r.text)
            plat = _platform(r.text, final)
            row.update(domain=host,
                       platform=plat, roster_url=final, status="ok" if players else "no_players",
                       season_url_pattern=_season_pattern(plat, final),
                       note=f"{len(players)} players ({kind}), page season {season or '?'}")
            _save(team["team_id"], "current", r.text, {"url": final, "source": "site", "status": r.status_code,
                                                     "season": season, "fetched_at": _now()})
            return row
        last = f"HTTP {r.status_code} for {url}"
        if r.status_code not in (404, 410):
            break
    row.update(status="not_found", note=last)
    return row


def build_sites(workers: int = 8, only_missing: bool = False) -> pd.DataFrame:
    """Probe every D1 team's athletics domain and write data/reference/team_sites.csv."""
    from app.sources.rosters.domains import SEED

    teams = _teams()
    old = read_sites().set_index("team_id") if SITES_CSV.exists() else pd.DataFrame()
    pol = Polite()
    rows: list[dict] = []
    todo = []
    for t in teams.to_dict("records"):
        prev = old.loc[t["team_id"]].to_dict() if t["team_id"] in getattr(old, "index", []) else None
        if only_missing and prev and prev.get("status") == "ok":
            rows.append({"team_id": t["team_id"], **prev})
            continue
        # a probed domain sticks once it worked; otherwise the (hand-fixed) seed wins
        domain = (prev["domain"] if prev and prev.get("status") == "ok" else "") or SEED.get(t["name"], "")
        todo.append((t, domain))
    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(_probe, pol, t, d) for t, d in todo]
        for f in as_completed(futs):
            rows.append(f.result())
    df = pd.DataFrame(rows)[SITE_COLS].sort_values("name")
    SITES_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(SITES_CSV, index=False, quoting=csv.QUOTE_MINIMAL)
    return df


# ---------------------------------------------------------------------------
# Step 2: seasons (live site first, then Wayback)
# ---------------------------------------------------------------------------

def _paths(team_id: str, season: str | int) -> tuple[Path, Path]:
    d = RAW / team_id
    return d / f"{season}.html", d / f"{season}.json"


def _staff_path(team_id: str, season: str | int) -> Path:
    """Fallback coaches/staff page for a team-season (only fetched when the roster page lists no staff)."""
    return RAW / team_id / f"{season}.coaches.html"


def _abs(url: str | None, page_url: str | None) -> str | None:
    if not url or url.startswith(("http://", "https://", "//")) or not page_url:
        return url
    from urllib.parse import urljoin

    base = page_url
    m = re.match(r"(https?://web\.archive\.org/web/\d+[a-z_]*/)(.*)", page_url)
    if m:  # wayback: resolve against the archived page, then point at the archive copy
        return m.group(1) + urljoin(m.group(2), url)
    return urljoin(base, url)


def staff_rows(team_id: str, year: int, meta: dict) -> tuple[list[dict], str]:
    """Staff for a cached team-season, from the coaches page and the roster page.

    The coaches page is the fuller list (it carries support staff that many roster pages leave out), so its rows come
    first. For the current season anyone only the roster page names is added after. For a PAST season the coaches
    page stands alone when there is one: it is that season's own page or an archived copy from that season, while the
    roster page a site serves today for a past season can show staff hired later (Penn State's 2020-21 page lists two
    assistants who arrived for 2021-22)."""
    h, _ = _paths(team_id, year)
    out, kind, seen = [], "none", set()
    for path in (_staff_path(team_id, year), h):
        if path == h and year != CURRENT and _full_coaching_staff(out):
            break  # an incomplete archived page (no head coach, or under two assistants) is merged instead
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rows, k = parse_coaches(text)
        if path.name.endswith(".coaches.html") and not _staff_on(text):
            rows = []  # a cached department directory is never a team's staff
        if rows and kind == "none":
            kind = k
        for r in rows:
            key = re.sub(r"[^a-z]", "", r["name"].lower())
            if key not in seen:
                seen.add(key)
                out.append(r)
    for i, r in enumerate(out):
        r["sort_order"] = i
        r["image_url"] = _abs(r.get("image_url"), meta.get("url"))
        r["bio_url"] = _abs(r.get("bio_url"), meta.get("url"))
    return out, kind


def _save(team_id: str, season: str | int, html: str | None, meta: dict) -> None:
    h, j = _paths(team_id, season)
    h.parent.mkdir(parents=True, exist_ok=True)
    if html is not None:
        h.write_text(html, encoding="utf-8")
    j.write_text(json.dumps(meta, indent=1))


def _meta(team_id: str, season: str | int) -> dict | None:
    _, j = _paths(team_id, season)
    return json.loads(j.read_text()) if j.exists() else None


def _accept(html: str, year: int, require_title: bool) -> tuple[bool, int, str | None]:
    players, title, _ = parse(html)
    ty = season_year_of(title)
    ok = bool(players) and (ty == year or (ty is None and not require_title))
    return ok, len(players), title


def _cdx(pol: Polite, url: str, frm: str | None = None, to: str | None = None) -> list[str]:
    q = f"{WAYBACK}/cdx/search/cdx?url={url}&output=json&filter=statuscode:200&collapse=digest&fl=timestamp,original"
    if frm:
        q += f"&from={frm}"
    if to:
        q += f"&to={to}"
    try:
        r = pol.get(q)
    except httpx.HTTPError:
        return []
    if r is None or r.status_code != 200 or not r.text.strip():
        return []
    try:
        rows = r.json()[1:]
    except ValueError:
        return []
    return [f"{ts}|{orig}" for ts, orig in rows]


def _nearest(snaps: list[str], target: str) -> list[str]:
    return sorted(snaps, key=lambda s: abs(int(s.split("|")[0][:8]) - int(target)))


def _wayback(pol: Polite, team_id: str, year: int, roster_url: str, alt_urls: list[str]) -> dict | None:
    target = f"{year - 1}1115"
    host_path = roster_url.split("://", 1)[-1]
    cands: list[tuple[str, bool]] = []
    # 1) the season's own URL, archived any time (content is that season's roster)
    for u in [f"{host_path}/{season_label(year)}"] + [f"{a}/{season_label(year)}" for a in alt_urls]:
        snaps = _cdx(pol, u)
        cands += [(s, True) for s in _nearest(snaps, target)[:2]]
        if cands:
            break
    # 2) the plain roster URL captured during the season, nearest Nov 15
    if not cands:
        for u in [host_path] + alt_urls:
            snaps = _cdx(pol, u, f"{year - 1}0901", f"{year}0331")
            cands += [(s, False) for s in _nearest(snaps, target)[:3]]
            if cands:
                break
    for snap, exact in cands:
        ts, orig = snap.split("|", 1)
        url = f"{WAYBACK}/web/{ts}id_/{orig}"
        try:
            r = pol.get(url)
        except httpx.HTTPError:
            continue
        if r is None or r.status_code != 200:
            continue
        # plain-URL snapshots must not be showing a different season's roster
        ok, n, title = _accept(r.text, year, require_title=False)
        if ok:
            return {"html": r.text, "url": url, "source": "wayback", "season": title, "n": n,
                    "snapshot": ts, "exact_url": exact}
    return None


def roster_url_for(site: dict) -> str:
    """The team's roster page: the probed URL, else the standard SIDEARM path on its domain, else ''."""
    if site.get("roster_url"):
        return site["roster_url"]
    return f"https://{site['domain']}/sports/womens-basketball/roster" if site.get("domain") else ""


def fetch_team(pol: Polite, site: dict, years: list[int], refresh: bool = False,
               retry_missing: bool = False, deadline: float | None = None) -> list[dict]:
    """Fetch each season not already cached. Misses are remembered; `retry_missing` tries them again."""
    team_id = site["team_id"]
    out = []
    roster_url = roster_url_for(site)
    alt = []
    if site.get("domain"):
        d = site["domain"]
        alt = [f"{h}/sports/womens-basketball/roster" for h in ({d, d.removeprefix("www."), "www." + d.removeprefix("www.")}
                                                                   - {roster_url.split('://', 1)[-1].split('/')[0]})]
    for year in years:
        if deadline is not None and time.monotonic() > deadline:
            break  # resumable: the next run picks up from this season
        m = _meta(team_id, year)
        if m and not refresh and (m.get("status") == "found" or not retry_missing):
            out.append(m)
            continue
        meta = {"team_id": team_id, "season_year": year, "attempted_at": _now()}
        if not roster_url:
            meta.update(status="missing", note="no roster url")
            _save(team_id, year, None, meta)
            out.append(meta)
            continue
        got = None
        try:
            # live site: the season URL for SIDEARM; the current page for the current season
            live = []
            if site.get("season_url_pattern"):
                live.append(site["season_url_pattern"].format(season=season_label(year)))
            if year == CURRENT:
                live.append(roster_url)
            if site.get("status") in ("blocked", "bot_wall"):
                live = []  # robots.txt says no / bot wall: archived copies only
            for u in live:
                r = pol.get(u)
                if r is None:
                    meta["note"] = "robots.txt disallows"
                    continue
                if r.status_code == 200:
                    ok, n, title = _accept(r.text, year, require_title=(u == roster_url and year != CURRENT))
                    if ok:
                        got = {"html": r.text, "url": str(r.url), "source": "site", "season": title, "n": n}
                        break
            if got is None:
                got = _wayback(pol, team_id, year, roster_url, alt)
        except httpx.HTTPError as e:
            meta.update(status="error", note=f"{type(e).__name__}: {e}"[:300])
            _save(team_id, year, None, meta)
            out.append(meta)
            continue
        if got:
            html = got.pop("html")
            meta.update(status="found", fetched_at=_now(), **got)
            _save(team_id, year, html, meta)
            if not parse_coaches(html)[0]:
                _fetch_staff_page(pol, site, year, roster_url)
        else:
            meta.update(status="missing")
            _save(team_id, year, None, meta)
        out.append(meta)
    return out


STAFF_PATHS = {"sidearm": ["/sports/womens-basketball/coaches", "/sports/wbball/coaches"],
               "wmt": ["/sports/wbball/roster/season/{season}/staff", "/staff-directory"],
               "presto": ["/sports/wbkb/coaches/index", "/sports/wbkb/{season}/coaches"]}


def _full_coaching_staff(rows: list[dict]) -> bool:
    codes = [r.get("title_norm") for r in rows]
    return "HC" in codes and sum(c in ("AC", "AHC") for c in codes) >= 2


MAX_STAFF = 30  # one women's basketball staff; more than this is a department-wide staff directory


def _staff_on(html: str) -> list[dict]:
    """Staff parsed from a candidate coaches page, or [] when it is not one team's staff (a whole athletic
    department's directory: hundreds of people and a head coach for every sport)."""
    rows = parse_coaches(html)[0]
    if len(rows) > MAX_STAFF or sum(r.get("title_norm") == "HC" for r in rows) > 2:
        return []
    return rows


def _season_page_is(html: str, year: int) -> bool:
    """A season-specific coaches URL only counts when the page says it is that season (its <title> names it): a site
    that ignores the season in the URL would otherwise hand back this year's staff as history."""
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    return bool(m) and season_label(year) in m.group(1)


def _fetch_staff_page(pol: Polite, site: dict, year: int, roster_url: str) -> bool | None:
    """Best effort: the team's coaches page (live for the current season, Wayback for past ones).

    True = saved a page with staff; False = looked everywhere, nothing; None = could not look (no URL,
    or a network error), so the caller should try again later rather than remember a miss."""
    path = _staff_path(site["team_id"], year)
    if path.exists():
        return True
    if not roster_url:
        return None
    origin = "/".join(roster_url.split("/")[:3])
    cands = [origin + p.format(season=season_label(year))
             for p in STAFF_PATHS.get(site.get("platform") or "sidearm", STAFF_PATHS["sidearm"])]
    live_ok = site.get("status") not in ("blocked", "bot_wall")
    try:
        # 1. the site's own page for that season (current SIDEARM sites keep one per season, support staff included)
        if live_ok and (site.get("platform") or "sidearm") == "sidearm":
            for base in STAFF_PATHS["sidearm"]:
                r = pol.get(f"{origin}{base}/{season_label(year)}")
                if r is not None and r.status_code == 200 and _season_page_is(r.text, year) and _staff_on(r.text):
                    path.write_text(r.text, encoding="utf-8")
                    return True
        for u in cands:
            if year == CURRENT and live_ok:
                r = pol.get(u)
                if r is not None and r.status_code == 200 and _staff_on(r.text):
                    path.write_text(r.text, encoding="utf-8")
                    return True
            snaps = _cdx(pol, u.split("://", 1)[-1], f"{year - 1}0801", f"{year}0430")
            for snap in _nearest(snaps, f"{year - 1}1115")[:2]:
                ts, orig = snap.split("|", 1)
                r = pol.get(f"{WAYBACK}/web/{ts}id_/{orig}")
                if r is not None and r.status_code == 200 and _staff_on(r.text):
                    path.write_text(r.text, encoding="utf-8")
                    return True
        # 3. the roster page as it looked that season: older site templates printed the staff under the roster, and
        #    the page the site serves for a past season today often no longer does
        snaps = _cdx(pol, roster_url.split("://", 1)[-1], f"{year - 1}0801", f"{year}0430")
        for snap in _nearest(snaps, f"{year - 1}1115")[:5]:
            ts, orig = snap.split("|", 1)
            r = pol.get(f"{WAYBACK}/web/{ts}id_/{orig}")
            if r is not None and r.status_code == 200 and _staff_on(r.text):
                path.write_text(r.text, encoding="utf-8")
                return True
    except httpx.HTTPError:
        return None
    return False


def fetch_all(years: list[int] | None = None, workers: int = 6, teams: list[str] | None = None,
              refresh: bool = False, retry_missing: bool = False, log=print,
              max_minutes: float | None = None) -> dict:
    """Crawl every team (resumable). `max_minutes` stops starting new seasons after that long."""
    years = years or SEASONS
    deadline = time.monotonic() + max_minutes * 60 if max_minutes else None
    sites = read_sites()
    if teams:
        sites = sites[sites["team_id"].isin(teams) | sites["name"].isin(teams)]
    pol = Polite()
    done = found = 0
    t0 = time.time()
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(fetch_team, pol, s, years, refresh, retry_missing, deadline): s["name"]
                for s in sites.to_dict("records")}
        for f in as_completed(futs):
            try:
                res = f.result()
            except Exception as e:  # noqa: BLE001 - one team's failure must not stop the crawl
                log(f"{futs[f]}: failed {e}")
                continue
            done += 1
            k = sum(r.get("status") == "found" for r in res)
            found += k
            log(f"[{done}/{len(futs)}] {futs[f]}: {k}/{len(res)} seasons  ({time.time() - t0:.0f}s)")
    return {"teams": done, "team_seasons_found": found}


# ---------------------------------------------------------------------------
# Load: cache -> DuckDB
# ---------------------------------------------------------------------------

def load_staff(build: bool = True) -> dict:
    """Parse only the coaching staffs from the cache into official_staff (leaves official_rosters alone)."""
    from app.db import connect, upsert_df

    staff, kinds = [], {}
    for s in read_sites().to_dict("records"):
        for year in SEASONS:
            m = _meta(s["team_id"], year)
            if not m or m.get("status") != "found":
                continue
            st, kind = staff_rows(s["team_id"], year, m)
            kinds[kind] = kinds.get(kind, 0) + 1
            fetched = m.get("fetched_at") or m.get("attempted_at")
            for r in st:
                r.pop("first", None), r.pop("last", None)
                staff.append({"team_id": s["team_id"], "season_year": year, **r, "parser": kind,
                              "source": m.get("source"), "url": m.get("url"), "fetched_at": fetched})
    sdf = pd.DataFrame(staff)
    if not sdf.empty:
        sdf["fetched_at"] = pd.to_datetime(sdf["fetched_at"], format="mixed", utc=True).dt.tz_localize(None)
        sdf = sdf.drop_duplicates(["team_id", "season_year", "name"])
    with connect() as con:
        con.execute("DELETE FROM official_staff")
        n = upsert_df(con, "official_staff", sdf)
    out = {"staff_rows": n, "team_seasons": int(sdf.groupby(["team_id", "season_year"]).ngroups) if n else 0,
           "parsers": kinds}
    if build and n:
        from app.coaches import build as build_coaches

        out["build"] = build_coaches()
    return out


def load(link: bool = True) -> dict:
    """Parse every cached page into official_rosters + roster_coverage (one short write)."""
    from app.db import connect, upsert_df

    sites = read_sites()
    rows, cov, staff = [], [], []
    for s in sites.to_dict("records"):
        for year in SEASONS:
            m = _meta(s["team_id"], year)
            if not m:
                continue
            c = {"team_id": s["team_id"], "season_year": year, "status": m.get("status"), "source": m.get("source"),
                 "url": m.get("url"), "parser": None, "n_players": 0, "note": m.get("note"),
                 "fetched_at": m.get("fetched_at") or m.get("attempted_at")}
            h, _ = _paths(s["team_id"], year)
            if m.get("status") == "found" and h.exists():
                players, _, kind = parse(h.read_text(encoding="utf-8", errors="replace"))
                c.update(parser=kind, n_players=len(players))
                seen = set()
                for p in players:
                    if p["name"] in seen:
                        continue
                    seen.add(p["name"])
                    rows.append({"team_id": s["team_id"], "season_year": year, **p, "source": m.get("source"),
                                 "url": m.get("url"), "fetched_at": c["fetched_at"]})
            st, skind = staff_rows(s["team_id"], year, m)
            for r in st:
                r.pop("first", None), r.pop("last", None)
                staff.append({"team_id": s["team_id"], "season_year": year, **r, "parser": skind,
                              "source": m.get("source"), "url": m.get("url"), "fetched_at": c["fetched_at"]})
            cov.append(c)
    df = pd.DataFrame(rows)
    cv = pd.DataFrame(cov)
    aliases = pd.DataFrame()
    if link and not df.empty:
        from app.rosters_link import _synergy, career_aliases, link_rows

        syn = _synergy()
        df = link_rows(df, syn)
        aliases = career_aliases(df, syn)
        cv = cv.merge(df.groupby(["team_id", "season_year"])["person_id"].count().rename("n_linked").reset_index(),
                      on=["team_id", "season_year"], how="left")
    keep = ["team_id", "season_year", "name", "number", "position", "height_in", "weight", "academic_year_raw",
            "class_code", "redshirt", "hometown", "high_school", "previous_school", "site_player_id", "source", "url",
            "fetched_at", "person_id", "synergy_player_id", "link_score"]
    if not df.empty:
        for c in keep:
            if c not in df:
                df[c] = None
        df = df[keep]
        for c in ("height_in", "weight"):
            df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
        df["fetched_at"] = pd.to_datetime(df["fetched_at"])
    if not cv.empty:
        cv["fetched_at"] = pd.to_datetime(cv["fetched_at"])
    with connect() as con:
        con.execute("DELETE FROM official_rosters")
        con.execute("DELETE FROM roster_coverage")
        n = upsert_df(con, "official_rosters", df)
        upsert_df(con, "roster_coverage", cv)
        if link:
            con.execute("DELETE FROM roster_person_alias")
            upsert_df(con, "roster_person_alias", aliases)
        con.execute("DELETE FROM official_staff")
        sdf = pd.DataFrame(staff)
        if not sdf.empty:
            sdf["fetched_at"] = pd.to_datetime(sdf["fetched_at"], format="mixed", utc=True).dt.tz_localize(None)
            sdf = sdf.drop_duplicates(["team_id", "season_year", "name"])
        n_staff = upsert_df(con, "official_staff", sdf)
        con.execute("INSERT OR REPLACE INTO meta VALUES ('rosters_ingest', ?)", [_now()])
    if n_staff:  # staff was rewritten: the resolved/derived coach tables must follow, linked or not
        from app.coaches import build as build_coaches

        build_coaches()
    return {"rows": n, "staff_rows": n_staff, "team_seasons": int((cv["status"] == "found").sum()) if not cv.empty else 0,
            "linked": int(df["person_id"].notna().sum()) if "person_id" in df else 0, "career_aliases": len(aliases)}
