async function j(path, opts) {
  const r = await fetch(path, { headers: { Accept: 'application/json' }, ...opts })
  if (!r.ok) throw new Error(`${path} ${r.status}`)
  return r.json()
}
export const api = {
  state: () => j('/api/state'),
  register: () => j('/api/register'),
  brief: () => j('/api/brief'),
  medicines: () => j('/api/medicines'),
  preflight: () => j('/api/preflight'),
  call: (id) => j(`/api/calls/${id}`),
  reset: () => j('/api/demo/reset', { method: 'POST' }),
}
export const AUDIT_PACK_URL = '/api/audit-pack.pdf'
export const REPO_URL = 'https://github.com/dataanalystram/herdcall'
