import clsx from 'clsx'
import { Download, FlaskConical, Sparkles, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { Card, Empty } from '../components/ui'
import { num, signed } from '../lib/format'
import {
  fitSurvey, surveyExportUrl, useSurvey, useSurveyMutations, useTalent,
  type SurveyFit, type Validation,
} from '../lib/api/survey'

const btn = 'inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-2 text-ui font-medium text-ink hover:border-accent disabled:opacity-50'
const th = 'px-2 py-2 text-left text-caption font-medium text-ink-3'

function Best({ vals, v }: { vals: (number | null)[]; v: number | null }) {
  const max = Math.max(...vals.filter((x): x is number => x != null))
  return <span className={clsx('tabular', v != null && v === max ? 'font-bold text-pos-ink' : 'text-ink')}>{num(v, 3)}</span>
}

/** Team-Neutral Talent: fitted parameters + out-of-sample validation. */
export function TalentCard() {
  const { data } = useTalent()
  const { validate } = useSurveyMutations()
  const p = data?.params
  const val: Validation | null = (validate.data as Validation | undefined) ?? data?.validation ?? null
  return (
    <Card title="Team-Neutral Talent (TNT)" info="tnt"
          subtitle="Talent with the team taken out: what she'd produce on an average D1 team. Fit from players who changed schools."
          action={<button className={btn} disabled={validate.isPending} onClick={() => validate.mutate()}>
            <FlaskConical size={14} className="text-accent-ink" />{validate.isPending ? 'Running…' : 'Run validation'}</button>}>
      {!p?.ok ? <Empty>{p?.reason ?? 'Not fitted yet.'}</Empty> : (
        <div className="grid gap-4 text-caption lg:grid-cols-2">
          <div className="grid gap-2">
            <div className="rounded-lg bg-surface-2 px-3 py-2 font-mono text-micro text-ink">
              tnt = r·(impact − {num(p.beta, 3)}·team_net) + (1−r)·prior<br />
              prior = {num(p.prior_intercept, 2)} + {num(p.prior_net, 3)}·team_net + {num(p.prior_min_share, 2)}·min_share<br />
              r = poss / (poss + {num(p.k, 0)})
            </div>
            <ul className="grid gap-1 text-ink-2">
              <li><b className="text-ink">Team boost:</b> each point of team net rating adds {num(p.beta, 3)} to a player's impact. Measured from {p.n_moves.toLocaleString()} transfers against the new team's rating the year before she arrived.</li>
              <li><b className="text-ink">Program prior:</b> before her own numbers count, a player on a +60 team who earns half the minutes is expected at {signed(p.prior_intercept + p.prior_net * 60 + p.prior_min_share * 0.5, 1)} impact; on a −10 team, {signed(p.prior_intercept - p.prior_net * 10 + p.prior_min_share * 0.5, 1)}. Making UConn's rotation is evidence of talent.</li>
              <li><b className="text-ink">Shrinkage:</b> at {num(p.k, 0)} possessions her own numbers and the prior count equally. More possessions means more of her own numbers.</li>
            </ul>
          </div>
          <div>
            {!val ? <Empty>Press “Run validation” to test CIS vs TNT out of sample.</Empty> : (
              <div className="grid gap-3">
                <table className="w-full tabular">
                  <thead><tr className="border-b border-line"><th className={th}>Predicts →</th><th className={th}>next team</th><th className={th}>low-min</th><th className={th}>yr→yr</th><th className={th}>WNBA</th></tr></thead>
                  <tbody>
                    {val.transfer.rows.map((r) => {
                      const st = val.stability.rows.find((x) => x.measure === r.measure)
                      const wn = val.wnba.rows.find((x) => x.measure === r.measure)
                      return (
                        <tr key={r.measure} className="border-b border-line last:border-0">
                          <td className="px-2 py-1.5 font-medium text-ink">{r.measure}</td>
                          <td className="px-2 py-1.5"><Best vals={val.transfer.rows.map((x) => x.next_team_neutral)} v={r.next_team_neutral} /></td>
                          <td className="px-2 py-1.5"><Best vals={val.transfer.rows.map((x) => x.low_minutes_next_neutral)} v={r.low_minutes_next_neutral} /></td>
                          <td className="px-2 py-1.5">{st ? <Best vals={val.stability.rows.map((x) => x.next_season)} v={st.next_season} /> : '—'}</td>
                          <td className="px-2 py-1.5">{wn ? <Best vals={val.wnba.rows.map((x) => x.wnba_auc)} v={wn.wnba_auc} /> : '—'}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
                <div className="text-micro text-ink-3">
                  Spearman ρ (WNBA column: AUC). <b>Next team:</b> {val.transfer.n.toLocaleString()} moves after {val.transfer.split}, predicting her team-neutral impact at the new school. The model is fit on earlier moves only. <b>Low-min:</b> players with under 150 possessions before the move ({val.transfer.n_low_minutes}). <b>Yr→yr:</b> same team, next season ({val.stability.n.toLocaleString()}).
                  {val.run_at && <> Last run {val.run_at.slice(0, 16)}.</>}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </Card>
  )
}

/** Staff survey: build sample, download per-rater CSVs, upload returns, agreement, fit. */
export function SurveyCard({ onFit }: { onFit: (best: Record<string, number>) => void }) {
  const { data } = useSurvey()
  const { build, upload } = useSurveyMutations()
  const [raters, setRaters] = useState('')
  const [fit, setFit] = useState<SurveyFit | null>(null)
  const [fitting, setFitting] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const run = data?.runs?.[0]
  const a = data?.agreement

  const onFiles = async (fl: FileList | null) => {
    if (!fl?.length) return
    const files: Record<string, string> = {}
    for (const f of Array.from(fl)) files[f.name] = await f.text()
    upload.mutate(files)
    if (file.current) file.current.value = ''
  }
  const runFit = async () => {
    setFitting(true)
    try { const r = await fitSurvey(); setFit(r); if (r.best) onFit(r.best) } finally { setFitting(false) }
  }

  return (
    <Card title="Staff survey (Michigan, 1–5 output)" info="survey"
          subtitle="Several staff rate the same ~50 Michigan player-seasons, plus some of those players' seasons at other schools. The consensus calibrates the model.">
      <div className="mb-4 grid gap-3 text-caption lg:grid-cols-3">
        <div className="grid content-start gap-2 rounded-lg bg-surface-2 p-3">
          <b className="text-ink">1. Sample</b>
          {run ? <span className="text-ink-2">{run.survey_id}: {run.n_items} items · {run.n_raters} raters · {run.n_ratings} ratings</span>
               : <span className="text-ink-3">No survey yet.</span>}
          <button className={btn} disabled={build.isPending} onClick={() => build.mutate({ n: 50, cross: 10, seed: Date.now() % 1000 })}>
            {build.isPending ? 'Sampling…' : run ? 'Draw a new sample' : 'Draw sample (50 + 10 cross-team)'}</button>
          <span className="text-ink-3">Stratified by season and by talent level, so the sample runs from reserves to stars.</span>
        </div>
        <div className="grid content-start gap-2 rounded-lg bg-surface-2 p-3">
          <b className="text-ink">2. Send CSVs</b>
          <input value={raters} onChange={(e) => setRaters(e.target.value)} placeholder="Rater names, comma-separated"
                 className="h-8 rounded-md border border-line bg-surface px-2 text-caption text-ink focus-visible:border-accent" />
          <div className="flex flex-wrap gap-1.5">
            {run && raters.split(',').map((r) => r.trim()).filter(Boolean).map((r) => (
              <a key={r} href={surveyExportUrl(run.survey_id, r)} className={btn}><Download size={13} />{r}</a>
            ))}
          </div>
          <span className="text-ink-3">The CSVs have no model scores, so raters aren't anchored. Rows are shuffled per rater, and the rubric is in the header.</span>
        </div>
        <div className="grid content-start gap-2 rounded-lg bg-surface-2 p-3">
          <b className="text-ink">3. Upload returns</b>
          <input ref={file} type="file" accept=".csv,text/csv" multiple className="hidden" onChange={(e) => onFiles(e.target.files)} />
          <button className={btn} onClick={() => file.current?.click()} disabled={upload.isPending}><Upload size={13} />{upload.isPending ? 'Importing…' : 'Upload CSVs'}</button>
          {upload.data && (
            <ul className="grid gap-0.5">
              {upload.data.files.map((f) => (
                <li key={f.file} className={f.errors.length ? 'text-neg-ink' : 'text-ink-2'}>
                  {f.file}: {f.errors.length ? `rejected — ${f.errors.slice(0, 3).join(' ')}` : `${f.rows} ratings (${f.rater})`}
                </li>
              ))}
            </ul>
          )}
          {upload.error && <span className="text-neg-ink">{String(upload.error)}</span>}
        </div>
      </div>

      {!a?.n ? <Empty>{a?.error ?? 'No ratings imported yet.'}</Empty> : (
        <div className="grid gap-4 xl:grid-cols-[1fr_1.3fr]">
          <div className="grid content-start gap-3 text-caption">
            <div className="grid grid-cols-3 gap-2">
              <Stat label="Raters agree (ICC avg)" value={num(a.icc?.icc_average, 2)} hint={`single ${num(a.icc?.icc_single, 2)} · α ${num(a.kripp_alpha, 2)}`} />
              <Stat label="Human ceiling ρ" value={num(a.human_ceiling, 2)} hint="each rater vs the others" />
              <Stat label="Rated items" value={a.n} hint={(a.raters ?? []).join(', ')} />
            </div>
            <table className="w-full tabular">
              <thead><tr className="border-b border-line"><th className={th}>Model vs staff</th><th className={th}>ρ all</th><th className={th}>ρ leave-one-out</th></tr></thead>
              <tbody>{(a.model ?? []).map((m) => (
                <tr key={m.measure} className="border-b border-line last:border-0"><td className="px-2 py-1.5 text-ink">{m.measure}</td>
                  <td className="px-2 py-1.5 text-ink">{num(m.spearman, 3)}</td><td className="px-2 py-1.5 text-ink">{num(m.vs_others, 3)}</td></tr>))}
                <tr className="border-b border-line"><td className="px-2 py-1.5 text-ink-2">A staff member vs the others (human ceiling)</td><td /><td className="px-2 py-1.5 text-ink">{num(a.human_ceiling, 3)}</td></tr>
                {a.cross_team && a.cross_team.n > 0 && (
                  <tr><td className="px-2 py-1.5 text-ink-2">Cross-team pairs ({a.cross_team.n}): orders Michigan vs other school like staff</td>
                    <td colSpan={2} className="px-2 py-1.5 text-ink">CIS {num((a.cross_team.cis_rate ?? 0) * 100, 0)}% · TNT {num((a.cross_team.tnt_rate ?? 0) * 100, 0)}%</td></tr>)}
              </tbody>
            </table>
            <div className="flex items-center gap-2">
              <button className={btn} onClick={runFit} disabled={fitting}><Sparkles size={14} className="text-accent-ink" />{fitting ? 'Fitting…' : 'Fit model to survey'}</button>
            </div>
            {fit && (
              <div className="rounded-lg bg-accent-soft px-3 py-2 text-ink">
                {fit.error ? fit.error : <>
                  Best ρ {num(fit.spearman, 2)} (current {num(fit.current_spearman, 2)}). Cross-validated: {num(fit.cv_spearman, 2)} vs {num(fit.cv_current_spearman, 2)}.
                  Tiers: Rotation ≥ {fit.tiers?.tier_rotation}, Starter ≥ {fit.tiers?.tier_starter}, Star ≥ {fit.tiers?.tier_star} ({num((fit.tiers?.tier_accuracy ?? 0) * 100, 0)}% match staff bands).
                  {fit.note && <> {fit.note}</>} The sliders now preview it. Press Apply to keep it.
                </>}
              </div>
            )}
          </div>
          <div className="-mx-5 overflow-x-auto">
            <div className="px-5 pb-1 text-caption font-medium text-ink-3">Biggest disagreements (discuss these)</div>
            <table className="w-full text-caption tabular">
              <thead><tr className="border-y border-line bg-surface-2"><th className={clsx(th, 'pl-5')}>Player</th><th className={th}>Staff</th><th className={th}>CIS</th><th className={th}>TNT</th><th className={th}>Team ±</th></tr></thead>
              <tbody>{(a.disagreements ?? []).map((r) => (
                <tr key={r.item_id} className="border-b border-line last:border-0">
                  <td className="py-1.5 pl-5 pr-2"><span className="font-semibold text-ink">{r.name}</span> <span className="text-ink-3">{r.season_year} · {r.team_name}</span></td>
                  <td className="px-2 py-1.5 text-ink">{num(r.consensus, 1)}<span className="text-ink-3"> ({r.n_raters})</span></td>
                  <td className="px-2 py-1.5 text-ink">{num(r.cis_pct)}</td>
                  <td className="px-2 py-1.5 text-ink">{num(r.tnt_pct)}</td>
                  <td className="px-2 py-1.5 text-ink-2">{signed(r.team_effect, 1)}</td>
                </tr>))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Card>
  )
}

function Stat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-lg border border-line px-3 py-2">
      <div className="text-caption font-medium text-ink-3">{label}</div>
      <div className="font-display text-h3 font-semibold tabular text-ink">{value}</div>
      {hint && <div className="truncate text-micro text-ink-3">{hint}</div>}
    </div>
  )
}
