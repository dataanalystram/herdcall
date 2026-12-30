import { useEffect, useRef, useState } from 'react'
import { ArrowRight, FileText, AlarmClock, PhoneIncoming } from 'lucide-react'
import Phone from '../components/Phone.jsx'
import CallMe from '../components/CallMe.jsx'
import EarTag from '../components/EarTag.jsx'
import GitHubMark from '../components/GitHubMark.jsx'
import { api, AUDIT_PACK_URL, REPO_URL } from '../lib/api.js'
import { day, dayTime } from '../lib/time.js'
import { tickTo, inkIn } from '../lib/motion.js'

const FACTS = [
  {
    n: '924',
    text: 'failed antibiotic tests in Irish cow milk over 2022–2023. The farmer pays for the milk that is dumped.',
    src: 'Irish Examiner, reporting the EU DG SANTE audit',
    url: 'https://www.irishexaminer.com/farming/arid-41666378.html',
  },
  {
    n: '2,283,107',
    text: 'calves registered in Ireland in 2025. Each one starts a 20-day tagging clock and a 27-day registration clock.',
    src: 'DAFM AIM Bovine Statistics Report 2025',
    url: 'https://assets.gov.ie/static/documents/afbcb1f6/AIM_Stats_Report_2025.pdf',
  },
  {
    n: '74 h',
    text: 'average working week on Irish dairy farms in spring calving, when most treatments and births happen.',
    src: 'Teagasc, January 2025',
    url: 'https://teagasc.ie/news--events/daily/reducing-spring-workload-pressures-on-dairy-farms',
  },
]

function Nav() {
  return (
    <header className="no-print mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-5">
      <a href="/" className="flex items-center gap-2.5 font-semibold tracking-tight">
        <img src="/favicon.svg" alt="" width="28" height="28" />
        <span className="text-lg">HerdCall</span>
      </a>
      <nav aria-label="Main" className="flex items-center gap-1 text-[15px]">
        <a href="#how" className="hidden min-h-11 items-center rounded-md px-3 hover:bg-paper-2 sm:inline-flex">How it works</a>
        <a href="/app" className="inline-flex min-h-11 items-center rounded-md px-3 hover:bg-paper-2">Dashboard</a>
        <a href={REPO_URL} className="grid h-11 w-11 place-items-center rounded-md hover:bg-paper-2" aria-label="Source code on GitHub">
          <GitHubMark size={20} />
        </a>
      </nav>
    </header>
  )
}

function LedgerLine({ row }) {
  const ref = useRef(null)
  useEffect(() => inkIn(ref.current), [row?.id])
  if (!row) return <div className="h-[4.5rem]" aria-hidden />
  return (
    <div ref={ref} className="ledger-paper flex flex-wrap items-center gap-x-4 gap-y-2 rounded-[6px] border border-line py-3 pl-12 pr-4 text-[15px]" aria-label="Latest entry in the remedy register">
      <EarTag n={row.animal} />
      <span className="min-w-0">
        <span className="block font-semibold">{row.product}</span>
        <span className="tnum block text-sm text-ink-2">{row.quantity_text ?? `${row.quantity_ml} ml`} · {dayTime(row.first_administered)}</span>
      </span>
      <span className="tnum ml-auto text-sm font-medium text-rust">
        {row.milk_withdrawal_ends ? `milk label date ${dayTime(row.milk_withdrawal_ends)}` : row.meat_withdrawal_ends ? `meat clear ${day(row.meat_withdrawal_ends)}` : 'check the label'}
      </span>
    </div>
  )
}

// The hero call is produced by the real dialogue code at this hour (GET /api/hero-call), so the page shows
// exactly what HerdCall says if you ring now ("function as depicted"). Farmer lines are fixed; HerdCall's are live.
const FARMER = ['Fifty-two got twenty mils of Pen and Strep, no, thirty.', 'Yes.']

function CallCard({ hero }) {
  const turns = hero?.turns ?? [
    { who: 'farmer', text: FARMER[0] }, { who: 'herdcall', text: '' }, { who: 'farmer', text: FARMER[1] }, { who: 'herdcall', text: '' },
  ]
  const [shown, setShown] = useState(4)
  useEffect(() => {
    if (!hero || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return undefined
    setShown(1)
    const t = setInterval(() => setShown((n) => (n >= 4 + 2 ? 1 : n + 1)), 2400)
    return () => clearInterval(t)
  }, [hero])
  const rec = hero?.record
  return (
    <figure className="on-night rounded-[14px] border border-white/10 bg-night/95 p-5 text-paper shadow-[0_24px_60px_-20px_rgb(0_0_0/0.6)] lg:mt-2">
      <div className="flex items-center justify-between text-sm text-moss">
        <span className="flex items-center gap-2"><PhoneIncoming size={16} aria-hidden /> HerdCall · Conversation Relay</span>
        <span className="tnum" aria-hidden>0:14</span>
      </div>
      {/* every line is always laid out (hidden ones are transparent), so the card never changes height */}
      <ol className="mt-4 min-h-[11rem] space-y-3 text-[15px] leading-relaxed" aria-label="Example call, as HerdCall says it now" aria-busy={!hero}>
        {turns.map((l, i) => (
          <li key={i} aria-hidden={i >= shown || undefined}
            className={`transition-opacity duration-300 ${i < shown ? 'opacity-100' : 'opacity-0'} ${l.who === 'farmer' ? 'text-paper' : 'text-moss'}`}>
            <span className="mr-2 text-xs font-semibold uppercase tracking-wide text-paper/70">{l.who === 'farmer' ? 'Farmer' : 'HerdCall'}</span>
            {l.text || <span className="inline-block h-3 w-40 animate-pulse rounded bg-white/10 align-middle" aria-hidden />}
          </li>
        ))}
      </ol>
      <div className={`mt-3 flex items-center gap-3 rounded-[8px] bg-paper px-3 py-2 text-ink transition-opacity duration-500 ${shown >= 4 && rec ? 'opacity-100' : 'opacity-0'}`} aria-hidden={!(shown >= 4 && rec)}>
        <EarTag n={rec?.animal ?? 52} size="sm" />
        <span className="text-sm"><span className="font-semibold">Pen &amp; Strep</span> · {rec ? `${rec.quantity_ml} ml` : '30 ml'} · rev 1 · confirmed by voice</span>
      </div>
      <figcaption className="mt-3 text-xs text-paper/70">
        Generated by the live dialogue code {hero?.as_of ? `at ${dayTime(hero.as_of)} farm time` : 'for this hour'}: the dates are what HerdCall says if you ring now.
      </figcaption>
    </figure>
  )
}

/** The four things it does, as entries on a remedies-register page (the product's own artefact). */
const LEDGER = [
  { t: '04:12', tag: 52, say: '“Fifty-two got twenty mils of Pen and Strep, no, thirty.”',
    gets: 'Pen & Strep · 30 ml · milk and meat end dates from section 3.12 of the HPRA label. Written only after “yes” or keypad 1.' },
  { t: '04:13', tag: 53, say: '“No, it was fifty-three.”', struck: 'rev 1 · cow 52',
    gets: 'Revision 2 for cow 53. Revision 1 is struck through and kept, never overwritten.' },
  { t: '06:40', tag: 47, say: '“Put me on to the vet.”',
    gets: 'The vet hears a ten-second summary of the animal and treatment first, and presses 1 to take the call.' },
  { t: 'Visit', tag: 'PDF', say: 'Bord Bia or DAFM inspection.',
    gets: 'One pack: the register (every EU 2019/6 Art 108 field), withdrawal calendar, calf tag and registration timeliness, the revision trail, and what still needs an invoice.' },
]

function LedgerPage() {
  return (
    <div className="ledger-paper overflow-hidden rounded-[6px] border border-line shadow-[0_1px_0_rgb(0_0_0/0.04)]">
      <div className="smallcaps hidden grid-cols-[4.5rem_3.5rem_minmax(0,1fr)_minmax(0,1.25fr)] gap-4 border-b-2 border-ink/40 py-2 pl-12 pr-5 text-[13px] text-ink-2 md:grid" aria-hidden>
        <span>Time</span><span>Animal</span><span>You say</span><span>The register gets</span>
      </div>
      <ol>
        {LEDGER.map((r) => (
          <li key={r.t} className="grid gap-x-4 gap-y-1.5 border-b border-[#D9CFB6] py-4 pl-12 pr-5 last:border-b-0 md:grid-cols-[4.5rem_3.5rem_minmax(0,1fr)_minmax(0,1.25fr)] md:items-start">
            <span className="tnum text-sm font-semibold text-rust">{r.t}</span>
            <span><EarTag n={r.tag} size="sm" label={r.tag === 'PDF' ? 'inspection pack' : undefined} /></span>
            <span className="font-medium">{r.say}</span>
            <span className="text-ink-2">
              {r.struck && <span className="mr-2 text-ink-2/80 line-through decoration-rust decoration-2">{r.struck}</span>}
              {r.gets}
            </span>
          </li>
        ))}
      </ol>
    </div>
  )
}

/** How a call travels, drawn as plots along a farm lane rather than a spec grid. */
function FieldMap({ p50, meds }) {
  const plots = [
    { h: 'Any phone', p: 'In the yard, gloves on. Keypad works when it is too noisy to talk.' },
    { h: 'Twilio Conversation Relay', p: 'Speech in and out, barge-in, keypad, an Irish voice (Niamh, en-IE).' },
    { h: 'HerdCall dialogue', p: p50 != null ? `Server think time ${p50} ms (p50), words in to first word out.` : 'Server think time is shown per turn on the dashboard.' },
    { h: 'AI labeller', p: 'Turns messy speech into fields. Never sees or writes a withdrawal period.', branch: true },
    { h: 'Rules from the label', p: `${meds ?? 34} products read from the HPRA label (section 3.12); tag and registration clocks from S.I. 254/2023.`, branch: true },
    { h: 'Register and PDF', p: 'Saved only on yes or keypad 1. Text transcript and records kept; no call recordings.' },
  ]
  return (
    <ol className="relative grid gap-3 md:grid-cols-3 lg:grid-cols-6" aria-label="How a call travels">
      {plots.map((x, i) => (
        <li key={x.h} className={`relative rounded-[4px] border ${x.branch ? 'border-dashed border-grass/60' : 'border-ink/25'} bg-paper/90 p-4`}>
          <span className="tnum text-xs font-semibold text-grass" aria-hidden>Plot {i + 1}</span>
          <h3 className="mt-1 font-semibold leading-snug">{x.h}</h3>
          <p className="mt-1 text-sm text-ink-2">{x.p}</p>
          {i < plots.length - 1 && <span aria-hidden className="absolute -right-3 top-1/2 hidden h-px w-3 border-t-2 border-dotted border-ink/40 lg:block" />}
        </li>
      ))}
    </ol>
  )
}

function useCountdown(iso) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 30_000)
    return () => clearInterval(t)
  }, [])
  if (!iso) return null
  const ms = new Date(iso).getTime() - now
  if (ms <= 0) return 'ringing now'
  const h = Math.floor(ms / 3_600_000)
  const m = Math.floor((ms % 3_600_000) / 60_000)
  return `rings in ${h} h ${String(m).padStart(2, '0')} min`
}

export default function Landing() {
  const [brief, setBrief] = useState(null)
  const [latest, setLatest] = useState(null)
  const [p50, setP50] = useState(null)
  const [meds, setMeds] = useState(null)
  const [hero, setHero] = useState(null)
  const clock = useRef(null)
  const simRef = useRef(null)

  useEffect(() => {
    api.brief().then(setBrief).catch(() => {})
    api.register().then((r) => setLatest(r.filter((x) => !x.voided).sort((a, b) => (a.first_administered < b.first_administered ? 1 : -1))[0] || null)).catch(() => {})
    api.state().then((s) => setP50(s.latency?.p50_ms ?? null)).catch(() => {})
    api.preflight().then((p) => setMeds(p.medicines ?? null)).catch(() => {})
    api.hero().then(setHero).catch(() => {})
  }, [])
  const ring = useCountdown(brief?.next_at)

  useEffect(() => {
    const el = clock.current
    if (!el) return
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) {
        tickTo(el)
        io.disconnect()
      }
    })
    io.observe(el)
    return () => io.disconnect()
  }, [])

  return (
    <>
      <Nav />
      <main id="main">
        {/* hero: real Irish pasture, the call as it happens */}
        <section className="relative isolate overflow-hidden bg-night text-paper">
          <picture>
            <source type="image/webp" srcSet="/img/cows-800.webp 800w, /img/cows-1600.webp 1600w" sizes="100vw" />
            <img src="/img/cows-1200.jpg" alt="Black and white dairy cows grazing a green Irish pasture under a dark rain sky" width="1600" height="1065" fetchpriority="high" className="absolute inset-0 -z-20 h-full w-full object-cover object-[center_60%]" />
          </picture>
          <div className="hero-scrim absolute inset-0 -z-10" aria-hidden />
          <div className="on-night mx-auto grid max-w-6xl items-start gap-10 px-5 pb-16 pt-12 lg:grid-cols-[1.05fr_0.95fr] lg:pb-24 lg:pt-20">
            <div>
              <p className="text-[15px] font-medium text-moss">A phone line for Irish dairy and suckler farmers</p>
              <h1 className="mt-3 font-display text-[2.6rem] leading-[1.05] tracking-tight sm:text-6xl">
                The farm register that rings you at seven.
              </h1>
              <p className="mt-5 max-w-xl text-lg leading-relaxed text-paper/90">
                Ring it from any phone and say what you gave and to which cow. HerdCall works out the withdrawal end dates from the
                HPRA label, reads them back, and writes the legal remedy register only when you say yes. At 7 am it rings
                <em> you</em> with what the law needs from you today.
              </p>
              <div className="mt-7 flex flex-wrap gap-3">
                <a href="#try" onClick={() => simRef.current?.focus()} className="flex min-h-12 items-center gap-2 rounded-[8px] bg-tag px-5 font-semibold text-ink hover:brightness-95">
                  Try a call in your browser <ArrowRight size={18} aria-hidden />
                </a>
                <a href={AUDIT_PACK_URL} className="flex min-h-12 items-center gap-2 rounded-[8px] border border-paper/40 px-5 font-medium text-paper hover:bg-white/10">
                  <FileText size={18} aria-hidden /> Open the inspection pack (PDF)
                </a>
              </div>
            </div>
            <CallCard hero={hero} />
          </div>
          <p className="absolute bottom-2 right-3 text-[11px] text-paper/80">
            Photo: <a className="underline underline-offset-2" href="https://commons.wikimedia.org/wiki/File:Dairy_cows_on_pasture_in_Ireland.jpg">Martin Abegglen</a>,{' '}
            <a className="underline underline-offset-2" href="https://creativecommons.org/licenses/by-sa/2.0/">CC BY-SA 2.0</a>, resized
          </p>
        </section>

        {/* try it */}
        <section aria-labelledby="try-h" className="mx-auto grid max-w-6xl items-start gap-10 px-5 py-16 lg:grid-cols-[420px_1fr]">
          <div className="min-w-0">
            <h2 id="try-h" className="font-display text-3xl sm:text-4xl">Ring it now. Watch the register fill in.</h2>
            <p className="mt-3 max-w-xl text-ink-2">
              Press call and say what you gave, or tap the script. Cows wear their yellow tag numbers here the way they do in the yard.
              Nothing is written until you say yes or press 1.
            </p>
            <p className="mb-2 mt-8 text-sm text-ink-2">Newest line in your herd's remedy register:</p>
            <LedgerLine row={latest} />
            <div className="mt-8"><CallMe /></div>
          </div>
          <div id="try" ref={simRef} tabIndex={-1} className="min-w-0 scroll-mt-6 outline-none lg:order-first">
            <Phone />
            <p className="mx-auto mt-3 max-w-[420px] text-center text-sm text-ink-2">
              Your own copy of the demo herd. Text works everywhere; the microphone works in Chrome and Edge.
            </p>
          </div>
        </section>

        {/* 7am hero moment */}
        <section aria-labelledby="seven" className="fieldmap border-y border-line bg-paper-2">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 lg:grid-cols-[auto_1fr] lg:items-center">
            <div className="text-center lg:text-left">
              <p className="text-sm font-medium uppercase tracking-[0.14em] text-ink-2">Every morning</p>
              <p ref={clock} className="tnum font-display text-[5.5rem] leading-none sm:text-[7rem]" aria-label="07:00">07:00</p>
              <p className="tnum mt-2 min-h-6 text-sm font-medium text-rust" aria-live="off">{ring ? `Next call ${ring}` : ''}</p>
            </div>
            <div>
              <h2 id="seven" className="font-display text-3xl leading-tight sm:text-4xl">It calls you first, with today's deadlines.</h2>
              <p className="mt-3 max-w-2xl text-ink-2">
                Tag clocks (20 days from birth), registration clocks (27 days, or 7 after tagging), and milk and meat withdrawal end dates,
                worked out from your own records. Press 1 to hear it again, 2 to snooze an hour, or just talk back. No jobs, no call.
              </p>
              <figure className="mt-6 rounded-[6px] border border-line bg-paper p-5 shadow-[0_1px_0_rgb(0_0_0/0.04)]">
                <figcaption className="flex items-center gap-2 text-sm text-ink-2">
                  <AlarmClock size={16} aria-hidden /> What tomorrow's call says for the demo herd
                  {brief?.next_at && <span className="tnum">· rings {dayTime(brief.next_at)}</span>}
                </figcaption>
                <blockquote className="mt-2 text-lg leading-relaxed">
                  {brief ? (brief.script ? `“${brief.script}”` : 'Nothing due, so no call tomorrow.') : '…'}
                </blockquote>
              </figure>
            </div>
          </div>
        </section>

        {/* how it works: a remedies-register page, the artefact HerdCall writes */}
        <section id="how" aria-labelledby="how-h" className="mx-auto max-w-6xl scroll-mt-6 px-5 py-16">
          <h2 id="how-h" className="font-display text-3xl sm:text-4xl">What it does that a notes app can't</h2>
          <p className="mt-3 max-w-2xl text-ink-2">One night in the register. The left column is what you say into the phone; the right is what is written down.</p>
          <div className="mt-8"><LedgerPage /></div>
          <p className="mt-5 max-w-3xl text-sm text-ink-2">
            Milk: HerdCall never says milk is safe. It gives the label date and says to test before the milk goes back in the tank, because the
            HPRA warns milk can fail screening even after the label withdrawal.
          </p>
        </section>

        {/* why: one sourced sentence on the field map, not a stat row */}
        <section aria-labelledby="why" className="fieldmap border-y border-line bg-paper-2">
          <div className="mx-auto max-w-6xl px-5 py-16">
            <h2 id="why" className="text-sm font-medium uppercase tracking-[0.14em] text-ink-2">Why a phone, why now</h2>
            <p className="mt-4 max-w-4xl font-display text-2xl leading-snug sm:text-[2.1rem] sm:leading-[1.25]">
              Irish cow milk failed antibiotic tests <span className="tnum text-rust">924</span> times in 2022–23
              <sup><a className="ml-0.5 font-sans text-sm text-grass underline underline-offset-2" href="#src-1" aria-label="source 1">1</a></sup>,
              and the farmer pays for the dumped milk. In 2025, <span className="tnum">2,283,107</span> calves
              <sup><a className="ml-0.5 font-sans text-sm text-grass underline underline-offset-2" href="#src-2" aria-label="source 2">2</a></sup>{' '}
              each started a 20-day tag clock and a 27-day registration clock, on farms working <span className="tnum">74</span>-hour weeks in spring
              <sup><a className="ml-0.5 font-sans text-sm text-grass underline underline-offset-2" href="#src-3" aria-label="source 3">3</a></sup>.
            </p>
            <ol className="mt-6 space-y-1 text-sm text-ink-2">
              {FACTS.map((f, i) => (
                <li key={f.n} id={`src-${i + 1}`}>
                  <span className="tnum mr-2 font-semibold text-ink">{i + 1}</span>
                  <a className="underline decoration-line underline-offset-4 hover:decoration-ink" href={f.url}>{f.src}</a>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* under the hood, as a field map of the call's path */}
        <section aria-labelledby="hood" className="mx-auto max-w-6xl px-5 py-16">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <h2 id="hood" className="font-display text-3xl sm:text-4xl">How a call travels</h2>
            <a href="/app" className="inline-flex min-h-11 items-center gap-2 font-semibold text-grass underline underline-offset-4">
              Watch calls land in the dashboard <ArrowRight size={17} aria-hidden />
            </a>
          </div>
          <p className="mt-3 max-w-2xl text-ink-2">Dashed plots are the two halves of understanding: the AI only labels; the dates always come from code and the label table.</p>
          <div className="mt-8"><FieldMap p50={p50} meds={meds} /></div>
        </section>
      </main>
      <footer className="mx-auto max-w-6xl px-5 py-10 text-sm text-ink-2">
        <p>
          HerdCall is a hackathon project for the Twilio Voice AI Hackathon. It does not file to AIM or ICBF and gives no dosing advice. The
          demo herd is fictional. <a className="underline underline-offset-4" href={REPO_URL}>Source (MIT)</a>.
        </p>
        <p className="mt-2">
          Hero photo “Dairy cows on pasture in Ireland” by{' '}
          <a className="underline underline-offset-4" href="https://www.flickr.com/photos/30713600@N00/3589756968">Martin Abegglen</a>, via{' '}
          <a className="underline underline-offset-4" href="https://commons.wikimedia.org/wiki/File:Dairy_cows_on_pasture_in_Ireland.jpg">Wikimedia Commons</a>,{' '}
          <a className="underline underline-offset-4" href="https://creativecommons.org/licenses/by-sa/2.0/">CC BY-SA 2.0</a>; resized and recompressed, and our version is shared under the same licence.
        </p>
      </footer>
    </>
  )
}
