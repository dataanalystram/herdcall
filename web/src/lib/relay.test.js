import { describe, it, expect, vi } from 'vitest'
import { makeSetup, makePrompt, makeDtmf, makeInterrupt, parseServerFrame, ProtocolError, SimCall, TEXT_KEYS } from './relay.js'

describe('Conversation Relay messages the simulator sends', () => {
  it('setup has the documented fields and a mode only for the 7am call', () => {
    const s = makeSetup()
    for (const k of ['type', 'sessionId', 'callSid', 'accountSid', 'from', 'to', 'direction', 'customParameters', 'connectionType'])
      expect(s).toHaveProperty(k)
    expect(s.type).toBe('setup')
    expect(s.sessionId).toMatch(/^VX[0-9a-f]{32}$/)
    expect(s.customParameters).toEqual({})
    const b = makeSetup({ mode: 'brief' })
    expect(b.customParameters).toEqual({ mode: 'brief' }) // the server builds the script, never the browser
    expect(b.direction).toBe('outbound-api')
  })
  it('prompt is {type, voicePrompt, lang, last}', () => {
    expect(makePrompt(' yes ')).toEqual({ type: 'prompt', voicePrompt: 'yes', lang: 'en-IE', last: true })
    expect(() => makePrompt('   ')).toThrow(ProtocolError)
  })
  it('dtmf only takes keypad digits', () => {
    expect(makeDtmf(1)).toEqual({ type: 'dtmf', digit: '1' })
    expect(() => makeDtmf('12')).toThrow(ProtocolError)
    expect(() => makeDtmf('a')).toThrow(ProtocolError)
  })
  it('interrupt carries an integer duration', () => {
    expect(makeInterrupt('Thirty mils', 812.7)).toEqual({ type: 'interrupt', utteranceUntilInterrupt: 'Thirty mils', durationUntilInterruptMs: 813 })
  })
})

describe('server frames are validated like Twilio would', () => {
  it('accepts documented text and end frames', () => {
    expect(parseServerFrame('{"type":"text","token":"Hi","last":true}').token).toBe('Hi')
    expect(parseServerFrame({ type: 'text', token: 'x', lang: 'en-IE', interruptible: true, preemptible: false }).type).toBe('text')
    expect(parseServerFrame({ type: 'end', handoffData: '{"reason":"vet"}' }).type).toBe('end')
  })
  it.each([
    [{ type: 'text', token: 'x', extra: 1 }],
    [{ type: 'text' }],
    [{ type: 'text', token: 'x', last: 'yes' }],
    [{ type: 'end', handoffData: { reason: 'vet' } }],
    [{ type: 'speak', token: 'x' }],
    ['not json'],
  ])('rejects %j', (bad) => {
    expect(() => parseServerFrame(bad)).toThrow(ProtocolError)
  })
  it('text keys match the server schema', () => {
    expect([...TEXT_KEYS].sort()).toEqual(['interruptible', 'lang', 'last', 'preemptible', 'token', 'type'])
  })
})

class FakeWS {
  static last
  constructor(url) {
    this.url = url
    this.sent = []
    this.readyState = 0
    FakeWS.last = this
    queueMicrotask(() => {
      this.readyState = 1
      this.onopen?.()
    })
  }
  send(s) {
    this.sent.push(JSON.parse(s))
  }
  close() {
    this.readyState = 3
  }
  emit(msg) {
    this.onmessage?.({ data: JSON.stringify(msg) })
  }
}

describe('SimCall', () => {
  it('sends setup on open, assembles streamed tokens, measures latency, barges in', async () => {
    const done = vi.fn()
    const states = []
    const call = new SimCall({ url: 'ws://x/ws/sim', WebSocketImpl: FakeWS, handlers: { onAgentDone: done, onState: (s) => states.push(s) } }).start()
    await Promise.resolve()
    const ws = FakeWS.last
    expect(ws.sent[0].type).toBe('setup')
    ws.emit({ type: 'text', token: 'Hello ', last: false })
    ws.emit({ type: 'text', token: 'Ram.', last: true })
    expect(done).toHaveBeenCalledWith('Hello Ram.', expect.any(Number))
    expect(states).toContain('speaking')
    ws.emit({ type: 'text', token: 'Thirty mils Pen and Strep ', last: false })
    call.say('no, forty')
    const [intr, prompt] = ws.sent.slice(-2)
    expect(intr).toEqual({ type: 'interrupt', utteranceUntilInterrupt: 'Thirty mils Pen and Strep ', durationUntilInterruptMs: expect.any(Number) })
    expect(prompt).toEqual({ type: 'prompt', voicePrompt: 'no, forty', lang: 'en-IE', last: true })
  })
  it('end with handoffData surfaces the vet summary', async () => {
    const onEnd = vi.fn()
    new SimCall({ url: 'ws://x', WebSocketImpl: FakeWS, handlers: { onEnd } }).start()
    await Promise.resolve()
    FakeWS.last.emit({ type: 'end', handoffData: JSON.stringify({ reason: 'vet', summary: 'Cow 52, mastitis' }) })
    expect(onEnd).toHaveBeenCalledWith({ reason: 'vet', summary: 'Cow 52, mastitis' })
  })
  it('a malformed server frame is reported, not acted on', async () => {
    const onError = vi.fn()
    const onAgentToken = vi.fn()
    new SimCall({ url: 'ws://x', WebSocketImpl: FakeWS, handlers: { onError, onAgentToken } }).start()
    await Promise.resolve()
    FakeWS.last.emit({ type: 'text', token: 'x', foo: 1 })
    expect(onError).toHaveBeenCalled()
    expect(onAgentToken).not.toHaveBeenCalled()
  })
  it('keypad press sends dtmf', async () => {
    const call = new SimCall({ url: 'ws://x', WebSocketImpl: FakeWS }).start()
    await Promise.resolve()
    call.press('1')
    expect(FakeWS.last.sent.at(-1)).toEqual({ type: 'dtmf', digit: '1' })
  })
})
