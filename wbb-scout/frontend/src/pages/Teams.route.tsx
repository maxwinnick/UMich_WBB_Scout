import { Shield } from 'lucide-react'
import type { PageRoute } from '../routes'
import Teams from './Teams'

export default { path: 'teams', element: <Teams />, label: 'Teams', icon: Shield, order: 10, group: 'teams' } satisfies PageRoute
