import { SlidersHorizontal } from 'lucide-react'
import type { PageRoute } from '../routes'
import Calibration from './Calibration'

export default { path: 'calibration', element: <Calibration />, label: 'Calibration', icon: SlidersHorizontal, order: 20, group: 'insights', adminOnly: true } satisfies PageRoute
