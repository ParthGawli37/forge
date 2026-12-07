export type AutonomyLevel = 'assist' | 'supervised' | 'autonomous'
export const LEVELS: AutonomyLevel[] = ['assist', 'supervised', 'autonomous']

/** What each level means, in the words the runtime enforces (ADR 0033). */
export const LEVEL_TEXT: Record<AutonomyLevel, { label: string; help: string }> = {
  assist: {
    label: 'Assist',
    help: 'FORGE analyses and plans. You approve every change, one at a time.',
  },
  supervised: {
    label: 'Supervised',
    help: 'You approve the planned drafts once, together. Anything final still asks you.',
  },
  autonomous: {
    label: 'Autonomous',
    help: 'FORGE saves drafts on its own and records each one. Anything final still asks you.',
  },
}

/** Plain words for a step's effect. */
export const EFFECT_TEXT: Record<string, string> = {
  read: 'reads only',
  write_reversible: 'saves drafts you can undo',
  write_final: 'final, hard to undo',
  external: 'reaches outside FORGE',
}

const rank = (level: string) => LEVELS.indexOf(level as AutonomyLevel)

export function allowed(level: AutonomyLevel, cap: string): boolean {
  return rank(level) <= rank(cap)
}
