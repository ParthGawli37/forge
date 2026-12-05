import { useEffect, useRef, useState, useSyncExternalStore } from 'react'

const QUERY = '(prefers-reduced-motion: reduce)'

function subscribe(onChange: () => void) {
  if (typeof window.matchMedia !== 'function') return () => {}
  const mq = window.matchMedia(QUERY)
  mq.addEventListener('change', onChange)
  return () => mq.removeEventListener('change', onChange)
}

/** True when the user asked the OS for less motion. Treated as reduced where it can't be read. */
export function prefersReducedMotion(): boolean {
  if (typeof window.matchMedia !== 'function') return true
  return window.matchMedia(QUERY).matches
}

export function useReducedMotion(): boolean {
  return useSyncExternalStore(subscribe, prefersReducedMotion, () => true)
}

/** Animates a number from its previous value to `target`; jumps straight there under reduced motion. */
export function useCountUp(target: number, durationMs = 900): number {
  const reduced = useReducedMotion()
  const [value, setValue] = useState(0)
  const shown = useRef(0)
  useEffect(() => {
    if (reduced || typeof requestAnimationFrame !== 'function') return
    let frame = 0
    const start = performance.now()
    const from = shown.current
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs)
      const next = Math.round(from + (target - from) * (1 - Math.pow(1 - t, 3)))
      shown.current = next
      setValue(next)
      if (t < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [target, durationMs, reduced])
  return reduced ? target : value
}

/** Types `text` out character by character (a console readout); instant under reduced motion. */
export function useTyped(text: string, msPerChar = 18): string {
  const reduced = useReducedMotion()
  const [state, setState] = useState({ text, n: 0 })
  if (state.text !== text) setState({ text, n: 0 }) // restart for new text (render-time reset)
  useEffect(() => {
    if (reduced || typeof window.setInterval !== 'function') return
    const id = window.setInterval(() => {
      setState((s) => (s.n >= s.text.length ? s : { ...s, n: s.n + 1 }))
    }, msPerChar)
    return () => window.clearInterval(id)
  }, [text, msPerChar, reduced])
  return reduced ? text : text.slice(0, state.n)
}
