import type { PageRoute } from '../routes'
import Player from './Player'

export default { path: 'players/:id', element: <Player /> } satisfies PageRoute
