import type { Term } from '../glossary'

const terms: Record<string, Term> = {
  grade: {
    group: 'Recruiting', title: 'ESPN grade',
    short: 'ESPN\'s 0–100 scouting grade for a recruit (top recruits ~97–98, back of the top 100 ~91). Players with the same grade are, by ESPN\'s own scale, equals.',
    long: 'Grade captures uneven gaps that a rank hides: #8 and #9 might share a grade while #48 and #49 sit a full grade apart — or the reverse. Grades exist for every class; ESPN stopped publishing ranks in its data for 2023+, so those ranks are derived from grade anyway.',
    source: 'ESPN core recruiting API',
  },
  expectation_basis: {
    group: 'Recruiting', title: 'Expectation basis (grade vs rank)',
    short: 'Value over expectation compares each recruit to the typical outcome for her ESPN grade (default), her rank, or a blend — set on the Calibration page.',
    long: 'Both are fit per class with isotonic regression (a better grade/rank never predicts a worse outcome). Held-out accuracy is nearly identical, so the choice is about what you want "expected" to mean.',
  },
  espn_status: {
    group: 'Recruiting', title: 'ESPN status',
    short: 'Every D1 player is placed in one group: ESPN top 100; ESPN-listed but ranked 101+; never in ESPN\'s data (US); or international.',
    long: 'Lets us count Stars that rankings missed. Class for unlisted players = first college season (incl. earlier seasons and JUCO from Synergy careers) minus one; official rosters will refine this.',
  },
  star_sources: {
    group: 'Recruiting', title: 'Where Stars come from',
    short: 'Share of Stars (90th+ percentile college impact) by ESPN status, per HS class. "Power only" restricts to Stars whose best season was in a power conference.',
  },
}

export default terms
