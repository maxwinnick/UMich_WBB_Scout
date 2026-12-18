import { useQuery } from '@tanstack/react-query'

export interface AssistantModel { id: string; label: string; note?: string; available: boolean | null }
export interface ModelsResp { configured: boolean; default: string; models: AssistantModel[]; error: string | null }

export type ChatEvent =
  | { type: 'text'; text: string }
  | { type: 'thinking' }
  | { type: 'tool_start'; id: string; name: string; input: Record<string, unknown> }
  | { type: 'tool_end'; id: string; name: string; ok: boolean; ms: number; preview: string }
  | { type: 'notice'; text: string }
  | { type: 'error'; message: string }
  | { type: 'done'; model: string; iterations: number; usage: { input: number; output: number; cache_read: number; cache_write: number } }

export const useAssistantModels = () =>
  useQuery({
    queryKey: ['assistant-models'],
    queryFn: async (): Promise<ModelsResp> => {
      const r = await fetch('/api/assistant/models')
      if (!r.ok) throw new Error(`${r.status} /api/assistant/models`)
      return r.json()
    },
    staleTime: 600_000,
  })

/** POST /api/assistant/chat and call onEvent for each server-sent event until the stream ends. */
export async function streamChat(
  body: { messages: { role: 'user' | 'assistant'; content: string }[]; model: string },
  onEvent: (e: ChatEvent) => void,
  signal: AbortSignal,
) {
  // The app's server restarts whenever data or code is reloaded, and is unreachable for a few seconds while it does.
  // Nothing has been sent to the model at that point, so it is safe to wait and try again before giving up.
  let r: Response | null = null
  for (let attempt = 0; attempt < 4 && !r; attempt++) {
    if (attempt) await new Promise((ok) => setTimeout(ok, 2500))
    try {
      const res = await fetch('/api/assistant/chat', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
      })
      if (![502, 503, 504].includes(res.status)) r = res
    } catch (e) {
      if (signal.aborted) throw e
    }
  }
  if (!r) throw new Error('SERVER_DOWN')
  if (!r.ok || !r.body) throw new Error(`${r.status} ${await r.text().catch(() => '')}`)
  const reader = r.body.getReader()
  const dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    let i
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, i)
      buf = buf.slice(i + 2)
      const data = chunk.split('\n').filter((l) => l.startsWith('data: ')).map((l) => l.slice(6)).join('\n')
      if (data) onEvent(JSON.parse(data) as ChatEvent)
    }
  }
}
