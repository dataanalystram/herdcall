import { lazy, Suspense, useEffect, useState } from 'react'
import Landing from './pages/Landing.jsx'

const Dashboard = lazy(() => import('./pages/Dashboard.jsx'))

function usePath() {
  const [path, setPath] = useState(window.location.pathname)
  useEffect(() => {
    const on = () => setPath(window.location.pathname)
    window.addEventListener('popstate', on)
    return () => window.removeEventListener('popstate', on)
  }, [])
  return path
}

export default function App() {
  const path = usePath()
  if (path.startsWith('/app')) {
    return (
      <Suspense fallback={<p className="p-8 text-ink-2">Opening the ledger…</p>}>
        <Dashboard />
      </Suspense>
    )
  }
  return <Landing />
}
