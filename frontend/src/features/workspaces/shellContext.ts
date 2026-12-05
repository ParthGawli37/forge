import { createContext, useContext } from 'react'

/** Actions the signed-in shell offers to pages (palette and capture live in the layout). */
export type ShellActions = { openPalette: () => void; startCapture: () => void }
export const ShellContext = createContext<ShellActions>({ openPalette: () => {}, startCapture: () => {} })
export const useShell = () => useContext(ShellContext)
