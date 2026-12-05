/**
 * Subsequence match with a score: consecutive and word-start hits rank higher.
 * Returns -1 when `query` is not a subsequence of `text` (case-insensitive).
 */
export function fuzzyScore(query: string, text: string): number {
  const q = query.trim().toLowerCase()
  if (!q) return 0
  const t = text.toLowerCase()
  let score = 0
  let ti = 0
  let streak = 0
  for (const ch of q) {
    if (ch === ' ') continue
    const found = t.indexOf(ch, ti)
    if (found === -1) return -1
    streak = found === ti ? streak + 1 : 0
    const wordStart = found === 0 || t[found - 1] === ' '
    score += 1 + streak * 2 + (wordStart ? 3 : 0) - Math.min(found - ti, 5) * 0.2
    ti = found + 1
  }
  return score
}
