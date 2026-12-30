import { describe, it, expect } from 'vitest'
import { toolLine, liveReducer, initialLive, percentile } from './live.js'

const run = (events) => events.reduce(liveReducer, initialLive)

describe('live call reducer (SSE events)', () => {
  it('follows one call: turns, wire, interrupt, latency, end', () => {
    const s = run([
      { type: 'call_started', call_id: 7, channel: 'phone', direction: 'inbound' },
      { type: 'wire', call_id: 7, dir: 'in', msg: { type: 'setup' } },
      { type: 'turn', call_id: 7, turn_id: 1, role: 'agent', text: 'Hello' },
      { type: 'turn', call_id: 99, turn_id: 2, role: 'agent', text: 'other call' },
      { type: 'interrupted', call_id: 7, turn_id: 1, heard: 'Hel' },
      { type: 'latency', call_id: 7, turn_ms: 120 },
      { type: 'call_ended', call_id: 7 },
    ])
    expect(s.turns).toHaveLength(1)
    expect(s.turns[0]).toMatchObject({ interrupted: true, heard: 'Hel' })
    expect(s.wire).toHaveLength(1)
    expect(s.latency[0].turn).toBe(120)
    expect(s.status).toBe('ended')
  })
  it('a draft carries the human summary (no internal product ids)', () => {
    const s = run([{ type: 'draft', kind: 'treatment', slots: { product: 'pen_strep' }, revision: 1, summary: 'Cow 52 · Pen & Strep · 30 ml' }])
    expect(s.draft.summary).toBe('Cow 52 · Pen & Strep · 30 ml')
  })

  it('a draft waits for yes and clears on record', () => {
    let s = run([{ type: 'call_started', call_id: 1 }, { type: 'draft', kind: 'treatment', slots: { animal: 52 }, revision: 1 }])
    expect(s.draft.kind).toBe('treatment')
    s = liveReducer(s, { type: 'record', call_id: 1 })
    expect(s.draft).toBeNull()
  })
  it('wire log is capped', () => {
    const evs = [{ type: 'call_started', call_id: 1 }, ...Array.from({ length: 200 }, () => ({ type: 'wire', call_id: 1, dir: 'out', msg: {} }))]
    expect(run(evs).wire.length).toBe(80)
  })
  it('reset clears the view', () => {
    expect(run([{ type: 'call_started', call_id: 1 }, { type: 'reset' }])).toEqual(initialLive)
  })
  it('percentile', () => {
    expect(percentile([30, 10, 20, null], 0.5)).toBe(20)
    expect(percentile([], 0.5)).toBeNull()
  })
})

import { liveReducer as r2, initialLive as i2 } from './live.js'
import { test as t2, expect as e2 } from 'vitest'
t2('tool events land in the protocol log', () => {
  let s = r2(i2, { type: 'call_started', call_id: 7, channel: 'simulator', direction: 'inbound' })
  s = r2(s, { type: 'tool', call_id: 7, name: 'llm_tool_calls', brain: 'groq', calls: [{ tool: 'query_status', args: { animal: '44' } }] })
  s = r2(s, { type: 'tool', call_id: 8, name: 'nlu' })
  e2(s.wire.length).toBe(1)
  e2(s.wire[0].dir).toBe('tool')
  e2(s.wire[0].msg.name).toBe('llm_tool_calls')
})

describe('toolLine', () => {
  it('reads model calls, closed-question rules and the label maths in plain words', () => {
    expect(toolLine({ name: 'llm_tool_calls', brain: 'groq', ms: 412, calls: [{ tool: 'query_status', args: { animal: '44' } }] })).toBe('groq 412 ms: query_status(animal=44)')
    expect(toolLine({ name: 'nlu', brain: 'rules:closed', intent: 'confirm', slots: {} })).toBe('closed question → rules only: confirm()')
    expect(toolLine({ name: 'compute_withdrawal', product: 'Pen & Strep', meat_clear_on: '2027-01-20' })).toContain('meat clear 2027-01-20')
    expect(toolLine({ name: 'unknown_product', spoken: 'Zactran' })).toContain('Zactran')
  })
})
