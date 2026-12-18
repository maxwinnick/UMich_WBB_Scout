import { ArrowLeftRight } from 'lucide-react'
import type { PageRoute } from '../routes'
import Portal from './Portal'

export default { path: 'portal', element: <Portal />, label: 'Transfer portal', icon: ArrowLeftRight, order: 20, group: 'scout' } satisfies PageRoute
