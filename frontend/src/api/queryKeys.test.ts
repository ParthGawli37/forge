import { describe, expect, it } from 'vitest'
import { queryKeys } from './queryKeys'

describe('queryKeys', () => {
  it('starts every workspace-owned key with the workspace id', () => {
    const ws = 'ws-1'
    const keys = [
      queryKeys.projects(ws),
      queryKeys.project(ws, 'p'),
      queryKeys.suites(ws, 'p'),
      queryKeys.testCaseLists(ws, 'p'),
      queryKeys.testCases(ws, 'p', 'all'),
      queryKeys.testCase(ws, 't'),
      queryKeys.members(ws),
      queryKeys.conversations(ws),
      queryKeys.conversation(ws, 'c'),
      queryKeys.preferences(ws),
    ]
    for (const key of keys) expect(key.slice(0, 2)).toEqual(['w', ws])
  })

  it('keeps filtered test-case lists under the invalidation prefix', () => {
    const prefix = queryKeys.testCaseLists('ws', 'p')
    expect(queryKeys.testCases('ws', 'p', 'ready').slice(0, prefix.length)).toEqual([...prefix])
  })
})
