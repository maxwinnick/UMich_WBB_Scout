/** One place for every metric's plain-English explanation (InfoTip + the "How it works" page). */
import coreTerms from '../../../backend/app/glossary.json'

export interface Term { title: string; short: string; long?: string; formula?: string; source?: string; group: string }

// Core terms live in backend/app/glossary.json so the AI Assistant / MCP explain_metric tool uses the same text.
const CORE = coreTerms as Record<string, Term>

const extra = import.meta.glob<{ default: Record<string, Term> }>('./glossary/*.ts', { eager: true })

/** Core terms + every src/lib/glossary/<area>.ts (each default-exports Record<string, Term>). */
export const GLOSSARY: Record<string, Term> = Object.assign({}, CORE, ...Object.values(extra).map((m) => m.default))

export const GROUPS = ['Outcomes', 'Recruiting', 'Players', 'Efficiency', 'Court', 'Teams', 'Pipelines', 'Model']
