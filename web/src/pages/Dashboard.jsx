import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { FileText, RotateCcw, AlarmClock, Radio, ListChecks, CalendarRange, PhoneCall, MessageSquareText, Activity, ArrowLeft } from 'lucide-react'
import Phone from '../components/Phone.jsx'
import CallMe from '../components/CallMe.jsx'
import EarTag from '../components/EarTag.jsx'
import PanelBoundary from '../components/PanelBoundary.jsx'
import { api, AUDIT_PACK_URL } from '../lib/api.js'
import { liveReducer, initialLive, percentile, toolLine } from '../lib/live.js'
import { day, dayTime, clock, countdown, daysUntil } from '../lib/time.js'
import { inkIn } from '../lib/motion.js'

const TONE = { rust: 'text-rust', hay: 'text-hay', ink: 'text-ink-2', grass: 'text-grass' }
const KIND_LABEL = { tag: 'Tag', register: 'Register', milk_clear: 'Milk label date', meat_clear: 'Meat clear' }

function Panel({ id, icon: Icon, title, action, children }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-4 rounded-[6px] border border-line bg-paper">
      <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
        <h2 id={`${id}-h`} className="flex items-center gap-2 font-semibold">
          <Icon size={18} className="text-grass" aria-hidden /> {title}
        </h2>
        {action}
      </div>
      <div className="p-4">{children}</div>
    </section>
  )
}

function useLive(onChange) {
  const [live, dispatch] = useReducer(liveReducer, initialLive)
  const [connected, setConnected] = useState(false)
  useEffect(() => {
    const es = new EventSource('/api/events')
    es.onopen = () => setConnected(true)
    es.onerror = () => setConnected(false)
    es.onmessage = (m) => {
      try {
        const ev = JSON.parse(m.data)
        dispatch(ev)
        if (['record', 'voided', 'reset', 'brief', 'call_ended', 'call_started', 'sms'].includes(ev.type)) onChange(ev)
      } catch {
        /* ignore keep-alives */
      }
    }
    return () => es.close()
  }, [onChange])
  return { live, connected }
}

export const BRIEF_STATUS = {
  placed: 'rang',
  dry_run: 'built (phone line not live)',
  nothing_due: 'nothing due, no call',
  skipped: 'missed (server asleep), not rung late',
  failed: 'failed to ring',
}

function Today({ state, brief }) {
  const due = state?.due ?? []
  return (
    <Panel id="today" icon={AlarmClock} title="Today">
      <div className="grid gap-5 md:grid-cols-2">
        <div>
          <p className="text-sm text-ink-2">
            7 am call {brief?.next_at && <>· next rings <span className="tnum font-medium text-ink">{dayTime(brief.next_at)}</span></>}
            {brief?.snoozed_until && <> · <span className="font-medium text-ink">snoozed until {dayTime(brief.snoozed_until)}</span></>}
            {brief?.last && <> · last: {BRIEF_STATUS[brief.last.status] || brief.last.status.replace('_', ' ')}</>}
          </p>
          <blockquote className="mt-2 border-l-2 border-grass pl-3 leading-relaxed">
            {brief ? brief.script || 'Nothing due, so no call.' : '…'}
          </blockquote>
          <p className="mt-2 text-xs text-ink-2">Built from the records below each morning. Try it with “Get this morning's 7 am call” on the phone.</p>
        </div>
        <div>
          <p className="text-sm text-ink-2">Deadlines, next 14 days</p>
          <ul className="mt-2 divide-y divide-line">
            {due.length === 0 && <li className="py-2 text-ink-2">Nothing due.</li>}
            {due.map((d, i) => {
              const c = countdown(d.due)
              return (
                <li key={`${d.kind}-${d.animal_id}-${i}`} className="flex items-baseline justify-between gap-3 py-2">
                  <span>
                    <span className="font-medium">{KIND_LABEL[d.kind] || d.kind}</span> · {d.label}
                    <span className="block text-xs text-ink-2">{d.detail}</span>
                  </span>
                  <span className={`tnum shrink-0 text-right text-sm font-semibold ${TONE[c.tone]}`}>
                    {c.text}
                    <span className="block text-xs font-normal text-ink-2">{day(d.due)}</span>
                  </span>
                </li>
              )
            })}
          </ul>
        </div>
      </div>
    </Panel>
  )
}

function LiveCall({ live, connected }) {
  const [tab, setTab] = useState('transcript')
  const box = useRef(null)
  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight })
  }, [live.turns, live.wire, tab])
  const turnMs = live.latency.map((l) => l.turn)
  const max = Math.max(50, ...turnMs.filter(Boolean))
  return (
    <Panel
      id="live"
      icon={Radio}
      title="Live call"
      action={
        <span className="flex items-center gap-2 text-xs text-ink-2" role="status">
          <span aria-hidden className={`h-2 w-2 rounded-full ${connected ? 'bg-grass' : 'bg-line'}`} />
          {connected ? (live.status === 'live' ? `${live.direction} · ${live.channel}` : 'waiting for a call') : 'reconnecting'}
        </span>
      }
    >
      <div role="tablist" aria-label="Live call view" className="mb-3 inline-flex rounded-[6px] border border-line p-0.5 text-sm">
        {[
          ['transcript', 'Transcript'],
          ['wire', 'Protocol log'],
        ].map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`min-h-11 rounded-[4px] px-4 ${tab === k ? 'bg-ink text-paper' : 'hover:bg-paper-2'}`}>
            {label}
          </button>
        ))}
      </div>
      <div ref={box} role="tabpanel" tabIndex={0} aria-label={tab === 'transcript' ? 'Transcript' : 'Protocol log'} className="h-64 overflow-y-auto rounded-[6px] bg-paper-2 p-3" aria-live="polite">
        {tab === 'transcript' ? (
          <ol className="space-y-2 text-[15px]">
            {live.turns.length === 0 && (
              <li className="text-ink-2">
                Ring HerdCall on the phone and the call appears here as it happens. Try saying:
                <span className="mt-2 flex flex-wrap gap-2">
                  {['Forty-four got ten mils of Metacam', 'A tube of Cobactan for forty-nine', 'How long is Ketofen?', "What's on withdrawal?"].map((t) => (
                    <span key={t} className="rounded-full border border-line bg-paper px-3 py-1 text-sm text-ink">“{t}”</span>
                  ))}
                </span>
              </li>
            )}
            {live.turns.map((t) => (
              <li key={t.id} className={t.role === 'system' ? 'text-xs text-ink-2' : ''}>
                {t.role !== 'system' && <span className={`mr-2 text-xs font-semibold uppercase tracking-wide ${t.role === 'agent' ? 'text-grass' : 'text-ink-2'}`}>{t.role === 'agent' ? 'HerdCall' : t.via === 'dtmf' ? 'Keypad' : 'Farmer'}</span>}
                <span className={t.interrupted ? 'line-through decoration-hay' : ''}>{t.text}</span>
                {t.interrupted && <span className="ml-2 text-xs text-hay">cut off after “{(t.heard || '').slice(-40)}”</span>}
                {t.latency != null && <span className="tnum ml-2 text-xs text-ink-2">{Math.round(t.latency)} ms</span>}
              </li>
            ))}
            {live.partial && <li className="italic text-ink-2">{live.partial}…</li>}
          </ol>
        ) : (
          <ol className="space-y-1 font-mono text-[12px] leading-snug">
            {live.wire.length === 0 && <li className="font-sans text-sm text-ink-2">Every Conversation Relay message in and out, exactly as sent, with the model's tool calls (◆) and what deterministic code computed (◇).</li>}
            {live.wire.map((w, i) => (
              <li key={i} className="break-all">
                <span className={w.dir === 'in' ? 'text-grass' : w.dir === 'tool' ? 'font-semibold text-hay' : 'text-rust'}>{w.dir === 'in' ? '→ in ' : w.dir === 'tool' ? (w.msg.name === 'llm_tool_calls' ? '◆ model' : '◇ code ') : '← out'}</span> {w.dir === 'tool' ? <span className="font-sans" title={JSON.stringify(w.msg)}>{toolLine(w.msg)}</span> : JSON.stringify(w.msg)}
              </li>
            ))}
          </ol>
        )}
      </div>
      {live.draft && (
        <p className="mt-3 rounded-[6px] border border-hay/50 px-3 py-2 text-sm">
          <span className="font-semibold text-hay">Read back, waiting for yes or keypad 1:</span>{' '}
          {live.draft.kind}{live.draft.revision > 1 ? ` (revision ${live.draft.revision})` : ''} ·{' '}
          {live.draft.summary || 'reading back…'}
        </p>
      )}
      {live.handoff && <p className="mt-3 text-sm"><span className="font-semibold">Vet hand-off:</span> {live.handoff}</p>}
      <div className="mt-4" aria-label="Reply latency per turn">
        <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
          <span className="flex items-center gap-1.5 font-medium"><Activity size={16} aria-hidden /> Reply latency (server: words in → first word out)</span>
          <span className="tnum text-ink-2">{turnMs.length ? `p50 ${percentile(turnMs, 0.5)} ms · p95 ${percentile(turnMs, 0.95)} ms` : 'appears after the first reply'}</span>
        </div>
        <div className="mt-2 flex h-14 items-end gap-1 border-b border-line">
          {live.latency.length === 0 && <span className="text-xs text-ink-2">Bars appear per turn during a call.</span>}
          {live.latency.map((l, i) => (
            <span key={i} title={`${l.turn} ms (${l.brain || 'rules'})`} className="w-3 rounded-t-[2px] bg-grass" style={{ height: `${Math.max(4, (l.turn / max) * 100)}%` }} />
          ))}
        </div>
      </div>
    </Panel>
  )
}

function milkCell(r) {
  if (r.milk_status === 'withdrawal') {
    const ended = new Date(r.milk_withdrawal_ends) < new Date()
    return { text: dayTime(r.milk_withdrawal_ends), note: ended ? 'label date passed; test before the tank' : '', ended }
  }
  if (r.milk_status === 'zero') return { text: '0 h (label)', note: '' }
  if (r.milk_status === 'dry_cow') return { text: 'dry cow tube', note: dayTime(r.milk_withdrawal_ends) ? `not before ${day(r.milk_withdrawal_ends)}` : '' }
  if (r.milk_status === 'check_label') return { text: 'check the label', note: 'not on the verified list' }
  return { text: 'not for cows in milk', note: '' }
}

function SpcLink({ r }) {
  if (!r.spc_url) return null
  return (
    <a className="inline-flex min-h-11 min-w-11 items-center underline underline-offset-2" href={r.spc_url}>
      HPRA label<span className="sr-only"> for {r.product}</span>
    </a>
  )
}

function RegisterRow({ r, fresh }) {
  const ref = useRef(null)
  useEffect(() => {
    if (fresh) inkIn(ref.current)
  }, [fresh])
  const milk = milkCell(r)
  return (
    <tr ref={ref} className={`align-top ${r.voided ? 'text-ink-2' : ''}`}>
      <td className="tnum py-2.5 pl-12 pr-3">{dayTime(r.first_administered)}</td>
      <td className="py-2.5 pr-3"><EarTag n={r.animal} size="sm" /></td>
      <td className="py-2.5 pr-3">
        <span className={`font-medium ${r.voided ? 'line-through' : ''}`}>{r.product}</span>
        <span className="block text-xs text-ink-2">{r.licence}</span>
      </td>
      <td className="tnum whitespace-nowrap py-2.5 pr-3">{r.quantity_text ?? `${r.quantity_ml} ml`}{r.course_days > 1 ? ` × ${r.course_days} d` : ''}</td>
      <td className="py-2.5 pr-3">{r.administered_by}<span className="block text-xs text-ink-2">{r.prescribing_vet}</span></td>
      <td className="tnum py-2.5 pr-3">
        <span className={milk.ended ? 'text-ink-2' : 'font-medium text-rust'}>{milk.text}</span>
        {milk.note && <span className="block text-xs text-ink-2">{milk.note}</span>}
      </td>
      <td className="tnum whitespace-nowrap py-2.5 pr-3">{r.meat_withdrawal_ends ? day(r.meat_withdrawal_ends) : 'check label'} {r.meat_withdrawal_days != null && <span className="text-xs text-ink-2">({r.meat_withdrawal_days} d)</span>}</td>
      <td className="whitespace-nowrap py-2.5 pr-3 text-xs">
        <span className={`inline-block whitespace-nowrap rounded-[4px] px-1.5 py-0.5 ${r.voided ? 'bg-paper-2' : 'bg-grass/10 text-grass'}`}>rev {r.revision}{r.voided ? ' · void' : ''}</span>
        {!r.voided && r.to_complete?.length > 0 && <span className="mt-1 block whitespace-normal text-hay">add {r.to_complete.join(', ').replaceAll('_', ' ')}</span>}
      </td>
      <td className="py-0.5 pr-3 text-xs"><SpcLink r={r} /></td>
    </tr>
  )
}

function RegisterCard({ r }) {
  const milk = milkCell(r)
  return (
    <li className={`ledger-paper rounded-[6px] border border-line py-3 pl-12 pr-3 ${r.voided ? 'text-ink-2' : ''}`}>
      <div className="flex items-start gap-3">
        <EarTag n={r.animal} />
        <div className="min-w-0 flex-1">
          <p className={`font-medium ${r.voided ? 'line-through' : ''}`}>{r.product}</p>
          <p className="tnum text-sm text-ink-2">{r.quantity_text ?? `${r.quantity_ml} ml`}{r.course_days > 1 ? ` × ${r.course_days} d` : ''} · {dayTime(r.first_administered)}</p>
        </div>
        <span className={`shrink-0 rounded-[4px] px-1.5 py-0.5 text-xs ${r.voided ? 'bg-paper-2' : 'bg-grass/10 text-grass'}`}>rev {r.revision}{r.voided ? ' · void' : ''}</span>
      </div>
      <dl className="tnum mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-sm">
        <dt className="text-ink-2">Milk label date</dt><dd className={milk.ended ? '' : 'font-medium text-rust'}>{milk.text}</dd>
        <dt className="text-ink-2">Meat clear</dt><dd>{r.meat_withdrawal_ends ? day(r.meat_withdrawal_ends) : 'check label'}</dd>
        <dt className="text-ink-2">Given by · vet</dt><dd>{r.administered_by} · {r.prescribing_vet}</dd>
      </dl>
      <SpcLink r={r} />
    </li>
  )
}

function Register({ rows, freshId }) {
  return (
    <Panel id="register" icon={ListChecks} title="Animal remedies register" action={<span className="text-xs text-ink-2">EU 2019/6 Art 108 · DAFM</span>}>
      <ul className="space-y-3 md:hidden" aria-label="Remedy register, newest first">
        {rows.map((r) => <RegisterCard key={r.id} r={r} />)}
      </ul>
      <div className="ledger-paper scroll-shadow hidden max-w-full overflow-x-auto rounded-[4px] border border-line md:block" tabIndex={0} role="region" aria-label="Remedy register table, scrolls sideways">
        <table className="w-full min-w-[1040px] text-left text-sm">
          <caption className="sr-only">Remedy register, newest first, including voided revisions</caption>
          <thead className="smallcaps text-[13px] text-ink-2">
            <tr className="border-b-2 border-ink/40">
              {['First given', 'Animal', 'Product · licence', 'Qty', 'Given by · vet', 'Milk: label date', 'Meat: clear on', 'Revision', 'Source'].map((h, i) => (
                <th key={h} scope="col" className={`whitespace-nowrap py-2 pr-3 font-semibold ${i === 0 ? 'pl-12' : ''}`}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => <RegisterRow key={r.id} r={r} fresh={r.id === freshId} />)}
          </tbody>
        </table>
      </div>
    </Panel>
  )
}

function WithdrawalCalendar({ withdrawals }) {
  const days = 21
  const start = Date.now()
  const cols = Array.from({ length: days }, (_, i) => new Date(start + i * 86400000))
  return (
    <Panel id="calendar" icon={CalendarRange} title="Withdrawal calendar" action={<span className="text-xs text-ink-2">next {days} days</span>}>
      {withdrawals.length === 0 ? (
        <p className="text-ink-2">Nothing on withdrawal.</p>
      ) : (
        <>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Withdrawal calendar, scrolls sideways">
          <div className="min-w-[720px]">
            <div className="grid text-[11px] text-ink-2" style={{ gridTemplateColumns: `13rem repeat(${days}, 1fr)` }} aria-hidden>
              <span />
              {cols.map((d, i) => <span key={i} className="tnum text-center">{i % 3 === 0 ? day(d).split(' ').slice(1).join(' ') : ''}</span>)}
            </div>
            <ul>
              {withdrawals.map((w, i) => {
                const unknown = !w.meat_clear_on // check-label row: no verified date, so no bar length
                const meat = unknown ? days : Math.min(days, Math.max(0, daysUntil(w.meat_clear_on) ?? 0))
                const milkDays = typeof w.milk_clear_at === 'string' ? daysUntil(w.milk_clear_at.slice(0, 10)) : null
                const milk = milkDays != null ? Math.min(days, Math.max(0, milkDays + 1)) : 0
                return (
                  <li key={i} className="grid items-center border-t border-line py-1.5" style={{ gridTemplateColumns: `13rem repeat(${days}, 1fr)` }}>
                    <span className="flex min-w-0 items-center gap-2 pr-2 text-sm" title={w.product}><EarTag n={w.animal} size="sm" /><span className="truncate">{w.product}</span></span>
                    <span className="sr-only">
                      {unknown ? 'not on the verified label list: check the label for milk and meat' : <>{w.milk_clear_at ? `milk out until ${dayTime(w.milk_clear_at)}, ` : ''}not for slaughter until {day(w.meat_clear_on)}</>}
                    </span>
                    <div className="relative col-span-full col-start-2 h-6" aria-hidden>
                      {unknown ? (
                        <span className="hatch absolute inset-y-0 left-0 flex w-full items-center rounded-[3px] border border-dashed border-rust/60 px-2 text-[11px] font-semibold text-rust">check label: no verified date</span>
                      ) : (
                        <span className="absolute inset-y-0 left-0 rounded-[3px] bg-hay/25" style={{ width: `${(meat / days) * 100}%` }} />
                      )}
                      {milk > 0 && <span className="absolute inset-y-1 left-0 rounded-[3px] bg-rust" style={{ width: `${(milk / days) * 100}%` }} />}
                    </div>
                  </li>
                )
              })}
            </ul>

          </div>
        </div>
        <p className="mt-3 flex flex-wrap gap-4 text-xs text-ink-2">
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-5 rounded-[2px] bg-rust" aria-hidden /> milk out (label date; test before the tank)</span>
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-5 rounded-[2px] bg-hay/25" aria-hidden /> not for slaughter</span>
        </p>
        </>
      )}
    </Panel>
  )
}

function Calls({ calls, liveSms }) {
  const [open, setOpen] = useState(null)
  const [detail, setDetail] = useState(null)
  useEffect(() => {
    if (open == null) return
    api.call(open).then(setDetail).catch(() => setDetail(null))
  }, [open])
  const lat = detail?.turns.map((t) => t.latency_ms).filter((x) => x != null) ?? []
  const texts = [...liveSms, ...(detail?.sms ?? [])]
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Panel id="calls" icon={PhoneCall} title="Call log">
        <ul className="divide-y divide-line text-sm">
          {calls.length === 0 && <li className="py-2 text-ink-2">No calls yet.</li>}
          {calls.map((c) => (
            <li key={c.id}>
              <button type="button" onClick={() => setOpen(c.id)} aria-expanded={open === c.id} className="flex min-h-11 w-full items-center justify-between gap-3 py-2 text-left hover:bg-paper-2">
                <span><span className="font-medium capitalize">{c.direction}</span> · {c.channel}{c.outcome ? ` · ${c.outcome}` : ''}</span>
                <span className="tnum text-ink-2">{dayTime(c.started_at)}</span>
              </button>
            </li>
          ))}
        </ul>
        {detail && (
          <div className="mt-3 rounded-[6px] bg-paper-2 p-3 text-sm">
            <p className="font-medium">Call {detail.id} · {detail.turns.length} turns · p50 {percentile(lat, 0.5) != null ? Math.round(percentile(lat, 0.5)) : '—'} ms</p>
            <ol className="mt-2 max-h-48 space-y-1 overflow-y-auto" tabIndex={0} aria-label="Call turns">
              {detail.turns.map((t, i) => (
                <li key={i}><span className="text-xs font-semibold uppercase text-ink-2">{t.role}</span> {t.text} {t.latency_ms != null && <span className="tnum text-xs text-ink-2">{Math.round(t.latency_ms)} ms</span>}</li>
              ))}
            </ol>
          </div>
        )}
      </Panel>
      <Panel id="sms" icon={MessageSquareText} title="SMS receipts">
        <ul className="space-y-2 text-sm">
          {texts.length === 0 && <li className="text-ink-2">After each saved record the farmer gets a text receipt. Open a call to see its texts.</li>}
          {texts.map((m, i) => (
            <li key={i} className="rounded-[10px] rounded-bl-[2px] bg-paper-2 px-3 py-2">
              {m.body}
              <span className="mt-1 block text-xs text-ink-2">{m.status === 'dry_run' ? 'demo mode: not sent, shown exactly as it would be' : m.status}</span>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  )
}

export default function Dashboard() {
  const [state, setState] = useState(null)
  const [rows, setRows] = useState([])
  const [brief, setBrief] = useState(null)
  const [freshId, setFreshId] = useState(null)
  const [err, setErr] = useState('')
  const [resetKey, setResetKey] = useState(0)
  const timer = useRef(null)
  const known = useRef(new Set())

  const load = useCallback(async () => {
    try {
      const [s, r, b] = await Promise.all([api.state(), api.register(), api.brief()])
      setState(s)
      const top = r.find((x) => !x.voided)
      if (known.current.size && top && !known.current.has(top.id)) setFreshId(top.id)
      known.current = new Set(r.map((x) => x.id))
      setRows(r)
      setBrief(b)
      setErr('')
    } catch {
      setErr('Could not reach the server. It may be waking up; retrying.')
      setTimeout(load, 3000)
    }
  }, [])

  const onChange = useCallback(() => {
    clearTimeout(timer.current)
    timer.current = setTimeout(load, 150)
  }, [load])

  const { live, connected } = useLive(onChange)

  useEffect(() => {
    // /app?reset=1 resets this browser's demo herd even if the page can't draw (escape hatch for judges)
    const q = new URLSearchParams(window.location.search)
    if (q.get('reset') === '1') {
      window.history.replaceState(null, '', '/app')
      api.reset().catch(() => setErr('Reset is limited to a few per hour.')).finally(load)
    } else load()
  }, [load])

  const reset = async () => {
    try {
      await api.reset()
      setResetKey((k) => k + 1)
      load()
    } catch {
      setErr('Reset is limited to a few per hour.')
    }
  }

  const herd = state?.herd
  return (
    <div className="min-h-screen">
      <header className="no-print border-b border-line">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-5 py-4">
          <div className="flex items-center gap-3">
            <a href="/" className="grid h-11 w-11 place-items-center rounded-md hover:bg-paper-2" aria-label="Back to the HerdCall home page"><ArrowLeft size={19} aria-hidden /></a>
            <div>
              <h1 className="font-display text-2xl leading-tight">{herd?.name ?? 'HerdCall'}</h1>
              <p className="tnum text-sm text-ink-2">
                {herd ? `Herd ${herd.herd_no} · ${herd.county} · ${herd.counts.cow} cows, ${herd.counts.calf} calves · vet ${herd.vet}` : 'Loading…'}
                {state?.now && <> · farm time {clock(state.now)}</>}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <a href={AUDIT_PACK_URL} className="flex min-h-11 items-center gap-2 rounded-[8px] bg-grass px-4 font-semibold text-paper hover:bg-grass-2">
              <FileText size={18} aria-hidden /> Inspection pack (PDF)
            </a>
            <button type="button" onClick={reset} className="flex min-h-11 items-center gap-2 rounded-[8px] border border-ink/25 px-4 hover:bg-paper-2">
              <RotateCcw size={17} aria-hidden /> Reset my demo herd
            </button>
          </div>
        </div>
      </header>
      {err && <p role="alert" className="mx-auto max-w-7xl px-5 pt-3 text-sm text-rust">{err}</p>}
      <main id="main" className="mx-auto max-w-7xl space-y-5 px-5 py-6">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[400px_minmax(0,1fr)]">
          <div className="min-w-0">
            <PanelBoundary name="phone" resetKey={resetKey}><Phone compact /></PanelBoundary>
            <p className="mt-3 text-center text-xs text-ink-2">This phone and the real Twilio number reach the same dialogue code. This herd is your own copy: other visitors can't see or reset it.</p>
            <div className="mt-4"><CallMe /></div>
          </div>
          <div className="min-w-0 space-y-5">
            <PanelBoundary name="Today panel" resetKey={resetKey}><Today state={state} brief={brief} /></PanelBoundary>
            <PanelBoundary name="Live call panel" resetKey={resetKey}><LiveCall live={live} connected={connected} /></PanelBoundary>
          </div>
        </div>
        {/* the register gets the full page width: every Art 108 column visible on a laptop, nothing clipped */}
        <PanelBoundary name="remedies register" resetKey={resetKey}><Register rows={rows} freshId={freshId} /></PanelBoundary>
        <PanelBoundary name="withdrawal calendar" resetKey={resetKey}><WithdrawalCalendar withdrawals={state?.withdrawals ?? []} /></PanelBoundary>
        <PanelBoundary name="call log" resetKey={resetKey}><Calls calls={state?.calls ?? []} liveSms={live.sms} /></PanelBoundary>
      </main>
    </div>
  )
}
