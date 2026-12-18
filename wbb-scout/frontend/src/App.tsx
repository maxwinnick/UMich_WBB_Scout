import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { ROUTES } from './routes'

const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000, refetchOnWindowFocus: false } } })

export default function App() {
  return (
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            {ROUTES.map((r) => r.path === ''
              ? <Route key="index" index element={r.element} />
              : <Route key={r.path} path={r.path} element={r.element} />)}
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
