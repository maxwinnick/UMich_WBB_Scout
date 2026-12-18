import { Sparkles } from 'lucide-react'
import type { PageRoute } from '../routes'
import Assistant from './Assistant'

export default { path: 'assistant', element: <Assistant />, label: 'Assistant', icon: Sparkles, order: 20, group: 'main' } satisfies PageRoute
