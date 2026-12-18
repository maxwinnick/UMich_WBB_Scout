import { MapPin } from 'lucide-react'
import type { PageRoute } from '../routes'
import Pipelines from './Pipelines'

export default { path: 'pipelines', element: <Pipelines />, label: 'Pipelines', icon: MapPin, order: 40, group: 'scout' } satisfies PageRoute
