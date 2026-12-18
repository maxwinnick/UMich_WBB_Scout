import type { PageRoute } from '../routes'
import Team from './Team'

export default { path: 'teams/:id', element: <Team /> } satisfies PageRoute
