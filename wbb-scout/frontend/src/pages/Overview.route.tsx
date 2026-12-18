import { LayoutDashboard } from 'lucide-react'
import type { PageRoute } from '../routes'
import Overview from './Overview'

export default { path: 'insights', element: <Overview />, label: 'Ranking insights', icon: LayoutDashboard, order: 10, group: 'insights' } satisfies PageRoute
