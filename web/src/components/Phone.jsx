import { useEffect, useRef, useState, useCallback } from 'react'
import { Phone as PhoneIcon, PhoneOff, Mic, MicOff, Volume2, VolumeX, Grid3x3, SendHorizontal, AlarmClock } from 'lucide-react'
import { SimCall } from '../lib/relay.js'
import { pulse } from '../lib/motion.js'

const STATE_LABEL = { idle: 'Line free', ringing: 'Ringing', thinking: 'Thinking', speaking: 'HerdCall speaking', listening: 'Listening', ended: 'Call ended' }

export const SCRIPT_LOG = [
  'Fifty-two got twenty mils of Pen and Strep, no, thirty',
  'Yes',
  'Is forty-seven clear to sell?',
  "What's due this week?",
  'Put me on to the vet',
]
export const SCRIPT_BRIEF = ['Say that again', 'What else is on withdrawal?', 'Thanks, bye']

const Recognition = typeof window !== 'undefined' ? window.SpeechRecognition || window.webkitSpeechRecognition : null

function useSpeaker() {
  const [on, setOn] = useState(true)
  const supported = typeof window !== 'undefined' && 'speechSynthesis' in window
  const speak = useCallback(
    (text) => {
      if (!on || !supported || !text) return
      const u = new SpeechSynthesisUtterance(text)
      const v = window.speechSynthesis.getVoices()
      u.voice = v.find((x) => x.lang === 'en-IE') || v.find((x) => x.lang === 'en-GB') || null
      u.rate = 1.05
      window.speechSynthesis.speak(u)
    },
    [on, supported],
  )
  const stop = useCallback(() => supported && window.speechSynthesis.cancel(), [supported])
  return { on, setOn, speak, stop, supported }
}

export default function Phone({ compact = false, onCallStart }) {
  const [state, setState] = useState('idle')
  const [mode, setMode] = useState('log')
  const [lines, setLines] = useState([])
  const [live, setLive] = useState('')
  const [draft, setDraft] = useState('')
  const [keypad, setKeypad] = useState(false)
  const [listening, setListening] = useState(false)
  const [lastMs, setLastMs] = useState(null)
  const [handoff, setHandoff] = useState(null)
  const [error, setError] = useState('')
  const [seconds, setSeconds] = useState(0)
  const call = useRef(null)
  const rec = useRef(null)
  const scroller = useRef(null)
  const pill = useRef(null)
  const speaker = useSpeaker()

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight })
  }, [lines, live])

  useEffect(() => {
    pulse(pill.current)
  }, [state])

  useEffect(() => {
    if (state === 'idle' || state === 'ended') return
    const t = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [state])

  useEffect(() => () => call.current?.hangUp(), [])

  const start = (m) => {
    call.current?.hangUp()
    speaker.stop()
    setMode(m)
    setLines([])
    setLive('')
    setHandoff(null)
    setError('')
    setSeconds(0)
    setLastMs(null)
    onCallStart?.(m)
    call.current = new SimCall({
      mode: m,
      handlers: {
        onState: setState,
        onAgentToken: (t) => setLive(t),
        onAgentDone: (text, ms, interrupted) => {
          setLive('')
          if (!text) return
          setLines((l) => [...l, { role: 'agent', text, ms, interrupted }])
          if (ms != null) setLastMs(ms)
          if (!interrupted) speaker.speak(text)
          else speaker.stop()
        },
        onEnd: (h) => {
          if (h?.reason === 'busy') setError('The demo line is busy. Try again in a minute.')
          else if (h) setHandoff(h)
        },
        onError: (e) => setError(e.message),
      },
    }).start()
  }

  const say = (text) => {
    const t = text.trim()
    if (!t || !call.current || call.current.ended) return
    speaker.stop()
    setLines((l) => [...l, { role: 'caller', text: t }])
    call.current.say(t)
    setDraft('')
  }

  const press = (d) => {
    if (!call.current || call.current.ended) return
    speaker.stop()
    setLines((l) => [...l, { role: 'caller', text: `pressed ${d}`, dtmf: true }])
    call.current.press(d)
  }

  const toggleMic = () => {
    if (!Recognition) return
    if (listening) {
      rec.current?.stop()
      return
    }
    const r = new Recognition()
    r.lang = 'en-IE'
    r.interimResults = false
    r.maxAlternatives = 1
    r.onresult = (e) => say(e.results[0][0].transcript)
    r.onend = () => setListening(false)
    r.onerror = () => setListening(false)
    rec.current = r
    speaker.stop()
    setListening(true)
    r.start()
  }

  const active = state !== 'idle' && state !== 'ended'
  const script = mode === 'brief' ? SCRIPT_BRIEF : SCRIPT_LOG
  const mmss = `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`

  return (
    <section aria-label="Call simulator" className="on-night relative mx-auto w-full max-w-[420px] rounded-[28px] bg-night p-2.5 text-paper shadow-[0_18px_40px_-18px_rgba(21,26,22,0.55)]">
      <div className="rounded-[22px] border border-white/10 bg-night-2">
        {/* line state */}
        <div className="flex items-center justify-between gap-2 border-b border-white/10 px-4 py-3">
          <div ref={pill} className="flex items-center gap-2 text-sm" role="status" aria-live="polite">
            <span aria-hidden className={`inline-block h-2.5 w-2.5 rounded-full ${active ? (state === 'speaking' ? 'bg-moss' : 'bg-[#E3B341]') : 'bg-white/30'}`} />
            <span className="font-medium">{STATE_LABEL[state]}</span>
            {active && <span className="tnum text-white/70">{mmss}</span>}
          </div>
          <div className="tnum text-xs text-white/75" title="Round trip measured in this browser: message sent until the first word comes back">
            {lastMs != null ? `${lastMs} ms to first word` : mode === 'brief' ? 'Outbound · 07:00' : 'Conversation Relay protocol'}
          </div>
        </div>

        {/* transcript */}
        <div ref={scroller} className={`${compact ? 'h-72' : 'h-[22rem]'} overflow-y-auto px-4 py-4`} aria-live="polite" aria-label="Call transcript">
          {state === 'idle' && (
            <div className="flex h-full flex-col justify-center gap-3">
              <p className="text-[15px] leading-relaxed text-white/85">
                This is the same server a real phone call reaches, driven by the Twilio Conversation Relay message format. Nothing to install.
              </p>
              <button type="button" onClick={() => start('log')} className="flex min-h-12 items-center justify-center gap-2 rounded-[10px] bg-moss px-4 font-semibold text-night hover:bg-[#BFDABA]">
                <PhoneIcon size={18} aria-hidden /> Ring HerdCall
              </button>
              <button type="button" onClick={() => start('brief')} className="flex min-h-12 items-center justify-center gap-2 rounded-[10px] border border-white/25 px-4 font-medium text-paper hover:bg-white/5">
                <AlarmClock size={18} aria-hidden /> Get this morning's 7 am call
              </button>
            </div>
          )}
          <ol className="space-y-3">
            {lines.map((l, i) => (
              <li key={i} className={`flex ${l.role === 'caller' ? 'justify-end' : 'justify-start'}`}>
                <div className={`max-w-[85%] rounded-[12px] px-3.5 py-2.5 text-[15px] leading-snug ${l.role === 'caller' ? 'bg-paper text-ink' : 'bg-white/[0.07] text-paper'}`}>
                  <span className="sr-only">{l.role === 'caller' ? 'You: ' : 'HerdCall: '}</span>
                  {l.text}
                  {l.interrupted && <span className="ml-1 text-xs text-[#E3B341]">— cut off</span>}
                  {l.ms != null && <span className="tnum mt-1 block text-[11px] text-white/60">{l.ms} ms</span>}
                </div>
              </li>
            ))}
            {live && (
              <li className="flex justify-start">
                <div className="max-w-[85%] rounded-[12px] bg-white/[0.07] px-3.5 py-2.5 text-[15px] leading-snug text-paper">{live}</div>
              </li>
            )}
          </ol>
          {handoff && (
            <div className="mt-4 rounded-[10px] border border-moss/40 p-3 text-sm">
              <p className="font-semibold text-moss">Handing you to the vet</p>
              <p className="mt-1 text-white/85">On a real call Twilio now dials the vet. Before you're connected, the vet hears:</p>
              <p className="mt-1 italic text-paper">“{handoff.summary || handoff.reason}”</p>
              <p className="mt-1 text-white/70">…and presses 1 to take the call.</p>
            </div>
          )}
          {state === 'ended' && (
            <div className="mt-4 flex flex-wrap gap-2">
              <button type="button" onClick={() => start('log')} className="min-h-11 rounded-[10px] bg-moss px-3 text-sm font-semibold text-night">Ring again</button>
              <button type="button" onClick={() => start('brief')} className="min-h-11 rounded-[10px] border border-white/25 px-3 text-sm">7 am call</button>
            </div>
          )}
          {error && <p className="mt-3 text-sm text-[#F2A38E]" role="alert">{error}</p>}
        </div>

        {/* suggested lines */}
        {active && (
          <div className="border-t border-white/10 px-3 pt-3">
            <p className="px-1 text-xs text-white/70">Try saying</p>
            <div className="mt-1.5 flex gap-2 overflow-x-auto pb-3">
              {script.map((s) => (
                <button key={s} type="button" onClick={() => say(s)} className="min-h-11 shrink-0 rounded-full border border-white/20 px-3 text-sm text-paper hover:bg-white/5">
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* keypad */}
        {active && keypad && (
          <div className="grid grid-cols-3 gap-2 border-t border-white/10 p-3" aria-label="Keypad">
            {['1', '2', '3', '4', '5', '6', '7', '8', '9', '*', '0', '#'].map((d) => (
              <button key={d} type="button" onClick={() => press(d)} className="tnum min-h-11 rounded-[10px] bg-white/[0.07] text-lg font-medium hover:bg-white/[0.12]" aria-label={`Press ${d}`}>
                {d}
              </button>
            ))}
          </div>
        )}

        {/* controls */}
        <form
          className="flex items-center gap-2 border-t border-white/10 p-3"
          onSubmit={(e) => {
            e.preventDefault()
            say(draft)
          }}
        >
          <label htmlFor="say" className="sr-only">Say something to HerdCall</label>
          <input
            id="say"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            disabled={!active}
            placeholder={active ? 'Type what you would say…' : 'Ring first'}
            autoComplete="off"
            className="min-h-11 min-w-0 flex-1 rounded-[10px] border border-white/15 bg-night px-3 text-[15px] text-paper placeholder:text-white/55 disabled:opacity-60"
          />
          <button type="submit" disabled={!active || !draft.trim()} className="grid h-11 w-11 place-items-center rounded-[10px] bg-paper text-ink disabled:opacity-40" aria-label="Send">
            <SendHorizontal size={18} aria-hidden />
          </button>
        </form>
        <div className="flex items-center justify-between gap-1 px-3 pb-3">
          <div className="flex gap-1">
            {Recognition && (
              <button type="button" onClick={toggleMic} disabled={!active} aria-pressed={listening} className="grid h-11 w-11 place-items-center rounded-[10px] hover:bg-white/5 disabled:opacity-40" aria-label={listening ? 'Stop listening' : 'Speak (microphone)'}>
                {listening ? <MicOff size={19} aria-hidden /> : <Mic size={19} aria-hidden />}
              </button>
            )}
            <button type="button" onClick={() => setKeypad((k) => !k)} disabled={!active} aria-pressed={keypad} className="grid h-11 w-11 place-items-center rounded-[10px] hover:bg-white/5 disabled:opacity-40" aria-label="Keypad">
              <Grid3x3 size={19} aria-hidden />
            </button>
            {speaker.supported && (
              <button type="button" onClick={() => { speaker.setOn((o) => !o); speaker.stop() }} aria-pressed={speaker.on} className="grid h-11 w-11 place-items-center rounded-[10px] hover:bg-white/5" aria-label={speaker.on ? 'Mute HerdCall voice' : 'Read replies aloud'}>
                {speaker.on ? <Volume2 size={19} aria-hidden /> : <VolumeX size={19} aria-hidden />}
              </button>
            )}
          </div>
          <button type="button" onClick={() => call.current?.hangUp()} disabled={!active} className="flex min-h-11 items-center gap-2 rounded-[10px] bg-rust px-4 text-sm font-semibold text-paper disabled:border disabled:border-white/20 disabled:bg-transparent disabled:text-paper/60">
            <PhoneOff size={17} aria-hidden /> Hang up
          </button>
        </div>
      </div>
    </section>
  )
}
