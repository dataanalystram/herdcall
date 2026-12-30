// Motion only to explain state (docs/DESIGN.md): a record inks in, the line-state pill pulses on change,
// the 7 am clock ticks to 07:00. Nothing runs under prefers-reduced-motion.
import { gsap } from 'gsap'

export const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

export function inkIn(el) {
  if (!el || reduced()) return
  gsap.fromTo(el, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: 0.45, ease: 'power2.out' })
}

export function pulse(el) {
  if (!el || reduced()) return
  gsap.fromTo(el, { scale: 0.96 }, { scale: 1, duration: 0.3, ease: 'power2.out' })
}

/** Counts a clock face from `from` to 07:00, writing into el.textContent. */
export function tickTo(el, fromMinutes = 6 * 60 + 52, toMinutes = 7 * 60) {
  if (!el) return
  const show = (m) => {
    const h = Math.floor(m / 60)
    el.textContent = `${String(h).padStart(2, '0')}:${String(Math.round(m) % 60).padStart(2, '0')}`
  }
  if (reduced()) return show(toMinutes)
  const o = { m: fromMinutes }
  gsap.to(o, { m: toMinutes, duration: 1.2, ease: 'power2.out', onUpdate: () => show(o.m) })
}
