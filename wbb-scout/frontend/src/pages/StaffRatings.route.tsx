import { ClipboardCheck } from 'lucide-react'
import type { PageRoute } from '../routes'
import StaffRatings from './StaffRatings'

export default { path: 'staff-ratings', element: <StaffRatings />, label: 'Staff ratings', icon: ClipboardCheck, order: 15, group: 'insights' } satisfies PageRoute
