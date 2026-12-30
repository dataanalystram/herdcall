import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'
import App from './App.jsx'
import { ensureSession } from './lib/api.js'

const render = () =>
  createRoot(document.getElementById('root')).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )

// One request first, so this browser gets its own demo herd cookie before the dashboard, the live
// event stream and the simulator socket open in parallel (parallel first requests would each make a herd).
ensureSession().finally(render)
