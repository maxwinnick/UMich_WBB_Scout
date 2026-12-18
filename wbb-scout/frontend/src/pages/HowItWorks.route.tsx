import { BookOpen } from 'lucide-react'
import type { PageRoute } from '../routes'
import HowItWorks from './HowItWorks'

export default { path: 'how-it-works', element: <HowItWorks />, label: 'How it works', icon: BookOpen, order: 10, group: 'admin' } satisfies PageRoute
