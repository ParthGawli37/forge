/**
 * Hands a picked file from the quick start to the import page it opens. Kept in memory only:
 * a File cannot go in the URL, and nothing should be uploaded before the user has seen the
 * preview. A reload loses it, which is safe; the page then simply asks for the file again.
 */
let pending: { key: string; file: File } | null = null

export const handoffKey = (kind: 'cases' | 'playwright', projectId: string) => `${kind}:${projectId}`

export function handOff(key: string, file: File): void {
  pending = { key, file }
}

/** The file waiting for this page, if any. Reading it does not use it up (safe in render). */
export function peekHandoff(key: string): File | null {
  return pending && pending.key === key ? pending.file : null
}

/** Forgets the file once the page has taken it, so a later visit starts clean. */
export function clearHandoff(key: string): void {
  if (pending?.key === key) pending = null
}
