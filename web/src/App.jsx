import { lazy, Suspense, useEffect, useState } from 'react'
import Landing from './pages/Landing.jsx'
import PanelBoundary from './components/PanelBoundary.jsx'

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

function RootFallback() {
  return (
    <main id="main" role="alert" className="mx-auto max-w-xl p-8">
      <h1 className="font-display text-2xl">The dashboard couldn't be drawn.</h1>
      <p className="mt-2 text-ink-2">Your records are safe on the server.</p>
      <a href="/app?reset=1" className="mt-4 inline-flex min-h-11 items-center rounded-[8px] border border-ink/25 px-4">Reset my demo herd</a>
    </main>
  )
}

export default function App() {
  const path = usePath()
  if (path.startsWith('/app')) {
    return (
      <PanelBoundary name="dashboard" fallback={<RootFallback />}>
        <Suspense fallback={<p className="p-8 text-ink-2">Opening the ledger…</p>}>
          <Dashboard />
        </Suspense>
      </PanelBoundary>
    )
  }
  return <Landing />
}
