import { Globe } from 'lucide-react'
import type { PageRoute } from '../routes'
import International from './International'

export default { path: 'international', element: <International />, label: 'International', icon: Globe, order: 30, group: 'scout' } satisfies PageRoute
