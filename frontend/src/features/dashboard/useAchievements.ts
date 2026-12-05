import { useEffect } from 'react'
import { useFx } from '../../components/fx/fxContext'
import { newlyEarned, type Achievement } from './achievements'

function readSeen(key: string): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(key) ?? '[]') as string[])
  } catch {
    return new Set()
  }
}

/** Celebrates badges the server says are newly earned, once per browser. */
export function useAchievements(userId: string, list: Achievement[] | undefined) {
  const fx = useFx()
  const earnedKey = list?.filter((a) => a.earned).map((a) => a.id).join(',') ?? ''
  useEffect(() => {
    if (!list) return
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
  }, [earnedKey, userId])
  return list ?? []
}
