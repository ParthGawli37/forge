import { useEffect, useMemo } from 'react'
import { useFx } from '../../components/fx/fxContext'
import { achievementsFor, newlyEarned } from './achievements'
import type { WorkspaceStats } from './stats'

function readSeen(key: string): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(key) ?? '[]') as string[])
  } catch {
    return new Set()
  }
}

/** Achievements for the dashboard; celebrates newly earned ones once, after data has loaded. */
export function useAchievements(userId: string, stats: WorkspaceStats, streak: number, ready: boolean) {
  const fx = useFx()
  const list = useMemo(() => achievementsFor(stats, streak), [stats, streak])
  const earnedKey = list.filter((a) => a.earned).map((a) => a.id).join(',')
  useEffect(() => {
    if (!ready) return
    const key = `forge:achievements:${userId}`
    const seen = readSeen(key)
    const fresh = newlyEarned(list, seen)
    if (!fresh.length) return
    fresh.forEach((a) => seen.add(a.id))
    try {
      localStorage.setItem(key, JSON.stringify([...seen]))
    } catch {
      /* storage disabled: the badge may be celebrated again next visit */
    }
    fx.celebrate(
      fresh.length === 1 ? `Achievement unlocked · ${fresh[0].title}` : `${fresh.length} achievements unlocked · ${fresh.map((a) => a.title).join(', ')}`,
    )
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run when the earned set changes
  }, [earnedKey, ready, userId])
  return list
}
