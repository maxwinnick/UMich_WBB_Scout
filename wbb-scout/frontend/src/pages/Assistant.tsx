import clsx from 'clsx'
import { AlertTriangle, ArrowUp, Check, ChevronDown, Loader2, MessageSquarePlus, Square, Trash2, Wrench, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { ComponentProps } from 'react'
import Markdown from 'react-markdown'
import { Link, useSearchParams } from 'react-router-dom'
import remarkGfm from 'remark-gfm'
import { PageHeader } from '../components/ui'
import { streamChat, useAssistantModels } from '../lib/api/assistant'
import type { ChatEvent } from '../lib/api/assistant'

interface ToolCall { id: string; name: string; input: Record<string, unknown>; status: 'running' | 'ok' | 'error'; ms?: number; preview?: string }
interface Msg { role: 'user' | 'assistant'; content: string; tools?: ToolCall[]; notices?: string[]; error?: string; model?: string; thinking?: boolean }
interface Chat { id: string; title: string; messages: Msg[]; updated: number }

/** What the assistant is built to do well. Each is a playbook on the server; the prompts are starting points. */
const SKILLS = [
  { title: 'Scout a player', say: 'Production, role, shot profile, comps and risks for anyone in the database.',
    prompts: ['Scout Olivia Olson: strengths, weaknesses, best comps and what to watch.',
              'Is Sarah Cisse a D1 impact player? Use her national-team and club numbers.'] },
  { title: 'Break down a team', say: 'Style, strengths, roster turnover and needs for any D1 team.',
    prompts: ['Break down Michigan this season: identity, strengths, weak spots and portal needs.',
              'Compare South Carolina and UCLA: style, ratings and what each loses.'] },
  { title: 'Evaluate a coach', say: 'Career, staff tree, the players they developed and how their teams play.',
    prompts: ['Evaluate Kim Barnes Arico: career, staff continuity and player development.',
              'Who are the most promising assistants on top-25 staffs, by the players they coached?'] },
]

const HISTORY_KEY = 'wbb-assistant-chats'
const MODEL_KEY = 'wbb-assistant-model'

const load = <T,>(k: string, fallback: T): T => {
  try { const v = localStorage.getItem(k); return v ? (JSON.parse(v) as T) : fallback } catch { return fallback }
}
const save = (k: string, v: unknown) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* private mode / full */ } }
const newChat = (): Chat => ({ id: crypto.randomUUID(), title: 'New chat', messages: [], updated: Date.now() })

/** Tool links point at the app (http://localhost:5173/players/…); route them in-app whatever port we're on. */
function MdLink({ href, children }: ComponentProps<'a'>) {
  const m = href?.match(/^https?:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?(\/.*)$/) ?? href?.match(/^(\/(?:players|teams|recruits|portal|pipelines|how-it-works)\b.*)$/)
  if (m) return <Link to={m[1]} className="font-medium text-accent-ink hover:underline">{children}</Link>
  return <a href={href} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">{children}</a>
}

const MD = {
  a: MdLink,
  table: (p: ComponentProps<'table'>) => <div className="my-3 overflow-x-auto rounded-lg border border-line"><table className="w-full text-ui tabular" {...p} /></div>,
  th: (p: ComponentProps<'th'>) => <th className="border-b border-line bg-surface-2 px-2.5 py-1.5 text-left text-caption font-medium text-ink-3" {...p} />,
  td: (p: ComponentProps<'td'>) => <td className="border-b border-line/60 px-2.5 py-1.5 align-top text-ink-2" {...p} />,
  h2: (p: ComponentProps<'h2'>) => <h3 className="mt-4 mb-1.5 text-title font-semibold text-ink" {...p} />,
  h3: (p: ComponentProps<'h3'>) => <h4 className="mt-3 mb-1 text-ui font-semibold uppercase tracking-wider text-ink-3" {...p} />,
  p: (p: ComponentProps<'p'>) => <p className="my-2 leading-relaxed" {...p} />,
  ul: (p: ComponentProps<'ul'>) => <ul className="my-2 list-disc space-y-1 pl-5" {...p} />,
  ol: (p: ComponentProps<'ol'>) => <ol className="my-2 list-decimal space-y-1 pl-5" {...p} />,
  code: (p: ComponentProps<'code'>) => <code className="rounded bg-surface-2 px-1 py-0.5 font-mono text-caption" {...p} />,
  pre: (p: ComponentProps<'pre'>) => <pre className="my-2 overflow-x-auto rounded-lg bg-surface-2 p-3 font-mono text-caption" {...p} />,
  strong: (p: ComponentProps<'strong'>) => <strong className="font-semibold text-ink" {...p} />,
}

const argSummary = (input: Record<string, unknown>) =>
  Object.entries(input).filter(([, v]) => v !== null && v !== undefined && v !== '')
    .map(([k, v]) => (k === 'query' && String(v).length > 40 ? `${k}: ${String(v).slice(0, 40)}…` : `${k}: ${String(v)}`)).join(', ')

function ToolChip({ t }: { t: ToolCall }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="max-w-full">
      <button onClick={() => setOpen((o) => !o)} title={argSummary(t.input)}
              className={clsx('inline-flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-1 text-caption transition-colors',
                t.status === 'error' ? 'border-neg/40 text-neg-ink' : 'border-line bg-surface-2 text-ink-2 hover:text-ink')}>
        {t.status === 'running' ? <Loader2 size={12} className="animate-spin text-accent-ink" />
          : t.status === 'ok' ? <Check size={12} className="text-pos-ink" /> : <X size={12} />}
        <span className="font-mono font-medium">{t.name}</span>
        <span className="truncate text-ink-3">{argSummary(t.input)}</span>
        {t.ms !== undefined && <span className="shrink-0 text-ink-3">{(t.ms / 1000).toFixed(1)}s</span>}
        <ChevronDown size={12} className={clsx('shrink-0 transition-colors', open && 'rotate-180')} />
      </button>
      {open && (
        <pre className="mt-1.5 max-h-56 overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-surface-2 p-2.5 font-mono text-micro text-ink-2">
          {JSON.stringify(t.input, null, 1)}{t.preview ? `\n\n${t.preview}${t.preview.length >= 280 ? '…' : ''}` : ''}
        </pre>
      )}
    </div>
  )
}

function Message({ m, streaming }: { m: Msg; streaming: boolean }) {
  if (m.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-accent-soft px-4 py-2.5 text-body text-ink">{m.content}</div>
      </div>
    )
  }
  const waiting = streaming && !m.content && !m.error
  return (
    <div className="text-body text-ink-2">
      {!!m.tools?.length && (
        <div className="mb-2 flex flex-wrap gap-1.5">
          <Wrench size={13} className="mt-1.5 text-ink-3" />
          {m.tools.map((t) => <ToolChip key={t.id} t={t} />)}
        </div>
      )}
      {waiting && (
        <div className="flex items-center gap-2 text-ui text-ink-3">
          <Loader2 size={14} className="animate-spin text-accent-ink" />
          {m.tools?.some((t) => t.status === 'running') ? 'Looking it up…' : m.thinking ? 'Thinking…' : 'Starting…'}
        </div>
      )}
      {m.content && <div className="min-w-0"><Markdown remarkPlugins={[remarkGfm]} components={MD}>{m.content}</Markdown></div>}
      {m.notices?.map((n) => <div key={n} className="mt-2 text-caption text-ink-3">{n}</div>)}
      {m.error && (
        <div className="mt-2 flex items-start gap-2 rounded-lg border border-neg/40 bg-surface px-3 py-2 text-ui text-ink">
          <AlertTriangle size={15} className="mt-0.5 shrink-0 text-neg-ink" /> <Markdown components={MD}>{m.error}</Markdown>
        </div>
      )}
      {m.model && !streaming && <div className="mt-1.5 text-micro text-ink-3">{m.model}</div>}
    </div>
  )
}

export default function Assistant() {
  const { data: models } = useAssistantModels()
  const [chats, setChats] = useState<Chat[]>(() => load<Chat[]>(HISTORY_KEY, []))
  const [sp, setSp] = useSearchParams()
  const asked = useRef(sp.get('q'))   // a question handed over from the Home page: opens a new chat and sends it once
  const [activeId, setActiveId] = useState<string | null>(() => (asked.current ? null : chats[0]?.id ?? null))
  const [model, setModel] = useState<string>(() => load<string>(MODEL_KEY, ''))
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const bottom = useRef<HTMLDivElement>(null)

  const chat = useMemo(() => chats.find((c) => c.id === activeId) ?? null, [chats, activeId])
  const selected = model || models?.default || 'claude-opus-5-5'

  useEffect(() => { save(HISTORY_KEY, chats.slice(0, 30)) }, [chats])
  useEffect(() => { if (model) save(MODEL_KEY, model) }, [model])
  useEffect(() => { bottom.current?.scrollIntoView({ block: 'end' }) }, [chat?.messages])

  const update = (id: string, fn: (c: Chat) => Chat) => setChats((cs) => cs.map((c) => (c.id === id ? fn(c) : c)))
  const patchLast = (id: string, fn: (m: Msg) => Msg) =>
    update(id, (c) => ({ ...c, updated: Date.now(), messages: [...c.messages.slice(0, -1), fn(c.messages[c.messages.length - 1])] }))

  useEffect(() => {
    const q = asked.current
    if (!q) return
    asked.current = null
    setSp({}, { replace: true })
    void send(q)
  // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once, for the question in the address bar
  }, [])

  async function send(text: string) {
    const q = text.trim()
    if (!q || streaming) return
    let c = chat
    if (!c) { c = newChat(); setChats((cs) => [c as Chat, ...cs]); setActiveId(c.id) }
    const id = c.id
    const history = [...c.messages, { role: 'user' as const, content: q }]
    update(id, (x) => ({
      ...x, title: x.messages.length ? x.title : q.slice(0, 60), updated: Date.now(),
      messages: [...history, { role: 'assistant', content: '', tools: [] }],
    }))
    setInput('')
    setStreaming(true)
    const ctl = new AbortController()
    abort.current = ctl
    const on = (e: ChatEvent) => {
      if (e.type === 'text') patchLast(id, (m) => ({ ...m, content: m.content + e.text }))
      else if (e.type === 'thinking') patchLast(id, (m) => ({ ...m, thinking: true }))
      else if (e.type === 'tool_start') {
        // text streamed before a tool round is a progress note; keep it, separated from what follows
        patchLast(id, (m) => ({ ...m, content: m.content && !m.content.endsWith('\n\n') ? `${m.content}\n\n` : m.content,
                                tools: [...(m.tools ?? []), { id: e.id, name: e.name, input: e.input, status: 'running' }] }))
      } else if (e.type === 'tool_end') {
        patchLast(id, (m) => ({ ...m, tools: m.tools?.map((t) => (t.id === e.id ? { ...t, status: e.ok ? 'ok' : 'error', ms: e.ms, preview: e.preview } : t)) }))
      } else if (e.type === 'notice') patchLast(id, (m) => ({ ...m, notices: [...(m.notices ?? []), e.text] }))
      else if (e.type === 'error') patchLast(id, (m) => ({ ...m, error: e.message }))
      else if (e.type === 'done') patchLast(id, (m) => ({ ...m, model: e.model }))
    }
    try {
      await streamChat({ model: selected, messages: history.map(({ role, content }) => ({ role, content })) }, on, ctl.signal)
    } catch (err) {
      if (ctl.signal.aborted) patchLast(id, (m) => ({ ...m, notices: [...(m.notices ?? []), 'Stopped.'] }))
      else patchLast(id, (m) => ({ ...m, error: (err as Error).message === 'SERVER_DOWN'
        ? 'The WBB Scout server is not answering. It may be restarting: wait a few seconds and send your question again. If it keeps failing, start WBB Scout again.'
        : `Unable to get an answer (${(err as Error).message.trim() || 'no details'}). Send your question again.` }))
    } finally {
      setStreaming(false)
      abort.current = null
    }
  }

  const removeChat = (id: string) => {
    setChats((cs) => cs.filter((c) => c.id !== id))
    if (id === activeId) setActiveId(null)
  }

  return (
    <div>
      <PageHeader eyebrow="Ask the data" title="AI Assistant">
        <div className="flex items-end gap-2">
          <label className="flex flex-col gap-1">
            <span className="text-caption font-medium text-ink-3">Model</span>
            <select value={selected} onChange={(e) => setModel(e.target.value)} disabled={streaming}
                    className="h-9 min-w-[200px] rounded-lg border border-line bg-surface px-3 text-ui text-ink focus-visible:border-accent">
              {(models?.models ?? [{ id: selected, label: selected, available: null }]).map((m) => (
                <option key={m.id} value={m.id} disabled={m.available === false}>
                  {m.label}{m.note ? ` · ${m.note}` : ''}{m.available === false ? ' (not available)' : ''}
                </option>
              ))}
            </select>
          </label>
          <button onClick={() => { setActiveId(null); setInput('') }} disabled={streaming}
                  className="flex h-9 items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-ui text-ink-2 hover:text-ink disabled:opacity-50">
            <MessageSquarePlus size={15} /> New chat
          </button>
        </div>
      </PageHeader>

      {models && !models.configured && (
        <div className="mb-4 flex items-start gap-3 rounded-xl border border-accent/40 bg-accent-soft px-4 py-3 text-ui text-ink">
          <AlertTriangle size={16} className="mt-0.5 shrink-0 text-accent-ink" />
          <div>
            <div className="font-semibold">The AI Assistant is not set up yet</div>
            Open <Link to="/settings" className="font-semibold underline">Settings</Link> and connect U-M GPT Toolkit or an Anthropic API key.
          </div>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[220px_minmax(0,1fr)]">
        <aside className="hidden lg:block">
          <div className="mb-2 text-caption font-medium text-ink-3">History</div>
          {!chats.length && <div className="text-caption text-ink-3">Your conversations are saved in this browser.</div>}
          <ul className="space-y-0.5">
            {chats.map((c) => (
              <li key={c.id} className="group flex items-center">
                <button onClick={() => !streaming && setActiveId(c.id)}
                        className={clsx('min-w-0 flex-1 truncate rounded-md px-2 py-1.5 text-left text-ui',
                          c.id === activeId ? 'bg-accent-soft text-ink' : 'text-ink-3 hover:bg-surface-2 hover:text-ink')}>
                  {c.title}
                </button>
                <button onClick={() => removeChat(c.id)} aria-label="Delete chat" disabled={streaming}
                        className="ml-1 rounded p-1 text-ink-3 opacity-0 hover:text-neg-ink group-hover:opacity-100">
                  <Trash2 size={12} />
                </button>
              </li>
            ))}
          </ul>
        </aside>

        <section className="flex min-h-[calc(100vh-220px)] flex-col card rounded-xl">
          <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5">
            {!chat?.messages.length ? (
              <div className="mx-auto max-w-3xl py-6">
                <p className="mb-6 max-w-[65ch] text-body text-ink-2">
                  Ask about players, teams, coaches, recruits or the transfer portal. Answers come from your local Synergy and ESPN
                  database, and every number links to the page it came from. The assistant searches the web only for what the
                  database cannot know, such as recent news, and labels it.
                </p>
                <div className="grid gap-4 md:grid-cols-3">
                  {SKILLS.map((k) => (
                    <div key={k.title}>
                      <h2 className="text-ui font-semibold text-ink">{k.title}</h2>
                      <p className="mb-2 mt-0.5 text-caption text-ink-3">{k.say}</p>
                      <div className="grid gap-2">
                        {k.prompts.map((q) => (
                          <button key={q} type="button" onClick={() => send(q)}
                                  className="rounded-lg border border-line bg-surface px-3 py-2.5 text-start text-ui text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink">
                            {q}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ) : chat.messages.map((m, i) => (
              <Message key={i} m={m} streaming={streaming && i === chat.messages.length - 1} />
            ))}
            <div ref={bottom} />
          </div>

          <form onSubmit={(e) => { e.preventDefault(); send(input) }} className="border-t border-line p-3">
            <div className="flex items-end gap-2 rounded-xl border border-line bg-bg px-3 py-2 focus-within:border-accent">
              <textarea value={input} onChange={(e) => setInput(e.target.value)} rows={1} placeholder="Ask a question about the data…"
                        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(input) } }}
                        className="max-h-40 min-h-[24px] flex-1 resize-none bg-transparent py-1 text-body text-ink bare-input placeholder:text-ink-3"
                        style={{ height: `${Math.min(160, 24 * Math.max(1, input.split('\n').length))}px` }} />
              {streaming ? (
                <button type="button" onClick={() => abort.current?.abort()} aria-label="Stop"
                        className="flex h-8 w-8 items-center justify-center rounded-lg bg-surface-2 text-ink hover:bg-line"><Square size={14} /></button>
              ) : (
                <button type="submit" disabled={!input.trim()} aria-label="Send"
                        className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-white disabled:opacity-40"><ArrowUp size={16} /></button>
              )}
            </div>
            <div className="mt-1.5 px-1 text-micro text-ink-3">Enter to send · Shift+Enter for a new line · AI answers can be wrong — check the linked pages.</div>
          </form>
        </section>
      </div>
    </div>
  )
}
