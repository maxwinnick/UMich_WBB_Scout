import type { Term } from '../glossary'

const terms: Record<string, Term> = {
  intl_projection: {
    group: 'Model', title: 'International projection',
    short: 'What a FIBA youth national-team player\'s numbers typically become in D1: a projected freshman-year impact percentile and career outcome, with an 80% range.',
    long: 'Trained on every FIBA youth player (US included) whose Synergy career reaches D1 since 2020, using only her FIBA games before college. Inputs: per-40 points, rebounds, assists, steals, blocks, turnovers, true shooting, share of team possessions, her team\'s margin in that event, age group, division, region, the specific competition, and height when known. A ridge model; each of her events is projected separately and blended, weighting minutes and older age groups more. Read it as "if she comes to D1": most international players never do, and that is a choice, not a verdict.',
    formula: 'ridge(per-40 box, TS%, usage, team margin, age tier, division, region, competition, height) → freshman CIS pct; range = 10th–90th pct of held-out errors',
    source: 'Synergy FIBA – National Teams – Women (box scores, careers), Synergy College Women',
  },
  intl_translation: {
    group: 'Model', title: 'Translation factor',
    short: 'For players who made the jump: D1 freshman points per 40 ÷ FIBA points per 40 in that competition. 0.75 means 15 pts/40 typically becomes ~11 as a freshman.',
    long: 'Shrunk toward the all-competition factor when few players from a competition have reached D1 (10-player prior), so small events don\'t show extreme values.',
  },
  intl_strength: {
    group: 'Model', title: 'Competition strength',
    short: 'Projected freshman impact percentile for the same stat line (15 pts/40, otherwise average) in each competition; "effect" is that minus the median competition.',
    long: 'Higher = production there means more. Separates the event from who plays in it, though not perfectly: Australia and New Zealand play in FIBA Asia events, so Asia U18 numbers lean on them.',
  },
  intl_status: {
    group: 'Players', title: 'Prospect / D1 / Other',
    short: 'Prospect: played U18–U20 FIBA youth in the last 3 years, estimated age ≤ 20, not yet in D1. D1: her Synergy career includes College Women. Other: older or no recent youth play.',
    long: 'Age is estimated from the youngest age group she has played in (U18 in 2024 → born 2006 or later). US youth national-team players are included as an anchor.',
  },
  intl_position: {
    group: 'Players', title: 'Position (estimated)',
    short: 'FIBA data has no listed positions, so G / W / F is read from the box: assist-to-rebound ratio ≥ 0.33 → G, ≤ 0.16 or 2+ blocks per 40 → F, otherwise W.',
  },
}

export default terms
