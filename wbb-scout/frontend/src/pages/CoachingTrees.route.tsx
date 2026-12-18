import { Network } from 'lucide-react'
import type { PageRoute } from '../routes'
import CoachingTrees from './CoachingTrees'

export default { path: 'coaches', element: <CoachingTrees />, label: 'Coaches', icon: Network, order: 30, group: 'teams' } satisfies PageRoute
