import { ShieldCheck } from 'lucide-react'
import type { PageRoute } from '../routes'
import DataQuality from './DataQuality'

export default { path: 'data-quality', element: <DataQuality />, label: 'Data quality', icon: ShieldCheck, order: 20, group: 'admin', adminOnly: true } satisfies PageRoute
