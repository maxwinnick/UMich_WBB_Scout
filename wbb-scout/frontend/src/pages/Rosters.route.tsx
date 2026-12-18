import { ClipboardList } from 'lucide-react'
import type { PageRoute } from '../routes'
import Rosters from './Rosters'

export default { path: 'rosters', element: <Rosters />, label: 'Official rosters', icon: ClipboardList, order: 40, group: 'admin', adminOnly: true } satisfies PageRoute
