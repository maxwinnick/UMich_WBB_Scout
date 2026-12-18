import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, CircleDashed } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { Card, PageHeader } from '../components/ui'

interface SettingsState {
  settings_file: string
  synergy: { configured: boolean }
  ai: { provider: 'anthropic' | 'gateway'; anthropic_key_set: boolean; gateway_key_set: boolean; base_url: string; model: string }
  assistant_can_change_data: boolean
}
interface SaveResult extends SettingsState { message: string; saved?: boolean; models?: string[] }

async function post(path: string, body: unknown): Promise<SaveResult> {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Could not save (${r.status}). Check the fields and try again.`)
  return data
}

const INPUT = 'w-full rounded-lg border border-line bg-surface px-3 py-2 text-ui text-ink focus-visible:border-accent'
const BUTTON = 'rounded-lg bg-accent px-4 py-2 text-ui font-semibold text-white disabled:opacity-50'

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block text-ui">
      <span className="mb-1 block font-medium text-ink">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-caption text-ink-3">{hint}</span>}
    </label>
  )
}

function Status({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <div className="mb-4 flex items-center gap-2 text-ui text-ink-2">
      {ok ? <CheckCircle2 size={16} className="text-pos-ink" /> : <CircleDashed size={16} className="text-ink-3" />}
      {children}
    </div>
  )
}

function Result({ error, message }: { error?: string; message?: string }) {
  if (!error && !message) return null
  return (
    <div role="status" className={`mt-3 flex items-start gap-2 rounded-lg border px-3 py-2 text-ui ${error ? 'border-neg/40 text-neg-ink' : 'border-line text-ink-2'}`}>
      {error ? <AlertTriangle size={15} className="mt-0.5 shrink-0" /> : <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-pos-ink" />}
      <span>{error ?? message}</span>
    </div>
  )
}

/** Runs a save, tracks busy / error / message, and refreshes everything that depends on settings. */
function useSave() {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const [message, setMessage] = useState<string>()
  const run = async (fn: () => Promise<SaveResult>) => {
    setBusy(true); setError(undefined); setMessage(undefined)
    try {
      const r = await fn()
      setMessage(r.message)
      await Promise.all(['settings', 'status', 'assistant-models'].map((k) => qc.invalidateQueries({ queryKey: [k] })))
      return r
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, message, run }
}

function SynergyCard({ s }: { s: SettingsState }) {
  const [id, setId] = useState('')
  const [secret, setSecret] = useState('')
  const save = useSave()
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const r = await save.run(() => post('/api/settings/synergy', { client_id: id, client_secret: secret }))
    if (r) { setId(''); setSecret('') }
  }
  return (
    <Card title="Synergy sign-in" subtitle="Your program's Synergy External Basketball API credentials. You sign in once on this computer.">
      <Status ok={s.synergy.configured}>{s.synergy.configured ? 'Signed in. Enter new credentials below only to replace them.' : 'Not signed in yet.'}</Status>
      <form onSubmit={submit} className="grid max-w-xl gap-3">
        <Field label="Client ID"><input className={INPUT} value={id} onChange={(e) => setId(e.target.value)} autoComplete="off" spellCheck={false} required /></Field>
        <Field label="Client secret" hint="Ask your video coordinator or whoever manages the Synergy account. The secret is stored on this computer only and is never shown again.">
          <input className={INPUT} type="password" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" required />
        </Field>
        <div><button className={BUTTON} disabled={save.busy || !id || !secret}>{save.busy ? 'Checking with Synergy…' : 'Test and save'}</button></div>
      </form>
      <Result error={save.error} message={save.message} />
    </Card>
  )
}

function AICard({ s }: { s: SettingsState }) {
  const [provider, setProvider] = useState(s.ai.provider)
  const [key, setKey] = useState('')
  const [baseUrl, setBaseUrl] = useState(s.ai.base_url)
  const [model, setModel] = useState(s.ai.provider === 'gateway' ? s.ai.model : '')
  const [models, setModels] = useState<string[]>([])
  const save = useSave()
  const gateway = provider === 'gateway'
  const keySet = gateway ? s.ai.gateway_key_set : s.ai.anthropic_key_set
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const r = await save.run(() => post('/api/settings/ai', { provider, api_key: key, base_url: gateway ? baseUrl : '', model: gateway ? model : '' }))
    if (r) { setKey(''); if (r.models) setModels(r.models); if (gateway && r.saved) setModel(r.ai.model) }
  }
  return (
    <Card title="AI Assistant" subtitle="Optional. Choose who answers questions on the AI Assistant page.">
      <Status ok={s.ai.provider === provider && keySet}>
        {s.ai.provider === 'gateway' ? `Using U-M GPT Toolkit (${s.ai.model || 'no model chosen'}).` : s.ai.anthropic_key_set ? 'Using Anthropic directly.' : 'Not set up yet.'}
      </Status>
      <form onSubmit={submit} className="grid max-w-xl gap-3">
        <Field label="Provider">
          <select className={INPUT} value={provider} onChange={(e) => setProvider(e.target.value as 'anthropic' | 'gateway')}>
            <option value="gateway">U-M GPT Toolkit (or another OpenAI-compatible gateway)</option>
            <option value="anthropic">Anthropic API key</option>
          </select>
        </Field>
        {gateway && (
          <Field label="Gateway base URL" hint="Shown on your U-M GPT Toolkit key page, next to the API key.">
            <input className={INPUT} value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://…" autoComplete="off" spellCheck={false} required />
          </Field>
        )}
        <Field label="API key" hint={keySet ? 'A key is saved. Leave this empty to keep it.' : gateway ? 'From your U-M GPT Toolkit key page.' : 'From console.anthropic.com.'}>
          <input className={INPUT} type="password" value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" required={!keySet} />
        </Field>
        {gateway && (
          <Field label="Model" hint="Leave on automatic to use Claude Sonnet when your key has it. The model is tested for tool calling before it is saved.">
            <select className={INPUT} value={model} onChange={(e) => setModel(e.target.value)}>
              <option value="">Automatic</option>
              {[...new Set([model, ...models].filter(Boolean))].map((m) => <option key={m} value={m}>{m}</option>)}
            </select>
          </Field>
        )}
        <div><button className={BUTTON} disabled={save.busy}>{save.busy ? 'Testing…' : 'Test and save'}</button></div>
      </form>
      <Result error={save.error} message={save.message} />
      <p className="mt-4 max-w-xl text-caption text-ink-3">
        When you ask the assistant something, your question and the data needed to answer it (including licensed Synergy
        figures) are sent to the provider you choose here. Check that your program is allowed to send that data there. The
        assistant can read your data but cannot change it{s.assistant_can_change_data ? ' (changes are switched on in the settings file)' : ''}.
      </p>
    </Card>
  )
}

interface Choice { name: string; label: string; what: string }
interface LoadState {
  running: boolean; log: string[]; started: boolean; synergy_configured: boolean
  prefs: { datasets: string[]; optional: string[]; auto_days: number; last_update: string | null; last_scope: string | null }
  basic: Choice[]; choices: Choice[]
  api: { checked_at: string | null; latest_change: { added: string[]; removed: string[]; checked_at: string } | null }
}
interface UpdateState { current: string; latest: string | null; available: boolean; notes: string; repo: string; can_install: boolean; note: string }
const getJson = async <T,>(url: string, init?: RequestInit): Promise<T> => {
  const r = await fetch(url, init)
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `Request failed (${r.status}). Check that WBB Scout is still running.`)
  return r.json()
}
const send = (method: string, body: unknown): RequestInit => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
const when = (iso: string | null) => (iso ? new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }).format(new Date(iso)) : null)
const BTN = 'press h-9 rounded-md border border-line bg-surface px-3.5 text-ui font-medium text-ink hover:bg-surface-2 disabled:opacity-50'

/** Choose what to keep on this computer, download it, and keep it current. Everything downloaded stays on disk:
 *  later runs only fetch what is new. */
function DataLoadCard({ signedIn }: { signedIn: boolean }) {
  const qc = useQueryClient()
  const { data } = useQuery({ queryKey: ['settings-load'], queryFn: () => getJson<LoadState>('/api/settings/load'),
    refetchInterval: (q) => (q.state.data?.running ? 4000 : false) })
  const set = (d: LoadState) => qc.setQueryData(['settings-load'], d)
  const start = useMutation({ mutationFn: (scope: 'full' | 'quick' | 'update') => getJson<LoadState>('/api/settings/load', send('POST', { scope })), onSuccess: set })
  const prefs = useMutation({ mutationFn: (p: { datasets?: string[]; auto_days?: number }) => getJson<LoadState>('/api/settings/load/prefs', send('PUT', p)), onSuccess: set })
  const running = data?.running ?? false
  const busy = running || start.isPending
  const chosen = data?.prefs?.optional ?? []
  const toggle = (name: string) => prefs.mutate({ datasets: chosen.includes(name) ? chosen.filter((n) => n !== name) : [...chosen, name] })
  const change = data?.api.latest_change

  return (
    <Card title="Your data" subtitle="Choose what to keep on this computer. Whatever you download stays here, so later updates only fetch what is new.">
      {!signedIn || !data?.prefs ? <p className="text-ui text-ink-3">{signedIn ? 'Loading…' : 'Sign in to Synergy above first.'}</p> : (
        <>
          <fieldset>
            <legend className="mb-2 text-caption font-medium text-ink-3">Basic (always included)</legend>
            <ul className="grid gap-1.5">
              {data.basic.map((c) => (
                <li key={c.name} className="flex items-start gap-2.5 text-ui">
                  <input type="checkbox" checked disabled aria-label={`${c.label}, always included`} className="mt-1 accent-[var(--accent)]" />
                  <span><span className="font-medium text-ink">{c.label}</span> <span className="text-ink-3">· {c.what}</span></span>
                </li>
              ))}
            </ul>
          </fieldset>
          <fieldset className="mt-4">
            <legend className="mb-2 text-caption font-medium text-ink-3">Additional</legend>
            <ul className="grid gap-1.5">
              {data.choices.map((c) => (
                <li key={c.name}>
                  <label className="flex items-start gap-2.5 text-ui">
                    <input type="checkbox" checked={chosen.includes(c.name)} disabled={busy || prefs.isPending} onChange={() => toggle(c.name)}
                           className="mt-1 accent-[var(--accent)]" />
                    <span><span className="font-medium text-ink">{c.label}</span> <span className="text-ink-3">· {c.what}</span></span>
                  </label>
                </li>
              ))}
            </ul>
          </fieldset>

          <div className="mt-5 flex flex-wrap items-center gap-2">
            <button type="button" disabled={busy} onClick={() => start.mutate('full')}
                    className="press h-9 rounded-md bg-ink px-3.5 text-ui font-medium text-surface disabled:opacity-50">
              {running ? 'Downloading…' : 'Download every season'}
            </button>
            <button type="button" disabled={busy} onClick={() => start.mutate('quick')} className={BTN}>This season and last</button>
            <button type="button" disabled={busy || !data.prefs.last_update} onClick={() => start.mutate('update')} className={BTN}>Check for new data now</button>
          </div>
          <p className="mt-2 max-w-[72ch] text-caption text-ink-3">
            Every season takes several hours the first time because Synergy slows heavy use; this season and last takes one to two.
            Both can be stopped and continued. Checking for new data re-reads only the current season and anything with new games,
            and leaves finished seasons untouched.
          </p>

          <label className="mt-4 flex items-center gap-2.5 text-ui text-ink">
            <input type="checkbox" checked={data.prefs.auto_days > 0} disabled={prefs.isPending}
                   onChange={(e) => prefs.mutate({ auto_days: e.target.checked ? 7 : 0 })} className="accent-[var(--accent)]" />
            Check for new data every week while WBB Scout is open
          </label>
          <div role="status" className="mt-2 text-caption text-ink-3">
            {running ? 'Download in progress.' : data.prefs.last_update ? `Last download started ${when(data.prefs.last_update)}.` : 'Nothing downloaded from here yet.'}
            {data.api.checked_at && <> Synergy’s API was last checked for new fields {when(data.api.checked_at)}{change ? '.' : ': nothing new since the first check.'}</>}
          </div>
          {change && (change.added.length > 0 || change.removed.length > 0) && (
            <details className="mt-2 text-caption text-ink-2">
              <summary className="font-medium text-ink">Synergy added {change.added.length} and removed {change.removed.length} API fields on {when(change.checked_at)}</summary>
              <ul className="mt-1 grid gap-0.5 font-mono text-micro">
                {change.added.slice(0, 40).map((x) => <li key={x}>+ {x}</li>)}
                {change.removed.slice(0, 20).map((x) => <li key={x}>− {x}</li>)}
              </ul>
            </details>
          )}
          {(start.isError || prefs.isError) && <div role="alert" className="mt-2 text-ui text-neg-ink">{((start.error ?? prefs.error) as Error).message}</div>}
          {data.log.length > 0 && (
            <pre aria-label="Download progress" tabIndex={0}
                 className="scroll-x mt-3 max-h-56 overflow-y-auto rounded-lg bg-surface-2 p-3 font-mono text-micro leading-relaxed text-ink-2">{data.log.join('\n')}</pre>
          )}
        </>
      )}
    </Card>
  )
}

/** Staff copies update themselves from the releases the admin publishes. */
function UpdateCard() {
  const { data, isLoading } = useQuery({ queryKey: ['settings-update'], queryFn: () => getJson<UpdateState>('/api/settings/update'), staleTime: 300_000 })
  const install = useMutation({ mutationFn: () => getJson<{ installed: string }>('/api/settings/update', { method: 'POST' }),
    onSuccess: () => { setTimeout(() => window.location.reload(), 12_000) } })
  return (
    <Card title="App updates" subtitle="New versions are published by your program’s WBB Scout admin. Updating keeps your data and sign-ins.">
      {isLoading || !data ? <p className="text-ui text-ink-3">Checking…</p> : (
        <>
          <p className="text-ui text-ink">
            This copy is version <b className="font-semibold">{data.current}</b>.{' '}
            {data.available ? <>Version <b className="font-semibold">{data.latest}</b> is ready.</> : data.latest ? 'It is up to date.' : ''}
          </p>
          {data.note && <p className="mt-1 text-caption text-ink-3">{data.note}</p>}
          {data.available && data.notes && <pre className="mt-3 max-h-40 overflow-y-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-3 font-sans text-caption text-ink-2">{data.notes}</pre>}
          {data.available && data.can_install && (
            <button type="button" disabled={install.isPending || install.isSuccess} onClick={() => install.mutate()}
                    className="press mt-3 h-9 rounded-md bg-ink px-3.5 text-ui font-medium text-surface disabled:opacity-50">
              {install.isSuccess ? 'Restarting…' : install.isPending ? 'Updating…' : `Update to ${data.latest}`}
            </button>
          )}
          {install.isSuccess && <div role="status" className="mt-2 text-ui text-ink-2">Updated. WBB Scout is restarting and this page will reload in a few seconds.</div>}
          {install.isError && <div role="alert" className="mt-2 text-ui text-neg-ink">{(install.error as Error).message}</div>}
        </>
      )}
    </Card>
  )
}

export default function Settings() {
  const { data, error } = useQuery({
    queryKey: ['settings'],
    queryFn: async () => { const r = await fetch('/api/settings'); if (!r.ok) throw new Error(`${r.status}`); return (await r.json()) as SettingsState },
  })
  return (
    <>
      <PageHeader eyebrow="Setup" title="Settings" />
      {error && <Card><div className="text-ui text-neg-ink">Settings could not be loaded. They can only be opened on the computer running WBB Scout.</div></Card>}
      {data && (
        <div className="grid gap-6">
          <SynergyCard s={data} />
          <DataLoadCard signedIn={data.synergy.configured} />
          <AICard key={data.ai.provider + data.ai.base_url} s={data} />
          <UpdateCard />
          <p className="text-caption text-ink-3">Saved in <code className="font-mono">{data.settings_file}</code> on this computer. Never share that file.</p>
        </div>
      )}
    </>
  )
}
