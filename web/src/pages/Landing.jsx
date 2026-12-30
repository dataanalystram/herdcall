import { useEffect, useRef, useState } from 'react'
import { ArrowRight, FileText, FolderGit2, PhoneForwarded, AlarmClock, BookOpenCheck, Stethoscope } from 'lucide-react'
import Phone from '../components/Phone.jsx'
import CallMe from '../components/CallMe.jsx'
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
        <a href="#how" className="hidden rounded-md px-3 py-2 hover:bg-paper-2 sm:inline-block">How it works</a>
        <a href="/app" className="rounded-md px-3 py-2 hover:bg-paper-2">Dashboard</a>
        <a href={REPO_URL} className="grid h-10 w-10 place-items-center rounded-md hover:bg-paper-2" aria-label="Source code on GitHub">
          <FolderGit2 size={19} aria-hidden />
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
    <div ref={ref} className="ruled grid grid-cols-2 gap-x-6 gap-y-1 border-y border-line py-3 text-[15px] sm:grid-cols-[auto_auto_1fr_auto]" aria-label="Latest entry in the remedy register">
      <span className="tnum text-ink-2">{dayTime(row.first_administered)}</span>
      <span className="tnum font-semibold">Cow {row.animal}</span>
      <span>{row.product} · <span className="tnum">{row.quantity_ml} ml</span></span>
      <span className="tnum text-rust">
        {row.milk_withdrawal_ends ? `milk out until ${dayTime(row.milk_withdrawal_ends)}` : `meat until ${day(row.meat_withdrawal_ends)}`}
      </span>
    </div>
  )
}

export default function Landing() {
  const [brief, setBrief] = useState(null)
  const [latest, setLatest] = useState(null)
  const [p50, setP50] = useState(null)
  const clock = useRef(null)
  const simRef = useRef(null)

  useEffect(() => {
    api.brief().then(setBrief).catch(() => {})
    api.register().then((r) => setLatest(r.filter((x) => !x.voided).sort((a, b) => (a.first_administered < b.first_administered ? 1 : -1))[0] || null)).catch(() => {})
    api.state().then((s) => setP50(s.latency?.p50_ms ?? null)).catch(() => {})
  }, [])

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
        {/* hero */}
        <section className="mx-auto grid max-w-6xl items-start gap-10 px-5 pb-14 pt-6 lg:grid-cols-[1.1fr_0.9fr] lg:pt-12">
          <div>
            <p className="text-[15px] font-medium text-grass">A phone line for Irish dairy and suckler farmers</p>
            <h1 className="mt-3 font-display text-[2.6rem] leading-[1.05] tracking-tight sm:text-6xl">
              The farm register that rings you at seven.
            </h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-ink-2">
              Ring it from any phone and say what you gave and to which cow. HerdCall works out the withdrawal end dates from the
              HPRA label, reads them back, and writes the legal remedy register only when you say yes. At 7 am it rings
              <em> you</em> with what the law needs from you today.
            </p>
            <div className="mt-7 flex flex-wrap gap-3">
              <a href="#try" onClick={() => simRef.current?.focus()} className="flex min-h-12 items-center gap-2 rounded-[8px] bg-grass px-5 font-semibold text-paper hover:bg-grass-2">
                Try a call in your browser <ArrowRight size={18} aria-hidden />
              </a>
              <a href={AUDIT_PACK_URL} className="flex min-h-12 items-center gap-2 rounded-[8px] border border-ink/25 px-5 font-medium hover:bg-paper-2">
                <FileText size={18} aria-hidden /> Open the inspection pack (PDF)
              </a>
            </div>
            <div className="mt-10">
              <p className="mb-2 text-sm text-ink-2">Last line written by a call, live from the demo herd:</p>
              <LedgerLine row={latest} />
            </div>
          </div>
          <div id="try" ref={simRef} tabIndex={-1} className="scroll-mt-6 outline-none">
            <Phone />
            <p className="mx-auto mt-3 max-w-[420px] text-center text-sm text-ink-2">
              Demo herd. Text works everywhere; the microphone works in Chrome and Edge.
            </p>
          </div>
        </section>

        {/* 7am hero moment */}
        <section aria-labelledby="seven" className="border-y border-line bg-paper-2">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 lg:grid-cols-[auto_1fr] lg:items-center">
            <div className="text-center lg:text-left">
              <p className="text-sm font-medium uppercase tracking-[0.14em] text-ink-2">Every morning</p>
              <p ref={clock} className="tnum font-display text-[5.5rem] leading-none sm:text-[7rem]" aria-label="07:00">07:00</p>
            </div>
            <div>
              <h2 id="seven" className="font-display text-3xl leading-tight sm:text-4xl">It calls you first, with today's deadlines.</h2>
              <p className="mt-3 max-w-2xl text-ink-2">
                Tag clocks (20 days from birth), registration clocks (27 days, or 7 after tagging), and milk and meat withdrawal end dates,
                worked out from your own records. Press 1 to hear it again, 2 to snooze an hour, or just talk back. No jobs, no call.
              </p>
              <figure className="mt-6 rounded-[6px] border border-line bg-paper p-5">
                <figcaption className="flex items-center gap-2 text-sm text-ink-2">
                  <AlarmClock size={16} aria-hidden /> What tomorrow's call says for the demo herd
                  {brief?.next_at && <span className="tnum">· rings {dayTime(brief.next_at)}</span>}
                </figcaption>
                <blockquote className="mt-2 text-lg leading-relaxed">
                  {brief ? (brief.script ? `“${brief.script}”` : 'Nothing due, so no call tomorrow.') : '…'}
                </blockquote>
              </figure>
              <div className="mt-4"><CallMe /></div>
            </div>
          </div>
        </section>

        {/* how it works: ruled timeline */}
        <section id="how" aria-labelledby="how-h" className="mx-auto max-w-6xl scroll-mt-6 px-5 py-16">
          <h2 id="how-h" className="font-display text-3xl sm:text-4xl">What it does that a notes app can't</h2>
          <ol className="mt-8 border-t border-line">
            {[
              {
                icon: PhoneForwarded,
                h: 'Say it once, with your hands full',
                p: '“Fifty-two got twenty mils of Pen and Strep, no, thirty.” It catches the correction, reads the record back with the label end dates, and saves only on “yes” or keypad 1. A later correction makes revision 2 and keeps revision 1.',
              },
              {
                icon: BookOpenCheck,
                h: 'Writes the legal register, not a note',
                p: 'Every field EU 2019/6 Article 108 asks for: first administration, product and licence, quantity, animal, duration, prescribing vet, who gave it, and the withdrawal end date even when it is zero. Withdrawal days come only from section 3.12 of the HPRA label, never from the AI.',
              },
              {
                icon: Stethoscope,
                h: 'Puts you through to the vet',
                p: '“Put me on to the vet.” The vet hears a ten-second summary of the animal and the treatment first, and presses 1 to take the call. If they don’t, you’re told and the vet gets a text.',
              },
              {
                icon: FileText,
                h: 'Hands the inspector a finished pack',
                p: 'One PDF for a Bord Bia or DAFM visit: remedy register, withdrawal calendar, calf tagging and registration on time or late, every correction, and what still needs an invoice attached.',
              },
            ].map(({ icon: Icon, h, p }, i) => (
              <li key={h} className="grid gap-3 border-b border-line py-6 sm:grid-cols-[3rem_16rem_1fr] sm:gap-6">
                <span className="tnum font-display text-2xl text-ink-2">{String(i + 1).padStart(2, '0')}</span>
                <h3 className="flex items-start gap-2 text-lg font-semibold"><Icon size={20} className="mt-1 shrink-0 text-grass" aria-hidden />{h}</h3>
                <p className="max-w-2xl text-ink-2">{p}</p>
              </li>
            ))}
          </ol>
          <p className="mt-6 max-w-3xl text-sm text-ink-2">
            Milk: HerdCall never says milk is safe. It says “that’s the label date — test her before her milk goes back in the tank”, because the
            HPRA warns milk can fail screening even after the label withdrawal.
          </p>
        </section>

        {/* facts */}
        <section aria-labelledby="why" className="border-t border-line">
          <div className="mx-auto max-w-6xl px-5 py-16">
            <h2 id="why" className="font-display text-3xl sm:text-4xl">Why a phone, why now</h2>
            <dl className="mt-8 grid gap-8 md:grid-cols-3">
              {FACTS.map((f) => (
                <div key={f.n} className="border-t-2 border-ink pt-4">
                  <dt className="tnum font-display text-4xl">{f.n}</dt>
                  <dd className="mt-2 text-ink-2">
                    {f.text}{' '}
                    <a className="underline decoration-line underline-offset-4 hover:decoration-ink" href={f.url}>{f.src}</a>
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        {/* under the hood */}
        <section aria-labelledby="hood" className="border-t border-line bg-paper-2">
          <div className="mx-auto grid max-w-6xl gap-8 px-5 py-16 md:grid-cols-2">
            <div>
              <h2 id="hood" className="font-display text-3xl">Under the hood</h2>
              <p className="mt-3 text-ink-2">
                Twilio Conversation Relay handles speech and turn-taking; a FastAPI websocket runs the dialogue. Dates and withdrawal maths are
                deterministic and tested; an LLM, when configured, only turns messy speech into fields, and the rules engine checks every one.
                Barge-in, silence nudges, keypad confirm, reconnect and vet hand-off are all covered by tests.
              </p>
              <a href="/app" className="mt-5 inline-flex min-h-11 items-center gap-2 font-semibold text-grass underline underline-offset-4">
                Watch calls land in the dashboard <ArrowRight size={17} aria-hidden />
              </a>
            </div>
            <dl className="grid grid-cols-2 gap-px self-start overflow-hidden rounded-[6px] border border-line bg-line text-sm">
              {[
                ['Reply speed (server, p50)', p50 != null ? `${p50} ms` : 'shown live in the dashboard'],
                ['Products in the label table', '11, each with its HPRA SPC link'],
                ['Confirm before save', 'spoken yes, or keypad 1'],
                ['Kept', 'text transcript and records; no call recordings'],
              ].map(([k, v]) => (
                <div key={k} className="bg-paper p-4">
                  <dt className="text-ink-2">{k}</dt>
                  <dd className="tnum mt-1 font-semibold">{v}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>
      </main>
      <footer className="mx-auto max-w-6xl px-5 py-10 text-sm text-ink-2">
        <p>
          HerdCall is a hackathon project for the Twilio Voice AI Hackathon. It does not file to AIM or ICBF and gives no dosing advice. The
          demo herd is fictional. <a className="underline underline-offset-4" href={REPO_URL}>Source (MIT)</a>.
        </p>
      </footer>
    </>
  )
}
