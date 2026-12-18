import { Database } from 'lucide-react'
import type { PageRoute } from '../routes'
import Sources from './Sources'

export default { path: 'sources', element: <Sources />, label: 'Data sources', icon: Database, order: 30, group: 'admin', adminOnly: true } satisfies PageRoute
