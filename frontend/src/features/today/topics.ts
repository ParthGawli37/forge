import type { Schemas } from '../../api/client'

export type Item = Schemas['ItemRead']
export type Topic = { key: string; topic: string; title: string; source: string; items: Item[] }

/** Puts items about the same thing together, most recently active first. Items arrive newest first. */
export function groupByTopic(items: Item[], sources: { id: string; name: string }[]): Topic[] {
  const names = new Map(sources.map((s) => [s.id, s.name]))
  const topics = new Map<string, Topic>()
  for (const item of items) {
    const key = item.topic ? `${item.source_id} ${item.topic}` : item.source_id
    let topic = topics.get(key)
    if (!topic) {
      topic = { key, topic: item.topic, title: '', source: names.get(item.source_id) ?? '', items: [] }
      topics.set(key, topic)
    }
    topic.items.push(item)
    if (!topic.title && item.topic && (item.kind === 'pull' || item.kind === 'issue')) topic.title = item.title
  }
  return [...topics.values()]
}

const COUNTED: [string, string, string, string][] = [
  ['pull', 'opened', 'PR opened', 'PRs opened'],
  ['pull', 'merged', 'PR merged', 'PRs merged'],
  ['issue', 'opened', 'issue opened', 'issues opened'],
  ['commit', 'pushed', 'commit', 'commits'],
  ['comment', 'commented', 'comment', 'comments'],
]

/** "2 PRs merged · 5 commits", from the items shown. */
export function summarise(items: Item[]): string {
  return COUNTED.flatMap(([kind, action, one, many]) => {
    const n = items.filter((i) => i.kind === kind && i.action === action).length
    return n ? [`${n} ${n === 1 ? one : many}`] : []
  }).join(' · ')
}
