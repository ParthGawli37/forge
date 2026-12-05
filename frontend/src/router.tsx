import { createBrowserRouter, type RouteObject } from 'react-router'
import { AssistantPage } from './features/assistant/AssistantPage'
import { LoginPage, RegisterPage } from './features/auth/AuthPages'
import { ArticlePage, KnowledgePage } from './features/knowledge/KnowledgePage'
import { ProjectPage } from './features/projects/ProjectPage'
import { ProjectsPage } from './features/projects/ProjectsPage'
import { TechniquesPage } from './features/techniques/TechniquesPage'
import { TestCaseEditorPage } from './features/test-cases/TestCaseEditor'
import { AppLayout } from './features/workspaces/Layout'

export const routes: RouteObject[] = [
  { path: '/login', element: <LoginPage /> },
  { path: '/register', element: <RegisterPage /> },
  { path: '/', element: <AppLayout /> },
  {
    path: '/w/:workspaceId',
    element: <AppLayout />,
    children: [
      { index: true, element: <ProjectsPage /> },
      { path: 'projects/:projectId', element: <ProjectPage /> },
      { path: 'projects/:projectId/cases/new', element: <TestCaseEditorPage /> },
      { path: 'projects/:projectId/cases/:caseId', element: <TestCaseEditorPage /> },
      { path: 'assistant', element: <AssistantPage /> },
      { path: 'assistant/:conversationId', element: <AssistantPage /> },
      { path: 'knowledge', element: <KnowledgePage /> },
      { path: 'knowledge/:slug', element: <ArticlePage /> },
      { path: 'design', element: <TechniquesPage /> },
    ],
  },
  { path: '*', element: <p className="center">Page not found.</p> },
]

export const createRouter = () => createBrowserRouter(routes)
