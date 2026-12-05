import { describe, expect, it } from 'vitest'
import { achievementIcon, achievementProgress, newlyEarned, type Achievement } from './achievements'

const a = (id: string, earned: boolean, current = 0, target = 1): Achievement => ({
  id, title: id, detail: '', earned, current, target,
})

describe('achievements', () => {
  it('reports only earned badges not seen before', () => {
    const list = [a('launch', true), a('first-case', true), a('ready-5', false, 2, 5)]
    expect(newlyEarned(list, new Set(['launch'])).map((x) => x.id)).toEqual(['first-case'])
  })
  it('shows progress towards a badge from the server counts', () => {
    expect(achievementProgress(a('ready-5', false, 3, 5))).toBe('3 of 5')
    expect(achievementProgress(a('ready-5', true, 5, 5))).toBe('Earned')
  })
  it('has an icon for every server id and a fallback for new ones', () => {
    expect(achievementIcon('streak-7')).toBe('flame')
    expect(achievementIcon('something-new')).toBe('trophy')
  })
})
