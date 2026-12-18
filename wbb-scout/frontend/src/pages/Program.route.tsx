import { Layers } from 'lucide-react'
import type { PageRoute } from '../routes'
import Program from './Program'

export default { path: 'program/:teamId?', element: <Program />, label: 'Programs', icon: Layers, order: 20, group: 'teams' } satisfies PageRoute
