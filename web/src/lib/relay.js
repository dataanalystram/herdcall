// In-browser stand-in for Twilio Conversation Relay.
// Speaks the exact documented JSON protocol to the same server code a real call uses (/ws/sim -> RelaySession):
//   to server:   setup, prompt {voicePrompt, lang, last}, dtmf {digit}, interrupt {utteranceUntilInterrupt, durationUntilInterruptMs}
//   from server: text {token, last, lang?, interruptible?, preemptible?}, end {handoffData?}
// Docs: https://www.twilio.com/docs/voice/conversationrelay/websocket-messages

export const TEXT_KEYS = new Set(['type', 'token', 'last', 'lang', 'interruptible', 'preemptible'])
export const END_KEYS = new Set(['type', 'handoffData'])

export class ProtocolError extends Error {}

function rid(prefix, n = 32) {
  const hex = '0123456789abcdef'
  let out = prefix
  const buf = new Uint8Array(n)
  ;(globalThis.crypto || { getRandomValues: (a) => a.map(() => Math.floor(Math.random() * 256)) }).getRandomValues(buf)
  for (const b of buf) out += hex[b % 16]
  return out
}

export function makeSetup({ mode = 'log', sessionId = rid('VX'), callSid = rid('CA') } = {}) {
  const outbound = mode === 'brief'
  return {
    type: 'setup',
    sessionId,
    callSid,
    accountSid: 'AC' + '0'.repeat(32),
    parentCallSid: '',
    from: outbound ? '+15550100' : '+353000000000',
    to: outbound ? '+353000000000' : '+15550100',
    forwardedFrom: '',
    callerName: '',
    direction: outbound ? 'outbound-api' : 'inbound',
    callType: 'PSTN',
    callStatus: outbound ? 'IN-PROGRESS' : 'RINGING',
    connectionType: 'initial',
    customParameters: outbound ? { mode: 'brief' } : {},
  }
}

export function makePrompt(text, last = true) {
  const voicePrompt = String(text ?? '').trim()
  if (!voicePrompt) throw new ProtocolError('empty prompt')
  return { type: 'prompt', voicePrompt, lang: 'en-IE', last }
}

export function makeDtmf(digit) {
  const d = String(digit)
  if (!/^[0-9*#]$/.test(d)) throw new ProtocolError(`bad digit ${d}`)
  return { type: 'dtmf', digit: d }
}

export function makeInterrupt(heard, ms) {
  return { type: 'interrupt', utteranceUntilInterrupt: String(heard ?? ''), durationUntilInterruptMs: Math.max(0, Math.round(ms)) }
}

/** Validate one server -> relay frame exactly as Twilio would (unknown fields are error 64107 there). */
export function parseServerFrame(raw) {
  let msg
  try {
    msg = typeof raw === 'string' ? JSON.parse(raw) : raw
  } catch {
    throw new ProtocolError('not JSON')
  }
  if (!msg || typeof msg !== 'object') throw new ProtocolError('not an object')
  if (msg.type === 'text') {
    for (const k of Object.keys(msg)) if (!TEXT_KEYS.has(k)) throw new ProtocolError(`unknown field ${k}`)
    if (typeof msg.token !== 'string') throw new ProtocolError('token must be a string')
    for (const k of ['last', 'interruptible', 'preemptible'])
      if (k in msg && typeof msg[k] !== 'boolean') throw new ProtocolError(`${k} must be boolean`)
    return msg
  }
  if (msg.type === 'end') {
    for (const k of Object.keys(msg)) if (!END_KEYS.has(k)) throw new ProtocolError(`unknown field ${k}`)
    if ('handoffData' in msg && typeof msg.handoffData !== 'string') throw new ProtocolError('handoffData must be a string')
    return msg
  }
  throw new ProtocolError(`unsupported type ${msg.type}`)
}

export function wsUrl(loc = globalThis.location) {
  const proto = loc.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${loc.host}/ws/sim`
}

/**
 * One simulated call. Collects streamed tokens into agent turns, measures round-trip latency
 * (prompt/dtmf sent -> first token back) on the client, and supports barge-in.
 * handlers: { onAgentStart, onAgentToken(textSoFar), onAgentDone(text, latencyMs), onEnd(handoff), onState(state), onWire(dir,msg), onError(err) }
 */
export class SimCall {
  constructor({ url = wsUrl(), mode = 'log', handlers = {}, WebSocketImpl = globalThis.WebSocket } = {}) {
    this.url = url
    this.mode = mode
    this.h = handlers
    this.WS = WebSocketImpl
    this.buffer = ''
    this.speaking = false
    this.sentAt = null
    this.firstTokenAt = null
    this.speakStart = null
    this.state = 'idle'
    this.ended = false
  }

  _state(s) {
    this.state = s
    this.h.onState?.(s)
  }

  start() {
    this._state('ringing')
    const ws = new this.WS(this.url)
    this.ws = ws
    ws.onopen = () => {
      this.sentAt = performance.now()
      this._send(makeSetup({ mode: this.mode }))
      this._state('thinking')
    }
    ws.onmessage = (ev) => this._onFrame(ev.data)
    ws.onerror = () => this.h.onError?.(new Error('connection error'))
    ws.onclose = (ev) => {
      if (!this.ended) {
        this.ended = true
        this._state('ended')
        this.h.onEnd?.(ev.code === 1013 ? { reason: 'busy' } : null)
      }
    }
    return this
  }

  _send(msg) {
    if (!this.ws || this.ws.readyState !== 1) return false
    this.ws.send(JSON.stringify(msg))
    this.h.onWire?.('out', msg)
    return true
  }

  _onFrame(raw) {
    let msg
    try {
      msg = parseServerFrame(raw)
    } catch (err) {
      this.h.onError?.(err)
      return
    }
    this.h.onWire?.('in', msg)
    if (msg.type === 'end') {
      this.ended = true
      let handoff = null
      if (msg.handoffData) {
        try {
          handoff = JSON.parse(msg.handoffData)
        } catch {
          handoff = { raw: msg.handoffData }
        }
      }
      this._state('ended')
      this.h.onEnd?.(handoff)
      this.ws.close()
      return
    }
    if (!this.speaking) {
      this.speaking = true
      this.firstTokenAt = performance.now()
      this.speakStart = this.firstTokenAt
      this.buffer = ''
      this._state('speaking')
      this.h.onAgentStart?.()
    }
    this.buffer += msg.token
    this.h.onAgentToken?.(this.buffer)
    if (msg.last) {
      const latency = this.sentAt != null ? Math.round(this.firstTokenAt - this.sentAt) : null
      this.speaking = false
      this.sentAt = null
      this.h.onAgentDone?.(this.buffer, latency)
      this._state('listening')
    }
  }

  /** Caller says something. If the agent is mid-reply, barge in first (interrupt with what was heard so far). */
  say(text) {
    if (this.ended) return false
    if (this.speaking) this.interrupt()
    const msg = makePrompt(text)
    this.sentAt = performance.now()
    this._state('thinking')
    return this._send(msg)
  }

  press(digit) {
    if (this.ended) return false
    if (this.speaking) this.interrupt()
    const msg = makeDtmf(digit)
    this.sentAt = performance.now()
    return this._send(msg)
  }

  interrupt() {
    if (!this.speaking) return false
    const heard = this.buffer
    const ms = performance.now() - (this.speakStart ?? performance.now())
    this.speaking = false
    this.h.onAgentDone?.(heard, null, true)
    return this._send(makeInterrupt(heard, ms))
  }

  hangUp() {
    if (this.ws && !this.ended) {
      this.ended = true
      this.ws.close(1000)
      this._state('ended')
      this.h.onEnd?.(null)
    }
  }
}
