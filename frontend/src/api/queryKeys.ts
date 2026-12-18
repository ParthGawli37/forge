/**
 * Every workspace-owned query key starts with the workspace id, so switching workspace can never
 * show data cached for another workspace.
 */
export const queryKeys = {
  me: ['me'] as const,
  authMethods: ['auth-methods'] as const,
  projects: (workspaceId: string) => ['w', workspaceId, 'projects'] as const,
  overview: (workspaceId: string) => ['w', workspaceId, 'reports', 'overview'] as const,
  report: (workspaceId: string, projectId: string) =>
    ['w', workspaceId, 'projects', projectId, 'report'] as const,
  flaky: (workspaceId: string, projectId: string) =>
    ['w', workspaceId, 'projects', projectId, 'flaky-tests'] as const,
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
  /** Prefix of every activity query (timeline, summaries, progress, time entries). */
  activityAll: (workspaceId: string) => ['w', workspaceId, 'activity'] as const,
  activity: (workspaceId: string, userId: string, projectId: string) =>
    ['w', workspaceId, 'activity', 'events', userId, projectId] as const,
  activitySummary: (workspaceId: string, userId: string, projectId: string, tz: string) =>
    ['w', workspaceId, 'activity', 'summary', userId, projectId, tz] as const,
  progress: (workspaceId: string, tz: string) => ['w', workspaceId, 'activity', 'progress', tz] as const,
  timeEntries: (workspaceId: string) => ['w', workspaceId, 'activity', 'time-entries'] as const,
  timeCategories: (workspaceId: string) => ['w', workspaceId, 'activity', 'categories'] as const,
  testRuns: (workspaceId: string, projectId: string) =>
    ['w', workspaceId, 'projects', projectId, 'test-runs'] as const,
  testRun: (workspaceId: string, testRunId: string) => ['w', workspaceId, 'test-runs', testRunId] as const,
  /** Prefix of every filtered defect list in a project; invalidate this after a write. */
  defectLists: (workspaceId: string, projectId: string) =>
    ['w', workspaceId, 'projects', projectId, 'defects'] as const,
  defects: (workspaceId: string, projectId: string, filter: string) =>
    ['w', workspaceId, 'projects', projectId, 'defects', filter] as const,
  defect: (workspaceId: string, defectId: string) => ['w', workspaceId, 'defects', defectId] as const,
  /** Prefix of every Learning Lab query (missions, one mission, skill progress). */
  learning: (workspaceId: string) => ['w', workspaceId, 'learning'] as const,
  mission: (workspaceId: string, missionId: string) => ['w', workspaceId, 'learning', 'missions', missionId] as const,
  /** Prefix of every document query in a workspace (lists, details, passages, search). */
  documentsAll: (workspaceId: string) => ['w', workspaceId, 'documents'] as const,
  documents: (workspaceId: string, projectId: string) => ['w', workspaceId, 'documents', 'project', projectId] as const,
  documentPassages: (workspaceId: string, documentId: string, version: number) =>
    ['w', workspaceId, 'documents', documentId, 'passages', version] as const,
  documentSearch: (workspaceId: string, projectId: string, q: string) =>
    ['w', workspaceId, 'documents', 'search', projectId, q] as const,
  providers: (workspaceId: string) => ['w', workspaceId, 'providers'] as const,
  actors: (workspaceId: string) => ['w', workspaceId, 'actors'] as const,
  actorTokens: (workspaceId: string, actorId: string) =>
    ['w', workspaceId, 'actors', actorId, 'tokens'] as const,
  actorPermissions: (workspaceId: string, actorId: string) =>
    ['w', workspaceId, 'actors', actorId, 'permissions'] as const,
  providerKinds: (workspaceId: string) => ['w', workspaceId, 'providers', 'kinds'] as const,
  providerUsage: (workspaceId: string) => ['w', workspaceId, 'providers', 'usage'] as const,
  // The knowledge base is global reference content, the same for every workspace.
  knowledgeArticles: ['knowledge', 'articles'] as const,
  knowledgeArticle: (slug: string) => ['knowledge', 'articles', slug] as const,
  knowledgeSearch: (q: string) => ['knowledge', 'search', q] as const,
}
