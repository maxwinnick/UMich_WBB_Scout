import { House } from 'lucide-react'
import type { PageRoute } from '../routes'
import Home from './Home'

export default { path: '', element: <Home />, label: 'Home', icon: House, order: 10, group: 'main' } satisfies PageRoute
