import { useEffect, useMemo } from 'react'
import { nextStreak, type Streak } from './stats'

const localDate = (d = new Date()) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

function read(key: string): Streak | null {
  try {
    return JSON.parse(localStorage.getItem(key) ?? 'null') as Streak | null
  } catch {
    return null
  }
}

/** Daily visit streak, kept in this browser only (no server state, nothing personal stored). */
export function useStreak(userId: string): number {
  const key = `forge:streak:${userId}`
  const streak = useMemo(() => nextStreak(read(key), localDate()), [key])
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(streak))
    } catch {
      /* storage may be disabled; the streak just restarts */
    }
  }, [key, streak])
  return streak.count
}
