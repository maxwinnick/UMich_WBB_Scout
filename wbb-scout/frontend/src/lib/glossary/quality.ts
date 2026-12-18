import type { Term } from '../glossary'

const terms: Record<string, Term> = {
  data_confidence: {
    group: 'Data quality', title: 'Data confidence',
    short: 'How much we trust a player\'s record (0–100): independent sources that agree push it up, open data-quality issues pull it down. High ≥ 80, medium ≥ 55.',
    long: 'Starts at 60. +15 when she is linked to an ESPN recruit, +10 when linked to an ESPN college athlete record, +10 for a confident shoe-circuit match, +5 when Synergy has her AAU team. Each open or accepted issue subtracts 25 (error), 10 (warning) or 3 (info, at most three). Ignored issues don\'t count.',
    formula: '60 + corroboration bonuses − 25·errors − 10·warnings − 3·min(info, 3), clipped to 0–100',
  },
  qa_issue: {
    group: 'Data quality', title: 'Data-quality issue',
    short: 'A specific disagreement or gap found by an automated check, e.g. ESPN and Synergy list different heights, or a top-25 recruit has no college record.',
    long: 'Accept = the issue is real and known (it still lowers confidence). Ignore = a false alarm (it stops counting). Override = record the correct value; the analytics layer applies overrides on top of source data. Decisions survive re-runs.',
  },
  circuit_stats: {
    group: 'Data quality', title: 'Shoe-circuit stats',
    short: 'Per-game stats from grassroots circuits (adidas 3SSB, Under Armour Next), matched to recruits and college players.',
    long: 'adidas 3SSB comes from adidas3ssb.com\'s public stats tables (2025 summer; earlier seasons are not published there). UA Next comes only from Internet Archive snapshots of its team pages (2022–2024) because the live site blocks scripted access. Nike EYBL is not scraped (its stats provider disallows it); Synergy\'s circuit leagues would cover all three once access is granted.',
    source: 'adidas3ssb.com · web.archive.org (underarmournext.com)',
  },
  circuit_match: {
    group: 'Data quality', title: 'Circuit match confidence',
    short: 'How sure we are that a circuit player is this recruit / college player: name similarity, grad class implied by age group (17U in summer S ≈ class S+1), and whether Synergy has her on the same club that summer.',
    long: 'UA Next pages are rendered from Synergy, so those rows carry her Synergy id and match exactly (confidence 1.0). Other rows: name score × 1.0 when Synergy\'s AAU team corroborates the club (×0.85 otherwise), −0.05 per class year off, −0.15 if another candidate is nearly as good. Below 0.6 we don\'t match.',
    formula: 'name/100 × (1.0 | 0.85) − 0.05·|class off| − 0.15·ambiguous',
  },
}

export default terms
