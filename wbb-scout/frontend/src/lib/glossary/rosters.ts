import type { Term } from '../glossary'

const terms: Record<string, Term> = {
  official_class: {
    group: 'Rosters', title: 'Class (official)',
    short: 'The academic year printed on the school\'s official roster that season (Fr. / So. / Jr. / Sr. / Gr., "R-" = redshirt).',
    long: 'Read from the athletic department\'s own roster page (live site, or a Wayback Machine snapshot from around Nov 15 of that season when the live page is gone). Schools label differently: some print athletic eligibility, some academic standing, and some relist a COVID-year senior as "Sr." again.',
    source: 'Official athletics sites (SIDEARM, WMT, PrestoSports) + Wayback Machine',
  },
  eligibility_left: {
    group: 'Rosters', title: 'Eligibility left',
    short: 'Seasons of competition she has left after this season under the 4-seasons-in-5-years rule, with the 2020-21 COVID year not counted.',
    long: 'Entry year comes from her ESPN recruiting class, else her earliest official-roster class, else her first D1 box score. Seasons with more than 4 games use a season; seasons on a roster with ≤ 4 games (or none) are redshirts; years with no D1 record are assumed played elsewhere (JUCO / D2). Medical hardships and individual waivers are invisible to us.',
    formula: 'min(4 − seasons used, 5 − clock years used), 2020-21 excluded from both',
  },
  roster_status: {
    group: 'Rosters', title: 'Next season (official rosters)',
    short: 'Returning / Transferred / Departed / Out of eligibility, checked against next season\'s official rosters when they are published.',
    long: 'Returning = on the same school\'s next roster. Transferred = on another D1 roster (or box scores) next season. Departed = the school\'s next roster is known and she isn\'t on it or anywhere else. Out of eligibility = not back and no eligibility left. Without next season\'s rosters we fall back to the portal list and the eligibility count.',
  },
  roster_coverage: {
    group: 'Rosters', title: 'Roster coverage',
    short: 'Share of D1 team-seasons (2019-20 → 2026-27) with an official roster, and share of roster players linked to a Synergy player.',
    long: 'The crawler honors each site\'s robots.txt (including its Crawl-delay), never requests /services/ or print pages, and limits archive.org to one request per second. Sites whose robots.txt disallows crawling, or that show a bot wall, are read only from Wayback snapshots.',
  },
}

export default terms
