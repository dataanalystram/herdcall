import { useEffect, useState } from 'react'
import { PhoneIncoming } from 'lucide-react'
import { api } from '../lib/api.js'

/** Judges' outbound trigger: HerdCall rings the number given. Shown only when the deployment has a live Twilio line. */
export default function CallMe({ tone = 'paper' }) {
  const [pre, setPre] = useState(null)
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    api.preflight().then(setPre).catch(() => setPre(null))
  }, [])
  if (!pre) return null
  if (!pre.call_me) {
    return (
      <p className="text-sm text-ink-2">
        {pre.phone_number ? <>Or ring the real line: <a className="tnum font-semibold underline underline-offset-4" href={`tel:${pre.phone_number}`}>{pre.phone_number}</a></> : 'The real phone number is published with the submission; the browser call above runs the same code.'}
      </p>
    )
  }
  const ring = async (mode) => {
    setBusy(true)
    setMsg('')
    try {
      const r = await fetch('/api/call-me', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ phone, mode, passcode: code }) })
      const j = await r.json().catch(() => ({}))
      setMsg(r.ok ? 'Ringing your phone now. Answer it.' : j.detail || j.message || 'Could not place the call.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className={`rounded-[6px] border border-line p-4 ${tone === 'paper' ? 'bg-paper' : 'bg-paper-2'}`} onSubmit={(e) => { e.preventDefault(); ring('brief') }}>
      <label htmlFor="callme" className="flex items-center gap-2 font-semibold"><PhoneIncoming size={18} className="text-grass" aria-hidden /> Have HerdCall ring your phone</label>
      <p className="mt-1 text-sm text-ink-2">Irish, UK or US/Canadian number in international format, plus the judges' passcode from the testing instructions. HerdCall uses the number for this one call and does not save it (Twilio's call log keeps it, as for any call). It rings into your own demo herd.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <label htmlFor="callme-code" className="sr-only">Judges' passcode</label>
        <input id="callme-code" type="text" autoComplete="off" placeholder="Passcode" value={code} onChange={(e) => setCode(e.target.value)} className="min-h-11 w-32 rounded-[8px] border border-ink/25 bg-paper px-3" />
        <input id="callme" type="tel" inputMode="tel" autoComplete="tel" placeholder="+353 87 123 4567" value={phone} onChange={(e) => setPhone(e.target.value)} className="tnum min-h-11 min-w-0 flex-1 rounded-[8px] border border-ink/25 bg-paper px-3" />
        <button type="submit" disabled={busy || !phone.trim() || !code.trim()} className="min-h-11 rounded-[8px] bg-grass px-4 font-semibold text-paper disabled:opacity-50">Ring me with the 7 am call</button>
        <button type="button" onClick={() => ring('log')} disabled={busy || !phone.trim() || !code.trim()} className="min-h-11 rounded-[8px] border border-ink/25 px-4 disabled:opacity-50">Ring me to log a treatment</button>
      </div>
      {msg && <p className="mt-2 text-sm" role="status">{msg}</p>}
    </form>
  )
}
