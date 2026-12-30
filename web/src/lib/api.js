async function j(path, opts) {
  const r = await fetch(path, { headers: { Accept: 'application/json' }, ...opts })
  if (!r.ok) throw new Error(`${path} ${r.status}`)
  return r.json()
}
let sessionPromise = null
/** This browser's own demo herd (HttpOnly cookie set by the server). Memoised: one request per page load. */
export function ensureSession(fetchImpl = fetch) {
  if (!sessionPromise) {
    sessionPromise = fetchImpl('/api/session', { headers: { Accept: 'application/json' }, credentials: 'same-origin' })
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null)
  }
  return sessionPromise
}

export const api = {
  session: () => ensureSession(),
  state: () => j('/api/state'),
  register: () => j('/api/register'),
  brief: () => j('/api/brief'),
  hero: () => j('/api/hero-call'),
  medicines: () => j('/api/medicines'),
  preflight: () => j('/api/preflight'),
  call: (id) => j(`/api/calls/${id}`),
  reset: () => j('/api/demo/reset', { method: 'POST' }),
}
export const AUDIT_PACK_URL = '/api/audit-pack.pdf'
export const REPO_URL = 'https://github.com/dataanalystram/herdcall'
