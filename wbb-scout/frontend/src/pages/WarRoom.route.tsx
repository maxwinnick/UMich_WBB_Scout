import { Navigate, useParams } from 'react-router-dom'
import type { PageRoute } from '../routes'

function ToProgram() {
  const { teamId } = useParams()
  return <Navigate replace to={teamId ? `/program/${teamId}?mode=plan` : '/program'} />
}

export default { path: 'war-room/:teamId?', element: <ToProgram /> } satisfies PageRoute
