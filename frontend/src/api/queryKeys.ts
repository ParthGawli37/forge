/**
 * Every workspace-owned query key starts with the workspace id, so switching workspace can never
 * show data cached for another workspace.
 */
export const queryKeys = {
  me: ['me'] as const,
  projects: (workspaceId: string) => ['w', workspaceId, 'projects'] as const,
  project: (workspaceId: string, projectId: string) =>
    ['w', workspaceId, 'projects', projectId] as const,
  suites: (workspaceId: string, projectId: string) =>
    ['w', workspaceId, 'projects', projectId, 'suites'] as const,
  /** Prefix of every filtered test-case list in a project; invalidate this after a write. */
  testCaseLists: (workspaceId: string, projectId: string) =>
    ['w', workspaceId, 'projects', projectId, 'test-cases'] as const,
  testCases: (workspaceId: string, projectId: string, status: string) =>
    ['w', workspaceId, 'projects', projectId, 'test-cases', status] as const,
  testCase: (workspaceId: string, testCaseId: string) =>
    ['w', workspaceId, 'test-cases', testCaseId] as const,
  members: (workspaceId: string) => ['w', workspaceId, 'members'] as const,
  conversations: (workspaceId: string) => ['w', workspaceId, 'conversations'] as const,
  conversation: (workspaceId: string, conversationId: string) =>
    ['w', workspaceId, 'conversations', conversationId] as const,
  preferences: (workspaceId: string) => ['w', workspaceId, 'preferences'] as const,
  runs: (workspaceId: string) => ['w', workspaceId, 'runs'] as const,
  run: (workspaceId: string, runId: string) => ['w', workspaceId, 'runs', runId] as const,
  // The knowledge base is global reference content, the same for every workspace.
  knowledgeArticles: ['knowledge', 'articles'] as const,
  knowledgeArticle: (slug: string) => ['knowledge', 'articles', slug] as const,
  knowledgeSearch: (q: string) => ['knowledge', 'search', q] as const,
}
