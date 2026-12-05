import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react'
import { FxContext } from './fxContext'
import { burst } from './confetti'
import { prefersReducedMotion } from './motion'

type Toast = { id: number; message: string }
let nextId = 1

/** Toasts and celebrations for the signed-in shell. */
export function FxProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const canvas = useRef<HTMLCanvasElement>(null)

  const toast = useCallback((message: string) => {
    const id = nextId++
    setToasts((t) => [...t.slice(-2), { id, message }])
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 3800)
  }, [])

  const celebrate = useCallback(
    (message: string) => {
      toast(message)
      if (canvas.current && !prefersReducedMotion()) burst(canvas.current)
    },
    [toast],
  )

  const value = useMemo(() => ({ toast, celebrate }), [toast, celebrate])
  return (
    <FxContext.Provider value={value}>
      {children}
      <canvas ref={canvas} className="fx-canvas" aria-hidden="true" />
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className="toast">
            {t.message}
          </div>
        ))}
      </div>
    </FxContext.Provider>
  )
}
