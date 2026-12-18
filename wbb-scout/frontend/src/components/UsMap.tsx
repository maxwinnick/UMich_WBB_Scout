import { geoAlbersUsa, geoPath } from 'd3-geo'
import { useMemo, useState } from 'react'
import { feature, mesh } from 'topojson-client'
import type { GeometryCollection, Topology } from 'topojson-specification'
import statesTopo from 'us-atlas/states-albers-10m.json'

// us-atlas "albers" files are pre-projected to 975x610 with this exact projection
const projection = geoAlbersUsa().scale(1300).translate([487.5, 305])
const W = 975
const H = 610

const FIPS: Record<string, string> = {
  '01': 'AL', '02': 'AK', '04': 'AZ', '05': 'AR', '06': 'CA', '08': 'CO', '09': 'CT', '10': 'DE', '11': 'DC', '12': 'FL',
  '13': 'GA', '15': 'HI', '16': 'ID', '17': 'IL', '18': 'IN', '19': 'IA', '20': 'KS', '21': 'KY', '22': 'LA', '23': 'ME',
  '24': 'MD', '25': 'MA', '26': 'MI', '27': 'MN', '28': 'MS', '29': 'MO', '30': 'MT', '31': 'NE', '32': 'NV', '33': 'NH',
  '34': 'NJ', '35': 'NM', '36': 'NY', '37': 'NC', '38': 'ND', '39': 'OH', '40': 'OK', '41': 'OR', '42': 'PA', '44': 'RI',
  '45': 'SC', '46': 'SD', '47': 'TN', '48': 'TX', '49': 'UT', '50': 'VT', '51': 'VA', '53': 'WA', '54': 'WV', '55': 'WI', '56': 'WY',
}

export interface MapPoint { key: string; label: string; lat: number; lon: number; value: number; sub?: string }
/** A curved flow between two places (transfers, coaching moves). `dashed` for a second series. */
export interface MapArc {
  key: string; from: { lat: number; lon: number }; to: { lat: number; lon: number }
  color?: string; width?: number; dashed?: boolean; label: string; sub?: string; highlight?: boolean
}

function arcPath(a: [number, number], b: [number, number]) {
  const [x1, y1] = a, [x2, y2] = b
  const dx = x2 - x1, dy = y2 - y1
  const d = Math.hypot(dx, dy) || 1
  const bend = Math.min(120, d * 0.25)
  // control point perpendicular to the chord (always bowing "up" on screen)
  const nx = -dy / d, ny = dx / d
  const s = ny > 0 ? -1 : 1
  return `M${x1},${y1} Q${(x1 + x2) / 2 + s * nx * bend},${(y1 + y2) / 2 + s * ny * bend} ${x2},${y2}`
}

/** Color for a value: sequential blue (magnitude) or diverging blue/red around 0. */
export function scaleColor(v: number | null | undefined, max: number, diverging: boolean) {
  if (v == null || Number.isNaN(v)) return 'var(--surface-2)'
  if (diverging) {
    const t = Math.max(-1, Math.min(1, v / (max || 1)))
    return t >= 0 ? `color-mix(in oklab, var(--pos) ${Math.round(15 + t * 85)}%, var(--surface-2))`
      : `color-mix(in oklab, var(--neg) ${Math.round(15 - t * 85)}%, var(--surface-2))`
  }
  const t = Math.max(0, Math.min(1, v / (max || 1)))
  return `color-mix(in oklab, var(--s1) ${Math.round(10 + Math.sqrt(t) * 90)}%, var(--surface-2))`
}

export function UsMap({ stateValues, points, arcs, onArc, campus, selected, onSelect, diverging = false, fmt = (v) => String(v), metricLabel }: {
  stateValues?: Record<string, number | null>
  points?: MapPoint[]
  arcs?: MapArc[]
  onArc?: (key: string) => void
  campus?: { lat: number; lon: number; label: string } | null
  selected?: string | null
  onSelect?: (key: string) => void
  diverging?: boolean
  fmt?: (v: number) => string
  metricLabel?: string
}) {
  const [hover, setHover] = useState<{ x: number; y: number; text: string; sub?: string } | null>(null)
  const topo = statesTopo as unknown as Topology<{ states: GeometryCollection }>
  const states = useMemo(() => feature(topo, topo.objects.states) as unknown as GeoJSON.FeatureCollection, [topo])
  const borders = useMemo(() => mesh(topo, topo.objects.states, (a, b) => a !== b), [topo])
  const path = geoPath()
  const vals = Object.values(stateValues ?? {}).filter((v): v is number => v != null)
  const sMax = diverging ? Math.max(1, ...vals.map(Math.abs)) : Math.max(1, ...vals)
  const pMax = Math.max(1, ...(points ?? []).map((p) => Math.abs(p.value)))

  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="United States map">
        <g>
          {states.features.map((f) => {
            const st = FIPS[String(f.id).padStart(2, '0')]
            const v = stateValues?.[st]
            const isSel = selected === st
            return (
              <path key={String(f.id)} d={path(f) ?? ''}
                    fill={stateValues ? scaleColor(v, sMax, diverging) : 'var(--surface-2)'}
                    stroke={isSel ? 'var(--accent)' : 'none'} strokeWidth={isSel ? 3 : 0}
                    className={onSelect && stateValues ? 'cursor-pointer hover:opacity-80' : ''}
                    onClick={() => stateValues && onSelect?.(st)}
                    onMouseMove={(e) => stateValues && setHover({ x: e.nativeEvent.offsetX, y: e.nativeEvent.offsetY, text: st, sub: v == null ? 'no players' : `${metricLabel ?? ''} ${fmt(v)}` })}
                    onMouseLeave={() => setHover(null)} />
            )
          })}
          <path d={path(borders) ?? ''} fill="none" stroke="var(--surface)" strokeWidth={1} pointerEvents="none" />
        </g>
        {campus && (() => {
          const xy = projection([campus.lon, campus.lat])
          return xy && points?.map((p) => {
            const q = projection([p.lon, p.lat])
            return q ? <line key={'l' + p.key} x1={xy[0]} y1={xy[1]} x2={q[0]} y2={q[1]} stroke="var(--s1)" strokeOpacity={0.25}
                             strokeWidth={1 + 3 * (p.value / pMax)} pointerEvents="none" /> : null
          })
        })()}
        {arcs && (
          <g fill="none">
            {arcs.map((a) => {
              const p = projection([a.from.lon, a.from.lat]), q = projection([a.to.lon, a.to.lat])
              if (!p || !q) return null
              const d = arcPath(p as [number, number], q as [number, number])
              return (
                <g key={a.key} className={onArc ? 'cursor-pointer' : ''} onClick={() => onArc?.(a.key)}
                   onMouseMove={(e) => setHover({ x: e.nativeEvent.offsetX, y: e.nativeEvent.offsetY, text: a.label, sub: a.sub })}
                   onMouseLeave={() => setHover(null)}>
                  <path d={d} stroke="transparent" strokeWidth={12} />
                  <path d={d} stroke={a.color ?? 'var(--s1)'} strokeOpacity={a.highlight ? 0.95 : 0.45}
                        strokeWidth={a.width ?? 1.5} strokeDasharray={a.dashed ? '5 4' : undefined} strokeLinecap="round" />
                  <circle cx={q[0]} cy={q[1]} r={(a.width ?? 1.5) + 1.5} fill={a.color ?? 'var(--s1)'} stroke="var(--surface)" strokeWidth={1} />
                </g>
              )
            })}
          </g>
        )}
        {points?.map((p) => {
          const xy = projection([p.lon, p.lat])
          if (!xy) return null
          const r = 4 + 22 * Math.sqrt(Math.abs(p.value) / pMax)
          const isSel = selected === p.key
          return (
            <circle key={p.key} cx={xy[0]} cy={xy[1]} r={r}
                    fill={diverging ? scaleColor(p.value, pMax, true) : 'var(--s1)'} fillOpacity={diverging ? 0.95 : 0.6}
                    stroke={isSel ? 'var(--accent)' : 'var(--surface)'} strokeWidth={isSel ? 3 : 1.5}
                    className={onSelect ? 'cursor-pointer' : ''} onClick={() => onSelect?.(p.key)}
                    onMouseMove={(e) => setHover({ x: e.nativeEvent.offsetX, y: e.nativeEvent.offsetY, text: p.label, sub: p.sub ?? fmt(p.value) })}
                    onMouseLeave={() => setHover(null)} />
          )
        })}
        {campus && (() => {
          const xy = projection([campus.lon, campus.lat])
          return xy ? (
            <g pointerEvents="none">
              <circle cx={xy[0]} cy={xy[1]} r={9} fill="var(--accent)" stroke="var(--surface)" strokeWidth={3} />
              <text x={xy[0] + 13} y={xy[1] + 5} fontSize={18} fontWeight={700} fill="var(--text)">{campus.label}</text>
            </g>
          ) : null
        })()}
      </svg>
      {hover && (
        <div className="pointer-events-none absolute z-10 rounded-lg border border-line bg-surface px-3 py-2 text-caption shadow-lg"
             style={{ left: Math.min(hover.x + 12, 9999), top: hover.y + 12 }}>
          <div className="font-semibold text-ink">{hover.text}</div>
          {hover.sub && <div className="text-ink-2">{hover.sub}</div>}
        </div>
      )}
    </div>
  )
}
