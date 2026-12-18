import { useState } from 'react'

/**
 * NCAA women's half court in Synergy coordinates: hoop at (0,0), tenths of a foot,
 * x across the floor (-250..250), y toward half court (baseline at y = -52.5).
 * SVG y is flipped so the baseline sits at the bottom.
 */
const BASE = -52.5
const HALF = 417.5
const W = 500
const H = HALF - BASE
const sx = (x: number) => x + 250
const sy = (y: number) => HALF - y
const ARC_R = 221.5 // 22'1.75"
const CORNER_X = 216.6 // 21'7.875"
const cornerY = Math.sqrt(ARC_R ** 2 - CORNER_X ** 2)

export interface Shot { x: number; y: number; made: boolean; three?: boolean; zone?: string; q?: number | null; d?: number | null }
export interface Bin { x: number; y: number; n: number; fg: number; pps: number }
export interface ZoneRow { zone: string; fga: number; share: number | null; fg: number | null; pps: number | null; d1_pps: number | null; d1_fg: number | null; d1_share: number | null; xpps?: number | null }

function Lines() {
  const stroke = 'var(--text-3)'
  return (
    <g fill="none" stroke={stroke} strokeWidth={2} opacity={0.7}>
      <rect x={0} y={0} width={W} height={H} />
      {/* lane + FT circle */}
      <rect x={sx(-60)} y={sy(137.5)} width={120} height={137.5 - BASE} />
      <circle cx={sx(0)} cy={sy(137.5)} r={60} />
      {/* backboard, rim, restricted arc */}
      <line x1={sx(-30)} x2={sx(30)} y1={sy(-12.5)} y2={sy(-12.5)} />
      <circle cx={sx(0)} cy={sy(0)} r={7.5} />
      <path d={`M ${sx(-40)} ${sy(0)} A 40 40 0 0 1 ${sx(40)} ${sy(0)}`} />
      {/* three-point line */}
      <path d={`M ${sx(-CORNER_X)} ${sy(BASE)} L ${sx(-CORNER_X)} ${sy(cornerY)}
                A ${ARC_R} ${ARC_R} 0 0 1 ${sx(CORNER_X)} ${sy(cornerY)} L ${sx(CORNER_X)} ${sy(BASE)}`} />
      {/* half-court circle */}
      <path d={`M ${sx(-60)} ${sy(HALF)} A 60 60 0 0 0 ${sx(60)} ${sy(HALF)}`} />
    </g>
  )
}

function divColor(delta: number) {
  // diverging: blue = better than D1 in that zone, red = worse; neutral gray at 0
  const t = Math.max(-1, Math.min(1, delta / 0.35))
  return t >= 0 ? `color-mix(in oklab, var(--pos) ${Math.round(t * 100)}%, var(--mid))`
    : `color-mix(in oklab, var(--neg) ${Math.round(-t * 100)}%, var(--mid))`
}

export function Court({ shots, bins, zones, title, defense = false }: {
  shots?: Shot[]; bins?: Bin[]; zones?: ZoneRow[]; title?: string; defense?: boolean
}) {
  const [mode, setMode] = useState<'heat' | 'shots'>(bins?.length ? 'heat' : 'shots')
  const [hover, setHover] = useState<string | null>(null)
  const d1ByZone = Object.fromEntries((zones ?? []).map((z) => [z.zone, z.d1_pps ?? 1]))
  const maxN = Math.max(1, ...(bins ?? []).map((b) => b.n))

  const zoneOf = (x: number, y: number) => {
    const d = Math.hypot(x, y)
    if (d > ARC_R || Math.abs(x) >= CORNER_X) return y <= 90 ? 'Corner 3' : 'Above-break 3'
    if (d <= 40) return 'Rim'
    if (Math.abs(x) <= 60 && y <= 140) return 'Paint'
    return 'Mid-range'
  }

  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-3">
        {title && <div className="text-ui font-semibold text-ink">{title}</div>}
        <div className="flex items-center gap-1 text-micro">
          {bins?.length ? (['heat', 'shots'] as const).filter((m) => m === 'heat' || shots?.length).map((m) => (
            <button key={m} onClick={() => setMode(m)}
              className={`rounded-md px-2 py-1 font-medium ${mode === m ? 'bg-surface-2 text-ink' : 'text-ink-3 hover:text-ink'}`}>
              {m === 'heat' ? 'Hot zones' : 'Every shot'}
            </button>
          )) : null}
        </div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full rounded-lg bg-surface-2" role="img"
           aria-label={title ?? 'Shot chart'}>
        <Lines />
        {mode === 'heat' && bins?.map((b, i) => {
          const z = zoneOf(b.x, b.y)
          const delta = (b.pps - (d1ByZone[z] ?? 1)) * (defense ? -1 : 1)
          const r = 4 + 13 * Math.sqrt(b.n / maxN)
          const key = `${b.x},${b.y}`
          return (
            <g key={i} onMouseEnter={() => setHover(key)} onMouseLeave={() => setHover(null)}>
              <rect x={sx(b.x) - r} y={sy(b.y) - r} width={r * 2} height={r * 2} rx={3}
                    fill={divColor(delta)} stroke="var(--surface)" strokeWidth={1.5} opacity={b.n < 3 ? 0.45 : 0.95} />
              {hover === key && (
                <g pointerEvents="none">
                  <rect x={Math.min(sx(b.x) + 10, W - 150)} y={Math.max(sy(b.y) - 52, 4)} width={140} height={46} rx={6}
                        fill="var(--surface)" stroke="var(--border)" />
                  <text x={Math.min(sx(b.x) + 18, W - 142)} y={Math.max(sy(b.y) - 34, 22)} fontSize={12} fill="var(--text)">
                    {b.n} FGA · {(b.fg * 100).toFixed(0)}% FG</text>
                  <text x={Math.min(sx(b.x) + 18, W - 142)} y={Math.max(sy(b.y) - 18, 38)} fontSize={12} fill="var(--text-2)">
                    {b.pps.toFixed(2)} pts/shot ({z})</text>
                </g>
              )}
            </g>
          )
        })}
        {mode === 'shots' && shots?.map((s, i) => s.made ? (
          <circle key={i} cx={sx(s.x)} cy={sy(s.y)} r={5} fill="var(--s1)" stroke="var(--surface)" strokeWidth={1} opacity={0.85}>
            <title>{`${s.zone ?? ''} · made${s.d != null ? ` · ${s.d} ft` : ''}${s.q != null ? ` · xPPS ${s.q}` : ''}`}</title>
          </circle>
        ) : (
          <g key={i} stroke="var(--neg)" strokeWidth={1.6} opacity={0.75}>
            <line x1={sx(s.x) - 4} x2={sx(s.x) + 4} y1={sy(s.y) - 4} y2={sy(s.y) + 4} />
            <line x1={sx(s.x) - 4} x2={sx(s.x) + 4} y1={sy(s.y) + 4} y2={sy(s.y) - 4} />
            <title>{`${s.zone ?? ''} · missed${s.d != null ? ` · ${s.d} ft` : ''}`}</title>
          </g>
        ))}
      </svg>
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-micro text-ink-3">
        {mode === 'heat' ? (
          <>
            <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-[var(--pos)]" />{defense ? 'Holds below D1' : 'Above D1'} pts/shot for the zone</span>
            <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-[var(--mid)]" />D1 average</span>
            <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-[var(--neg)]" />{defense ? 'Gives up more' : 'Below D1'}</span>
            <span>size = volume</span>
          </>
        ) : (
          <>
            <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[var(--s1)]" />Made</span>
            <span className="inline-flex items-center gap-1.5 text-neg-ink">✕ <span className="text-ink-3">Missed</span></span>
          </>
        )}
      </div>
    </div>
  )
}

export function ZoneTable({ zones, defense = false }: { zones: ZoneRow[]; defense?: boolean }) {
  return (
    <table className="w-full text-caption tabular">
      <thead>
        <tr className="text-left text-micro uppercase tracking-wider text-ink-3">
          <th className="py-1.5 font-semibold">Zone</th><th className="py-1.5 text-right font-semibold">Share</th>
          <th className="py-1.5 text-right font-semibold">FG%</th><th className="py-1.5 text-right font-semibold">Pts/shot</th>
          <th className="py-1.5 text-right font-semibold">vs D1</th>
        </tr>
      </thead>
      <tbody>
        {zones.map((z) => {
          const delta = z.pps != null && z.d1_pps != null ? (z.pps - z.d1_pps) * (defense ? -1 : 1) : null
          return (
            <tr key={z.zone} className="border-t border-line">
              <td className="py-1.5 text-ink-2">{z.zone}</td>
              <td className="py-1.5 text-right text-ink">{z.share != null ? `${(z.share * 100).toFixed(0)}%` : '—'}
                {z.d1_share != null && <span className="ml-1 text-ink-3">({(z.d1_share * 100).toFixed(0)})</span>}</td>
              <td className="py-1.5 text-right text-ink">{z.fg != null ? `${(z.fg * 100).toFixed(1)}%` : '—'}</td>
              <td className="py-1.5 text-right text-ink">{z.pps?.toFixed(2) ?? '—'}</td>
              <td className="py-1.5 text-right">
                {delta == null ? '—' : <span className={delta >= 0.05 ? 'font-semibold text-ink' : 'text-ink-2'}>
                  <span style={{ color: delta >= 0 ? 'var(--pos)' : 'var(--neg)' }}>{delta >= 0 ? '▲' : '▼'}</span> {Math.abs(delta).toFixed(2)}
                </span>}
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
