import { Settings as Icon } from 'lucide-react'
import type { PageRoute } from '../routes'
import Settings from './Settings'

export default { path: 'settings', element: <Settings />, label: 'Settings', icon: Icon, order: 50, group: 'admin' } satisfies PageRoute
