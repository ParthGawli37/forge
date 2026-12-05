import { createContext, useContext } from 'react'

export type Fx = {
  /** Shows a short message in the live region. */
  toast: (message: string) => void
  /** A toast plus a burst of confetti (the burst is skipped under reduced motion). */
  celebrate: (message: string) => void
}

const noop: Fx = { toast: () => {}, celebrate: () => {} }
export const FxContext = createContext<Fx>(noop)
export const useFx = () => useContext(FxContext)
