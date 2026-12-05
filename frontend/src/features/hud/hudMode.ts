import { useCallback, useSyncExternalStore } from 'react'

const KEY = 'forge:hud'
const listeners = new Set<() => void>()

/** HUD mode is on unless the user turned it off in this browser. */
function read(): boolean {
  try {
    return localStorage.getItem(KEY) !== 'off'
  } catch {
    return true
  }
}

function subscribe(fn: () => void) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export function useHudMode(): [boolean, (on: boolean) => void] {
  const on = useSyncExternalStore(subscribe, read, () => true)
  const set = useCallback((value: boolean) => {
    try {
      localStorage.setItem(KEY, value ? 'on' : 'off')
    } catch {
      /* storage disabled: the toggle lasts for this page only */
    }
    listeners.forEach((l) => l())
  }, [])
  return [on, set]
}

/**
 * True on devices that should get the light version of the HUD: few CPU cores or little memory
 * (navigator.deviceMemory, Chromium only), or a coarse pointer where tilt makes no sense.
 */
export function isLiteDevice(): boolean {
  if (typeof navigator === 'undefined') return true
  const nav = navigator as Navigator & { deviceMemory?: number }
  const cores = nav.hardwareConcurrency ?? 8
  const memory = nav.deviceMemory ?? 8
  const coarse = typeof window.matchMedia === 'function' && window.matchMedia('(pointer: coarse)').matches
  return cores <= 4 || memory <= 4 || coarse
}

/** Tilt in degrees for a pointer at (x, y) inside a box of size (w, h); max ±`max` degrees. */
export function tiltFor(x: number, y: number, w: number, h: number, max = 4): { rx: number; ry: number } {
  if (w <= 0 || h <= 0) return { rx: 0, ry: 0 }
  const nx = Math.max(-1, Math.min(1, (x / w) * 2 - 1))
  const ny = Math.max(-1, Math.min(1, (y / h) * 2 - 1))
  return { rx: +(-ny * max).toFixed(2) || 0, ry: +(nx * max).toFixed(2) || 0 } // || 0 drops -0
}
