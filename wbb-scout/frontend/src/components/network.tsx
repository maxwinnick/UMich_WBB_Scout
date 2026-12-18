import clsx from 'clsx'
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from 'd3-force'
import type { SimulationLinkDatum, SimulationNodeDatum } from 'd3-force'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import type { Coach, Graph, Tenure, TitleNorm } from '../lib/api/coaches'
import { TITLE_COLOR, TITLE_LABEL, teamColor } from '../lib/api/coaches'
import { seasonLabel } from '../lib/format'

type N = SimulationNodeDatum & { id: string; c: Coach; r: number }
type L = SimulationLinkDatum<N> & { graduated: boolean; seasons: number; team: string | null | undefined }

function layout(g: Graph, root?: string | null) {
  const nodes: N[] = g.nodes.map((c) => ({ id: c.coach_id, c, r: 4 + 3.2 * Math.sqrt(c.head_coach_years || 0) }))
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const links: L[] = g.edges.filter((e) => byId.has(e.head_id) && byId.has(e.assistant_id))
    .map((e) => ({ source: e.head_id, target: e.assistant_id, graduated: e.graduated, seasons: e.seasons, team: e.team_name }))
  const r = root ? byId.get(root) : undefined
  if (r) { r.fx = 0; r.fy = 0 }
  const sim = forceSimulation(nodes)
    .force('link', forceLink<N, L>(links).id((d) => d.id).distance((l) => (l.graduated ? 70 : 45)).strength(0.6))
    .force('charge', forceManyBody().strength(root ? -260 : -90))
    .force('collide', forceCollide<N>((d) => d.r + 3))
    .force('x', forceX(0).strength(root ? 0.02 : 0.05))
    .force('y', forceY(0).strength(root ? 0.02 : 0.07))
    .stop()
  for (let i = 0; i < 320; i++) sim.tick()
  const xs = nodes.map((n) => n.x ?? 0), ys = nodes.map((n) => n.y ?? 0)
  const pad = 40
  const minX = Math.min(...xs) - pad, maxX = Math.max(...xs) + pad, minY = Math.min(...ys) - pad, maxY = Math.max(...ys) + pad
  return { nodes, links, box: { minX, minY, w: Math.max(200, maxX - minX), h: Math.max(200, maxY - minY) } }
}

/** Force-directed coaching tree. Click a coach to select; wheel to zoom, drag to pan. */
export function CoachGraph({ graph, root, selected, onSelect, labelMinHc = 6, height = 620 }: {
  graph: Graph; root?: string | null; selected?: string | null; onSelect?: (id: string) => void; labelMinHc?: number; height?: number
}) {
  const { nodes, links, box } = useMemo(() => layout(graph, root), [graph, root])
  const [view, setView] = useState(box)
  const [shown, setShown] = useState(box)
  if (shown !== box) { setShown(box); setView(box) }  // new graph: reset zoom (render-time, no effect)
  const [hover, setHover] = useState<string | null>(null)
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null)
  const svg = useRef<SVGSVGElement>(null)

  const focus = hover ?? (selected !== root ? selected : null)  // a tree's root shouldn't dim its own tree
  const near = useMemo(() => {
    if (!focus) return null
    const s = new Set([focus])
    links.forEach((l) => {
      const a = (l.source as N).id, b = (l.target as N).id
      if (a === focus) s.add(b)
      if (b === focus) s.add(a)
    })
    return s
  }, [focus, links])

  useEffect(() => {
    const el = svg.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const rect = el.getBoundingClientRect()
      const k = Math.exp(e.deltaY * 0.0015)
      setView((v) => {
        const px = v.minX + ((e.clientX - rect.left) / rect.width) * v.w
        const py = v.minY + ((e.clientY - rect.top) / rect.height) * v.h
        const w = Math.min(box.w * 3, Math.max(120, v.w * k)), h = w * (v.h / v.w)
        return { minX: px - ((px - v.minX) / v.w) * w, minY: py - ((py - v.minY) / v.h) * h, w, h }
      })
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [box])

  return (
    <div className="relative overflow-hidden rounded-lg bg-surface-2" style={{ height }}>
      <svg ref={svg} viewBox={`${view.minX} ${view.minY} ${view.w} ${view.h}`} className="h-full w-full touch-none select-none"
           preserveAspectRatio="xMidYMid meet" role="img" aria-label="Coaching tree network"
           onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, vx: view.minX, vy: view.minY }; (e.target as Element).setPointerCapture?.(e.pointerId) }}
           onPointerMove={(e) => {
             const d = drag.current, el = svg.current
             if (!d || !el) return
             const s = view.w / el.getBoundingClientRect().width
             setView((v) => ({ ...v, minX: d.vx - (e.clientX - d.x) * s, minY: d.vy - (e.clientY - d.y) * s }))
           }}
           onPointerUp={() => { drag.current = null }}>
        <g>
          {links.map((l, i) => {
            const a = l.source as N, b = l.target as N
            const on = near ? near.has(a.id) && near.has(b.id) && (a.id === focus || b.id === focus) : false
            return <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y}
                         stroke={l.graduated ? 'var(--s1)' : 'var(--mid)'} strokeWidth={on ? 2.4 : l.graduated ? 1.4 : 0.8}
                         strokeOpacity={near ? (on ? 0.95 : 0.08) : l.graduated ? 0.55 : 0.35} />
          })}
        </g>
        <g>
          {nodes.map((n) => {
            const dim = near && !near.has(n.id)
            const isSel = n.id === selected || n.id === root
            const showLabel = isSel || n.id === hover || (near?.has(n.id) ?? false) || n.c.head_coach_years >= labelMinHc || nodes.length <= 40
            const t = (n.c.current_title_norm ?? 'Other') as TitleNorm
            return (
              <g key={n.id} transform={`translate(${n.x},${n.y})`} opacity={dim ? 0.18 : 1} className="cursor-pointer"
                 onPointerDown={(e) => e.stopPropagation()}
                 onClick={() => onSelect?.(n.id)} onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}>
                <circle r={n.r + 2.5} fill={teamColor(n.c.team_color)} opacity={0.9} />
                <circle r={n.r} fill={TITLE_COLOR[t]} stroke={isSel ? 'var(--accent)' : 'var(--surface)'} strokeWidth={isSel ? 3 : 1} />
                {showLabel && (
                  <text y={-n.r - 6} textAnchor="middle" fontSize={isSel ? 13 : 10.5} fontWeight={isSel ? 700 : 600}
                        fill="var(--text)" stroke="var(--surface-2)" strokeWidth={3} paintOrder="stroke">{n.c.name}</text>
                )}
              </g>
            )
          })}
        </g>
      </svg>
      {hover && (() => {
        const c = nodes.find((n) => n.id === hover)?.c
        return c ? (
          <div className="pointer-events-none absolute left-3 top-3 max-w-[260px] rounded-lg border border-line bg-surface px-3 py-2 text-caption shadow-lg">
            <div className="font-semibold text-ink">{c.name}</div>
            <div className="text-ink-2">{c.current_title_norm ? TITLE_LABEL[c.current_title_norm] : '—'} · {c.team_name ?? '—'}</div>
            <div className="text-ink-3">{c.head_coach_years} HC seasons · {c.n_schools} schools · {seasonLabel(c.first_seen)}–{seasonLabel(c.last_seen)}</div>
          </div>
        ) : null
      })()}
      <div className="absolute bottom-2 right-3 text-micro text-ink-3">scroll to zoom · drag to pan</div>
    </div>
  )
}

/** Career as a strip of stints across the seasons we have, in school colors. */
export function CareerStrip({ tenures, from = 2020, to = 2027, compact = false }: { tenures: Tenure[]; from?: number; to?: number; compact?: boolean }) {
  const years = Array.from({ length: to - from + 1 }, (_, i) => from + i)
  const span = years.length
  return (
    <div>
      <div className="relative" style={{ height: compact ? 26 : 46 }}>
        {tenures.map((t) => {
          const left = ((t.start_year - from) / span) * 100
          const width = ((t.end_year - t.start_year + 1) / span) * 100
          return (
            <Link key={t.team_id + t.start_year} to={`/program/${t.team_id}?season=${t.start_year}&sel=c:${t.coach_id}`}
                  className="absolute top-0 flex h-full items-center gap-1.5 overflow-hidden rounded-md px-2 text-caption font-semibold text-white hover:brightness-110"
                  style={{ left: `${left}%`, width: `calc(${width}% - 3px)`, background: teamColor(t.team_color, 'var(--t-starter)') }}
                  title={`${t.team_name} · ${TITLE_LABEL[t.title_norm]} · ${seasonLabel(t.start_year)}–${seasonLabel(t.end_year)}`}>
              {t.team_logo && <img src={t.team_logo} alt="" className="h-5 w-5 shrink-0 rounded-sm bg-white/90 p-0.5" />}
              {!compact && <span className="truncate">{t.team_name} <span className="font-normal opacity-80">· {t.title_norm}</span></span>}
            </Link>
          )
        })}
      </div>
      <div className={clsx('mt-1 grid text-micro text-ink-3 tabular')} style={{ gridTemplateColumns: `repeat(${span}, 1fr)` }}>
        {years.map((y) => <div key={y}>{seasonLabel(y)}</div>)}
      </div>
    </div>
  )
}

export function Avatar({ src, name, size = 40, ring }: { src?: string | null; name: string; size?: number; ring?: string }) {
  const [bad, setBad] = useState(false)
  const initials = name.split(/\s+/).map((p) => p[0]).slice(0, 2).join('').toUpperCase()
  return src && !bad ? (
    <img src={src} alt="" onError={() => setBad(true)} loading="lazy"
         className="shrink-0 rounded-full bg-surface-2 object-cover object-top"
         style={{ width: size, height: size, boxShadow: ring ? `0 0 0 2px var(--surface), 0 0 0 4px ${ring}` : undefined }} />
  ) : (
    <div className="flex shrink-0 items-center justify-center rounded-full bg-surface-2 font-display font-semibold text-ink-2"
         style={{ width: size, height: size, fontSize: size * 0.38, boxShadow: ring ? `0 0 0 2px var(--surface), 0 0 0 4px ${ring}` : undefined }}>
      {initials}
    </div>
  )
}
