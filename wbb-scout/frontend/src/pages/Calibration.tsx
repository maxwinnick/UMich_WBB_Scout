import clsx from 'clsx'
import { Check, RotateCcw, Search, Sparkles, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Card, Empty, InfoTip, Kpi, PageHeader } from '../components/ui'
import {
  fitSettings, previewSettings, searchPlayers, useCalibration, useCalibrationMutations,
  type Evaluation, type Settings,
} from '../lib/api'
import { num, pct, role, signed } from '../lib/format'
import { SurveyCard, TalentCard } from './CalibrationSurvey'

const WEIGHTS: { key: string; label: string; help: string }[] = [
  { key: 'w_wins', label: 'Wins added', help: 'Counting value: how many wins she added (rewards big roles on good teams).' },
  { key: 'w_impact', label: 'Synergy impact', help: 'Rate value: impact per possession, regardless of minutes.' },
  { key: 'w_context', label: 'Team context', help: 'Team net rating × her share of minutes — trusted on a good team.' },
  { key: 'w_defense', label: 'Defensive impact', help: 'Extra credit for defense (helps rim protectors and stoppers who don\'t score much).' },
  { key: 'w_talent', label: 'Team-neutral talent', help: 'TNT: impact with the team boost removed, shrunk toward a program prior for low-minute players.' },
]
const OTHER: { key: string; label: string; min: number; max: number; step: number; help: string; fmt?: (v: number) => string }[] = [
  { key: 'outcome_basis_tnt', label: 'Outcomes measured on', min: 0, max: 1, step: 1, help: 'Recruit outcomes and value over rank use CIS (raw output) or TNT (talent with the team removed, the default).', fmt: (v) => v >= 0.5 ? 'TNT' : 'CIS' },
  { key: 'min_possessions', label: 'Min possessions to qualify', min: 25, max: 300, step: 25, help: 'Below this, a season is ranked in the bottom quarter.' },
  { key: 'best_n', label: 'Outcome = best N seasons', min: 1, max: 4, step: 1, help: 'Average of her best N seasons…' },
  { key: 'window', label: '…within her first M seasons', min: 2, max: 5, step: 1, help: 'How long we wait to judge a recruit.' },
  { key: 'tier_star', label: 'Star cut-off (pct)', min: 70, max: 99, step: 1, help: 'Outcome percentile to count as a Star.' },
  { key: 'tier_starter', label: 'Starter cut-off', min: 40, max: 95, step: 1, help: '' },
  { key: 'tier_rotation', label: 'Rotation cut-off', min: 10, max: 80, step: 1, help: '' },
  { key: 'fit_need_weight', label: 'Portal fit: weight on team needs', min: 0, max: 1, step: 0.05, help: 'Rest of the fit score is overall impact.', fmt: (v) => pct(v) },
  { key: 'basis_grade_weight', label: 'Recruit expectation: rank ↔ grade', min: 0, max: 1, step: 0.25, help: 'What "expected" means for value over expectation: 0 = ESPN rank, 1 = ESPN grade (default).', fmt: (v) => v === 1 ? 'Grade' : v === 0 ? 'Rank' : `${pct(v)} grade` },
]
const LABELS = ['Success', 'Solid', 'Disappointing'] as const
const LABEL_COLOR: Record<string, string> = { Success: 'var(--pos)', Solid: 'var(--mid)', Disappointing: 'var(--neg)' }

function interpret(rho: number | null | undefined) {
  if (rho == null) return 'Label at least 4 players across 2+ categories'
  if (rho >= 0.7) return 'Strong agreement with the staff'
  if (rho >= 0.45) return 'Moderate agreement'
  if (rho >= 0.2) return 'Weak agreement — worth adjusting'
  return 'The model and the staff disagree'
}

export default function Calibration() {
  const { data, isLoading } = useCalibration()
  const { label, apply, reset } = useCalibrationMutations()
  const [st, setSt] = useState<Settings | null>(null)
  const [ev, setEv] = useState<Evaluation | null>(null)
  const [busy, setBusy] = useState(false)
  const [fitMsg, setFitMsg] = useState<string | null>(null)
  const saved = data?.evaluation.settings
  const dirty = useMemo(() => !!st && !!saved && Object.keys(st).some((k) => Math.abs((st[k] ?? 0) - (saved[k] ?? 0)) > 1e-9), [st, saved])

  useEffect(() => { if (data && !st) { setSt(data.evaluation.settings); setEv(data.evaluation) } }, [data, st])
  useEffect(() => { if (data && !dirty) setEv(data.evaluation) }, [data, dirty])

  // live preview (debounced)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => {
    if (!st || !dirty) return
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(async () => {
      setBusy(true)
      try { setEv(await previewSettings(st)) } finally { setBusy(false) }
    }, 350)
  }, [st, dirty])

  if (isLoading || !data || !st || !ev) return <Empty>Loading calibration…</Empty>
  const wsum = WEIGHTS.reduce((s, w) => s + (st[w.key] ?? 0), 0) || 1
  const L = ev.labels

  const runFit = async () => {
    setFitMsg('Searching weight combinations…')
    const r = await fitSettings()
    if (r.error) { setFitMsg(r.error); return }
    setSt({ ...st, ...r.best! })
    setFitMsg(`Best agreement ρ = ${num(r.spearman, 2)} (current ${num(r.current_spearman, 2)}) across ${r.combinations} combinations from ${r.n_labels} labels.${r.note ? ' ' + r.note : ''} Review the preview, then Apply.`)
  }

  return (
    <>
      <PageHeader eyebrow="Tune the model with the staff" title="Calibration">
        <div className="flex flex-wrap gap-2">
          <button onClick={runFit} className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-2 text-ui font-medium text-ink hover:border-accent">
            <Sparkles size={14} className="text-accent-ink" /> Fit to Sean's labels
          </button>
          <button onClick={() => { setSt(data.defaults); reset.mutate() }} className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-2 text-ui text-ink-2 hover:text-ink">
            <RotateCcw size={14} /> Defaults
          </button>
          <button disabled={!dirty || apply.isPending} onClick={() => apply.mutate(st)}
                  className={clsx('rounded-lg px-4 py-2 text-ui font-semibold text-white', dirty ? 'bg-accent hover:opacity-90' : 'cursor-not-allowed bg-[var(--mid)]')}>
            {apply.isPending ? 'Applying…' : dirty ? 'Apply to whole app' : 'Saved'}
          </button>
        </div>
      </PageHeader>

      <Card className="mb-6" title="How to use this with Sean" info="calibration">
        <ol className="grid gap-1 text-ui text-ink-2 md:grid-cols-4 md:gap-4">
          <li><b className="text-ink">1. Label.</b> Mark players he knows well as Success, Solid, or Disappointing (aim for 20–30, mixed).</li>
          <li><b className="text-ink">2. Compare.</b> "Agreement" shows how often the model's verdict matches his.</li>
          <li><b className="text-ink">3. Adjust.</b> Move the sliders — e.g. raise Defensive impact if he says rim protectors are under-valued — and watch agreement and findings update live.</li>
          <li><b className="text-ink">4. Apply.</b> Or press "Fit to Sean's labels", review, then Apply. Every page then uses the new model.</li>
        </ol>
        {fitMsg && <div className="mt-3 rounded-lg bg-accent-soft px-3 py-2 text-caption text-ink">{fitMsg}</div>}
      </Card>

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Labeled players" value={L.n} hint="by the staff" />
        <Kpi label="Agreement (ρ)" value={num(L.spearman, 2)} hint={interpret(L.spearman)} info="calibration" />
        <Kpi label="Tier matches label" value={L.accuracy == null ? '—' : pct(L.accuracy)} hint="Success ≈ Starter+, Solid ≈ Rotation, Disappointing ≈ below" />
        <Kpi label="ESPN rank ↔ outcome" value={num(ev.rank_spearman, 2)} hint="how predictable rankings look under this model" info="rank_spearman" />
      </div>

      <div className="mb-6 grid gap-6 xl:grid-cols-[1fr_1.2fr]">
        <Card title="Model settings" subtitle={busy ? 'Recomputing…' : dirty ? 'Previewing unsaved changes' : 'Currently applied'} info="cis">
          <div className="mb-2 text-caption font-medium text-ink-3">Impact score weights (relative)</div>
          <div className="grid gap-3">
            {WEIGHTS.map((w) => (
              <label key={w.key} className="grid gap-1 text-caption">
                <span className="flex justify-between"><span className="font-medium text-ink">{w.label}</span>
                  <span className="tabular text-ink-2">{pct((st[w.key] ?? 0) / wsum)}</span></span>
                <input type="range" min={0} max={1} step={0.05} value={st[w.key] ?? 0} className="accent-[var(--accent)]"
                       onChange={(e) => setSt({ ...st, [w.key]: Number(e.target.value) })} />
                <span className="text-ink-3">{w.help}</span>
              </label>
            ))}
          </div>
          <div className="mb-2 mt-5 text-caption font-medium text-ink-3">Outcome & tiers</div>
          <div className="grid gap-3 sm:grid-cols-2">
            {OTHER.map((o) => (
              <label key={o.key} className="grid gap-1 text-caption">
                <span className="flex justify-between"><span className="font-medium text-ink">{o.label}</span>
                  <span className="tabular text-ink-2">{o.fmt ? o.fmt(st[o.key]) : st[o.key]}</span></span>
                <input type="range" min={o.min} max={o.max} step={o.step} value={st[o.key] ?? o.min} className="accent-[var(--accent)]"
                       onChange={(e) => setSt({ ...st, [o.key]: Number(e.target.value) })} />
                {o.help && <span className="text-ink-3">{o.help}</span>}
              </label>
            ))}
          </div>
        </Card>

        <div className="grid gap-6">
          <Card title="What changes downstream" subtitle="Value over rank by archetype under these settings" info="value_over_rank">
            <div className="grid gap-1.5 text-caption">
              {(ev.by_role ?? []).map((r) => {
                const max = Math.max(5, ...(ev.by_role ?? []).map((x) => Math.abs(x.mean)))
                return (
                  <div key={r.college_role} className="grid grid-cols-[150px_1fr_48px] items-center gap-2">
                    <span className="truncate text-ink-2">{role(r.college_role)}</span>
                    <div className="relative h-2.5 rounded-full bg-surface-2">
                      <div className="absolute top-0 h-2.5" style={{ left: r.mean >= 0 ? '50%' : `${50 - (Math.abs(r.mean) / max) * 50}%`,
                        width: `${(Math.abs(r.mean) / max) * 50}%`, background: r.mean >= 0 ? 'var(--pos)' : 'var(--neg)', borderRadius: 4 }} />
                    </div>
                    <span className="text-right tabular text-ink">{signed(r.mean, 1)}</span>
                  </div>
                )
              })}
            </div>
            <div className="mt-4 flex flex-wrap gap-2 text-caption">
              {Object.entries(ev.tiers ?? {}).map(([k, v]) => <span key={k} className="rounded-md bg-surface-2 px-2 py-1 text-ink">{k} <b>{v}</b></span>)}
            </div>
          </Card>
          {ev.movers && ev.movers.length > 0 && (
            <Card title="Biggest movers vs. the saved model" subtitle="Recruit outcomes that change most with these settings">
              <ul className="grid gap-1 text-caption">
                {ev.movers.map((m) => (
                  <li key={m.player_id} className="flex justify-between">
                    <Link to={`/players/${m.player_id}`} className="text-ink hover:underline">{m.name}</Link>
                    <span className="tabular font-semibold" style={{ color: m.delta >= 0 ? 'var(--pos)' : 'var(--neg)' }}>{signed(m.delta, 1)}</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>

      <div className="mb-6 grid gap-6">
        <TalentCard />
        <SurveyCard onFit={(best) => setSt({ ...st, ...best })} />
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="Sean's labels" subtitle="Model outcome = best seasons percentile under the settings above" className="overflow-hidden">
          {L.rows.length ? (
            <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
              <table className="w-full text-caption tabular">
                <thead>
                  <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                    <th className="py-2 pl-5 pr-2">Player</th><th className="px-2 py-2">Sean</th><th className="px-2 py-2 text-right">Model</th>
                    <th className="px-2 py-2">Model says</th><th className="px-2 py-2 pr-5" />
                  </tr>
                </thead>
                <tbody>
                  {L.rows.map((r) => (
                    <tr key={r.player_id} className="border-b border-line last:border-0">
                      <td className="py-1.5 pl-5 pr-2"><Link to={`/players/${r.player_id}`} className="font-semibold text-ink hover:underline">{r.name}</Link>
                        {r.note && <div className="text-ink-3">{r.note}</div>}</td>
                      <td className="px-2 py-1.5"><Pill label={r.label} /></td>
                      <td className="px-2 py-1.5 text-right text-ink">{num(r.outcome_pct)}</td>
                      <td className="px-2 py-1.5"><span className="inline-flex items-center gap-1 text-ink-2">
                        {r.agree ? <Check size={13} className="text-pos-ink" /> : <X size={13} className="text-neg-ink" />}{r.model_tier}</span></td>
                      <td className="px-2 py-1.5 pr-5 text-right">
                        <button onClick={() => label.mutate({ player_id: r.player_id, name: r.name, label: null })} className="text-ink-3 hover:text-neg-ink">remove</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <Empty>No labels yet — add some on the right.</Empty>}
        </Card>
        <LabelPicker suggestions={data.suggestions} onLabel={(p, l, note) => label.mutate({ player_id: p.player_id, name: p.name, label: l, note })} />
      </div>
    </>
  )
}

function Pill({ label }: { label: string }) {
  return <span className="inline-flex items-center gap-1.5 text-ink-2"><span className="h-2.5 w-2.5 rounded-full" style={{ background: LABEL_COLOR[label] }} />{label}</span>
}

function LabelPicker({ suggestions, onLabel }: {
  suggestions: { player_id: string; name: string; class_year: number; rank: number; final_team: string; college_role: string; outcome_pct: number }[]
  onLabel: (p: { player_id: string; name: string }, label: string, note?: string) => void
}) {
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<{ player_id: string; name: string; team: string; last_year: number; peak: number }[]>([])
  const [note, setNote] = useState('')
  useEffect(() => {
    if (q.length < 3) { setHits([]); return }
    const t = window.setTimeout(async () => setHits(await searchPlayers(q)), 250)
    return () => window.clearTimeout(t)
  }, [q])
  const rows = q.length >= 3
    ? hits.map((h) => ({ player_id: h.player_id, name: h.name, sub: `${h.team} · last ${h.last_year} · peak ${num(h.peak)}` }))
    : suggestions.map((s) => ({ player_id: s.player_id, name: s.name, sub: `ESPN #${s.rank} '${String(s.class_year).slice(2)} · ${s.final_team ?? ''} · ${role(s.college_role)} · model ${num(s.outcome_pct)}` }))
  return (
    <Card title="Label players" subtitle={q.length >= 3 ? 'Search results' : 'Suggested: well-known recruits from 2019–2022 classes, hits and misses'}>
      <div className="mb-3 grid gap-2 sm:grid-cols-[1fr_1fr]">
        <div className="flex h-9 items-center gap-2 rounded-lg border border-line bg-surface px-3 focus-within:border-accent">
          <Search size={14} className="text-ink-3" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search any player…" className="w-full bg-transparent text-ui text-ink bare-input placeholder:text-ink-3" />
        </div>
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional note (saved with the next label)"
               className="h-9 rounded-lg border border-line bg-surface px-3 text-ui text-ink placeholder:text-ink-3 focus-visible:border-accent" />
      </div>
      <ul className="max-h-[460px] divide-y divide-[var(--border)] overflow-y-auto">
        {rows.map((p) => (
          <li key={p.player_id} className="flex items-center justify-between gap-3 py-2">
            <div className="min-w-0">
              <Link to={`/players/${p.player_id}`} className="block truncate text-ui font-semibold text-ink hover:underline">{p.name}</Link>
              <div className="truncate text-micro text-ink-3">{p.sub}</div>
            </div>
            <div className="flex shrink-0 gap-1">
              {LABELS.map((l) => (
                <button key={l} onClick={() => { onLabel(p, l, note); setNote('') }}
                        className="rounded-md border border-line px-2 py-1 text-micro font-medium text-ink-2 hover:text-ink"
                        style={{ borderColor: 'var(--border)' }}
                        onMouseEnter={(e) => (e.currentTarget.style.borderColor = LABEL_COLOR[l])}
                        onMouseLeave={(e) => (e.currentTarget.style.borderColor = 'var(--border)')}>
                  {l}
                </button>
              ))}
            </div>
          </li>
        ))}
      </ul>
      <div className="mt-2 text-micro text-ink-3">Labels are saved in the local database (calibration_labels) and survive restarts. <InfoTip term="calibration" /></div>
    </Card>
  )
}
