import { createBrowserRouter, type RouteObject } from 'react-router'
import { AssistantPage } from './features/assistant/AssistantPage'
import { AccountPage, LoginPage, RegisterPage } from './features/auth/AuthPages'
import { DashboardPage } from './features/dashboard/DashboardPage'
import { ArticlePage, KnowledgePage } from './features/knowledge/KnowledgePage'
import { DocumentsPage } from './features/documents/DocumentsPage'
import { FlakyPage } from './features/flaky/FlakyPage'
import { ProjectPage } from './features/projects/ProjectPage'
import { ProjectsPage } from './features/projects/ProjectsPage'
import { RunPage, RunsPage } from './features/runs/RunsPage'
import { ActivityPage } from './features/activity/ActivityPage'
import { TransferPage } from './features/transfer/TransferPage'
import { ComputerPage } from './features/computer/ComputerPage'
import { ActorsPage } from './features/actors/ActorsPage'
import { TodayPage } from './features/today/TodayPage'
import { TechniquesPage } from './features/techniques/TechniquesPage'
import { DefectPage, DefectsPage, DraftReviewPage, NewDefectPage } from './features/defects/DefectPages'
import { LearningPage, MissionPage } from './features/learning/LearningPages'
import { ReportPage } from './features/reports/ReportPage'
import { TestRunPage, TestRunsPage } from './features/test-runs/TestRunPages'
import { TestCaseEditorPage } from './features/test-cases/TestCaseEditor'
import { AppLayout } from './features/workspaces/Layout'

export const routes: RouteObject[] = [
  { path: '/login', element: <LoginPage /> },
  { path: '/register', element: <RegisterPage /> },
  { path: '/account', element: <AccountPage /> },
  { path: '/', element: <AppLayout /> },
  {
    path: '/w/:workspaceId',
    element: <AppLayout />,
    children: [
      { index: true, element: <TodayPage /> },
      { path: 'dashboard', element: <DashboardPage /> },
      { path: 'projects', element: <ProjectsPage /> },
      { path: 'projects/:projectId', element: <ProjectPage /> },
      { path: 'projects/:projectId/cases/new', element: <TestCaseEditorPage /> },
      { path: 'projects/:projectId/transfer', element: <TransferPage /> },
      { path: 'projects/:projectId/report', element: <ReportPage /> },
      { path: 'projects/:projectId/flaky', element: <FlakyPage /> },
      { path: 'projects/:projectId/documents', element: <DocumentsPage /> },
      { path: 'projects/:projectId/defects', element: <DefectsPage /> },
      { path: 'projects/:projectId/defects/new', element: <NewDefectPage /> },
      { path: 'projects/:projectId/defects/drafts', element: <DraftReviewPage /> },
      { path: 'projects/:projectId/defects/:defectId', element: <DefectPage /> },
      { path: 'projects/:projectId/test-runs', element: <TestRunsPage /> },
      { path: 'projects/:projectId/test-runs/:testRunId', element: <TestRunPage /> },
      { path: 'projects/:projectId/cases/:caseId', element: <TestCaseEditorPage /> },
      { path: 'assistant', element: <AssistantPage /> },
      { path: 'assistant/:conversationId', element: <AssistantPage /> },
      { path: 'knowledge', element: <KnowledgePage /> },
      { path: 'knowledge/:slug', element: <ArticlePage /> },
      { path: 'learn', element: <LearningPage /> },
      { path: 'learn/:missionId', element: <MissionPage /> },
      { path: 'design', element: <TechniquesPage /> },
      { path: 'runs', element: <RunsPage /> },
      { path: 'runs/:runId', element: <RunPage /> },
      { path: 'activity', element: <ActivityPage /> },
      { path: 'computer', element: <ComputerPage /> },
      { path: 'actors', element: <ActorsPage /> },
    ],
  },
  { path: '*', element: <p className="center">Page not found.</p> },
]

export const createRouter = () => createBrowserRouter(routes)
