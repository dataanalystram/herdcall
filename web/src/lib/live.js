// Reducer for the live call view, fed by Server-Sent Events from /api/events (same bus the phone line uses).
export const initialLive = { callId: null, channel: null, direction: null, turns: [], wire: [], partial: '', latency: [], status: 'idle', handoff: null, sms: [], draft: null }

const MAX_WIRE = 80

export function liveReducer(state, ev) {
  switch (ev.type) {
    case 'call_started':
      return { ...initialLive, callId: ev.call_id, channel: ev.channel, direction: ev.direction, status: 'live', latency: state.latency.slice(-30) }
    case 'turn':
      if (state.callId != null && ev.call_id !== state.callId) return state
      return { ...state, partial: '', turns: [...state.turns, { id: ev.turn_id, role: ev.role, text: ev.text, latency: ev.latency_ms, via: ev.via }] }
    case 'partial':
      return ev.call_id === state.callId ? { ...state, partial: ev.text } : state
    case 'interrupted':
      return { ...state, turns: state.turns.map((t) => (t.id === ev.turn_id ? { ...t, interrupted: true, heard: ev.heard } : t)) }
    case 'wire':
      if (state.callId != null && ev.call_id !== state.callId) return state
      return { ...state, wire: [...state.wire, { dir: ev.dir, msg: ev.msg, at: Date.now() }].slice(-MAX_WIRE) }
    case 'tool': {
      // what the model called and what deterministic code computed, interleaved with the wire frames
      if (state.callId != null && ev.call_id !== state.callId) return state
      const { type, call_id, ...rest } = ev
      return { ...state, wire: [...state.wire, { dir: 'tool', msg: rest, at: Date.now() }].slice(-MAX_WIRE) }
    }
    case 'latency':
      return { ...state, latency: [...state.latency, { turn: ev.turn_ms, nlu: ev.nlu_ms, brain: ev.brain, call: ev.call_id }].slice(-40) }
    case 'draft':
      return { ...state, draft: { kind: ev.kind, slots: ev.slots, revision: ev.revision, summary: ev.summary } }
    case 'record':
      return { ...state, draft: null }
    case 'sms':
      return { ...state, sms: [...state.sms, { body: ev.body, status: ev.status }] }
    case 'handoff':
      return { ...state, handoff: ev.stage }
    case 'silence':
      return { ...state, turns: [...state.turns, { id: `s${Date.now()}`, role: 'system', text: `silence ${ev.waited_s}s (${ev.stage})` }] }
    case 'call_ended':
      return ev.call_id === state.callId ? { ...state, status: 'ended', handoff: ev.handoff ? 'requested' : state.handoff } : state
    case 'reset':
      return { ...initialLive }
    default:
      return state
  }
}

export function percentile(values, p) {
  const v = values.filter((x) => typeof x === 'number').sort((a, b) => a - b)
  if (!v.length) return null
  return v[Math.min(v.length - 1, Math.floor(p * v.length))]
}

/** One readable line for a tool event in the protocol log (the raw JSON stays one click away). */
export function toolLine(msg) {
  const args = (o) => Object.entries(o || {}).filter(([, v]) => v != null && v !== '').map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : v}`).join(', ')
  switch (msg.name) {
    case 'llm_tool_calls':
      return `${msg.brain}${msg.ms != null ? ` ${msg.ms} ms` : ''}: ${(msg.calls || []).map((c) => `${c.tool}(${args(c.args)})`).join(' + ') || 'no tool'}`
    case 'nlu':
      return `${msg.brain === 'rules:closed' ? 'closed question → rules only' : `labelled by ${msg.brain}`}: ${msg.intent}(${args(msg.slots)})`
    case 'compute_withdrawal':
      return `withdrawal from the HPRA label table: ${msg.product}${msg.meat_clear_on ? ` · meat clear ${msg.meat_clear_on}` : ''}${msg.milk_clear_at ? ` · milk label date ${msg.milk_clear_at.slice(0, 16).replace('T', ' ')}` : ''}${msg.basis ? ` · ${msg.basis}` : ''}`
    case 'ask_product_form':
      return `brand comes in several forms, asking: ${(msg.options || []).join(' or ')}`
    case 'unknown_product':
      return `not on the verified label list, won't guess: ${msg.spoken}`
    default: {
      const { name, ...rest } = msg
      return `${name}${Object.keys(rest).length ? `: ${args(rest)}` : ''}`
    }
  }
}
