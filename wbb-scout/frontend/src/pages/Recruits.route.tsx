import { Users } from 'lucide-react'
import type { PageRoute } from '../routes'
import Recruits from './Recruits'

export default { path: 'recruits', element: <Recruits />, label: 'Recruit board', icon: Users, order: 10, group: 'scout' } satisfies PageRoute
