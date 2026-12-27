import type { Schemas } from '../../api/client'

export type Item = Schemas['ItemRead']
export type Topic = { key: string; topic: string; title: string; source: string; items: Item[] }

/**
 * Puts items about the same thing together, most recently active first. Items arrive newest first.
 * A chat message about "#214" joins PR 214 when only one repo is watched, so the number is clear.
 */
export function groupByTopic(items: Item[], sources: { id: string; name: string; kind: string }[]): Topic[] {
  const byId = new Map(sources.map((s) => [s.id, s]))
  const repos = sources.filter((s) => s.kind === 'github')
  const topics = new Map<string, Topic>()
  for (const item of items) {
    const own = byId.get(item.source_id)
    const home = item.topic && own?.kind === 'whatsapp' && repos.length === 1 ? repos[0] : own
    const key = `${home?.id} ${item.topic}`
    let topic = topics.get(key)
    if (!topic) {
      topic = { key, topic: item.topic, title: '', source: home?.name ?? '', items: [] }
      topics.set(key, topic)
    }
    topic.items.push(item)
    if (!topic.title && item.topic && (item.kind === 'pull' || item.kind === 'issue')) topic.title = item.title
  }
  return [...topics.values()]
}

const COUNTED: [string, string, string, string][] = [
  ['message', '', 'message', 'messages'],
  ['pull', 'opened', 'PR opened', 'PRs opened'],
  ['pull', 'merged', 'PR merged', 'PRs merged'],
  ['issue', 'opened', 'issue opened', 'issues opened'],
  ['commit', 'pushed', 'commit', 'commits'],
  ['comment', 'commented', 'comment', 'comments'],
]

/** "2 PRs merged · 5 commits", from the items shown. */
export function summarise(items: Item[]): string {
  return COUNTED.flatMap(([kind, action, one, many]) => {
    const n = items.filter((i) => i.kind === kind && (!action || i.action === action)).length
    return n ? [`${n} ${n === 1 ? one : many}`] : []
  }).join(' · ')
}
