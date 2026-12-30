import { describe, it, expect, vi } from 'vitest'
import { ensureSession } from './api.js'

describe('ensureSession', () => {
  it('asks the server once per page load, so parallel first requests share one demo herd', async () => {
    const f = vi.fn(async () => ({ ok: true, json: async () => ({ per_visitor: true }) }))
    const [a, b] = await Promise.all([ensureSession(f), ensureSession(f)])
    expect(f).toHaveBeenCalledTimes(1)
    expect(a).toEqual({ per_visitor: true })
    expect(b).toBe(a)
  })
})
