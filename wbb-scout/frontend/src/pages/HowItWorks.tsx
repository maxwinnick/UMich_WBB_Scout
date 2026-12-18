import { useEffect } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Card, PageHeader } from '../components/ui'
import { GLOSSARY, GROUPS } from '../lib/glossary'

const TOUR = [
  { to: '/insights', title: 'Ranking insights', say: 'ESPN is the only ranking authority. Each dot is a top-100 recruit: where she was ranked vs how her college career went. Blue dots beat their ranking. The bars show which archetypes, regions and AAU circuits ESPN systematically over- or under-rates.' },
  { to: '/pipelines', title: 'Pipelines', say: 'Where every D1 player since 2019-20 is from — by state, metro, Census division, or country. Color by "Stars ESPN missed" or "Value over rank" to find under-scouted areas; click any area for its colleges, high schools and AAU programs.' },
  { to: '/teams', title: 'Teams', say: 'Pick a program: how it plays (play types, shot charts, four factors, lineups), what it is losing, what it needs next season, who in the portal fits, and its recruiting pipeline and development score.' },
  { to: '/portal', title: 'Transfer portal', say: 'Every transfer since 2020: efficiency before and after. Tests Sean\'s hypothesis that high-usage mid-major guards struggle when they move up.' },
  { to: '/recruits', title: 'Recruit board', say: 'Every ranked recruit with her college outcome; click into any player for shot charts, situational splits, defense and comps.' },
  { to: '/calibration', title: 'Calibration', say: 'Where Sean tunes the model: label players he knows, move the weights, and see agreement and findings update. Apply saves it for the whole app.' },
]

const SOURCES = [
  ['Synergy Sports (licensed)', 'College box scores, impact & wins added, play types (offense + defense), roles, team-adjusted four factors, 8.5M possessions with shot locations, transfer statuses, careers incl. AAU circuits and WNBA, comps, projections.'],
  ['ESPN recruiting (public, unofficial API)', 'Class rankings & grades 2019–2027, position, height, hometown, high school, commitments, scouting blurbs.'],
  ['ESPN athlete & team records', 'Hometowns and heights for ~14k D1 players; campus locations, colors and logos.'],
  ['ESPN/wehoop box scores', 'Team per player-season, used to trace transfers back to 2019-20.'],
  ['US Census Gazetteer', 'City coordinates for maps and metro roll-ups.'],
]

export default function HowItWorks() {
  const { hash } = useLocation()
  useEffect(() => {
    if (!hash) return
    const t = window.setTimeout(() => document.getElementById(hash.slice(1))?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 150)
    return () => window.clearTimeout(t)
  }, [hash])
  return (
    <>
      <PageHeader eyebrow="For the demo" title="How it works" />

      <Card className="mb-6" title="Suggested demo walkthrough" subtitle="What each page answers, in the order that tells the story">
        <ol className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {TOUR.map((t, i) => (
            <li key={t.to} className="rounded-lg border border-line bg-surface-2 p-3 text-ui">
              <Link to={t.to} className="font-semibold text-ink hover:text-accent-ink">{i + 1}. {t.title} →</Link>
              <p className="mt-1 text-ink-2">{t.say}</p>
            </li>
          ))}
        </ol>
      </Card>

      <div className="mb-6 grid gap-6 xl:grid-cols-[2fr_1fr]">
        <div className="grid gap-6">
          {GROUPS.map((g) => (
            <Card key={g} title={g}>
              <dl className="grid gap-4">
                {Object.entries(GLOSSARY).filter(([, t]) => t.group === g).map(([k, t]) => (
                  <div key={k} id={k} className={hash === `#${k}` ? 'rounded-lg ring-2 ring-[var(--accent)] ring-offset-4 ring-offset-[var(--surface)]' : ''}>
                    <dt className="text-body font-semibold text-ink">{t.title}</dt>
                    <dd className="mt-0.5 text-ui leading-relaxed text-ink-2">
                      {t.short}
                      {t.long && <p className="mt-1">{t.long}</p>}
                      {t.formula && <code className="mt-1.5 block rounded bg-surface-2 px-2 py-1 font-mono text-caption text-ink-2">{t.formula}</code>}
                      {t.source && <p className="mt-1 text-caption text-ink-3">Source: {t.source}</p>}
                    </dd>
                  </div>
                ))}
              </dl>
            </Card>
          ))}
        </div>
        <div className="grid content-start gap-6">
          <Card title="Data sources">
            <dl className="grid gap-3 text-ui">
              {SOURCES.map(([k, v]) => (<div key={k}><dt className="font-semibold text-ink">{k}</dt><dd className="text-ink-2">{v}</dd></div>))}
            </dl>
          </Card>
          <Card title="Read these with care">
            <ul className="grid list-disc gap-2 pl-4 text-ui text-ink-2">
              <li>The success model is a first version — calibrate it with the staff before drawing firm conclusions (e.g. it may under-credit defensive bigs).</li>
              <li>Recent classes (2024–25) have only 1–2 college seasons; their outcomes are noisy.</li>
              <li>ESPN ranks for 2023+ are derived from grades; everyone outside the top 100 shows as #101.</li>
              <li>Clutch / short-clock / ATO splits are often small samples.</li>
              <li>On3 / 247 portal rankings and NIL values are not included (those sites block automated access).</li>
              <li>"Likely out of eligibility" is estimated from seasons played — it doesn't know about redshirts or waivers.</li>
            </ul>
          </Card>
        </div>
      </div>
    </>
  )
}
