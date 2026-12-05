import type { Schemas } from '../../api/client'

export type DefectStatus = Schemas['DefectStatus']
export type Severity = Schemas['DefectSeverity']

export const SEVERITIES: Severity[] = ['critical', 'major', 'minor', 'trivial']
export const PRIORITIES: Schemas['Priority'][] = ['critical', 'high', 'medium', 'low']

export const STATUS_LABEL: Record<DefectStatus, string> = {
  draft: 'Draft',
  new: 'New',
  open: 'Open',
  in_progress: 'In progress',
  fixed: 'Fixed',
  verified: 'Verified',
  closed: 'Closed',
  rejected: 'Rejected',
  deferred: 'Deferred',
}

/** The button text for moving a defect to a state. */
export const ACTION_LABEL: Record<DefectStatus, string> = {
  draft: 'Back to draft',
  new: 'Approve',
  open: 'Accept',
  in_progress: 'Start work',
  fixed: 'Mark fixed',
  verified: 'Verify fix',
  closed: 'Close',
  rejected: 'Reject',
  deferred: 'Defer',
}

export const ACTIVE: DefectStatus[] = ['new', 'open', 'in_progress', 'fixed']
export const DONE: DefectStatus[] = ['verified', 'closed', 'rejected', 'deferred']

/** Moving back to open from these states is a reopen. */
export const REOPEN_FROM: DefectStatus[] = ['fixed', 'verified', 'closed']

export function actionLabel(from: DefectStatus, to: DefectStatus): string {
  if (to === 'open' && from !== 'new' && from !== 'draft') return 'Reopen'
  return ACTION_LABEL[to]
}

export const needsNote = (to: DefectStatus) => to === 'rejected' || to === 'deferred'
export const takesBuild = (to: DefectStatus) => to === 'fixed' || to === 'verified'

export function attachmentUrl(workspaceId: string, defectId: string, attachmentId: string): string {
  return `/api/v1/w/${workspaceId}/defects/${defectId}/attachments/${attachmentId}`
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

/** What the test run page passes when a failed result becomes a defect. */
export type DefectPrefill = {
  title?: string
  steps_to_reproduce?: string
  expected_result?: string
  actual_result?: string
  environment?: string
  severity?: Severity
  test_result_id?: string
}

/** Prefill a defect from a failed (or blocked) result in a test run. */
export function prefillFromResult(
  result: Schemas['TestResultRead'],
  environment: string,
  note: string,
): DefectPrefill {
  const steps = result.steps
  const failedAt = steps.findIndex((s) => result.step_results[s.id] === 'failed')
  const upTo = failedAt >= 0 ? steps.slice(0, failedAt + 1) : steps
  return {
    title: `${result.title}: `,
    steps_to_reproduce: [
      result.preconditions ? `Preconditions: ${result.preconditions}` : '',
      ...upTo.map((s, i) => `${i + 1}. ${s.action}`),
    ]
      .filter(Boolean)
      .join('\n'),
    expected_result: failedAt >= 0 ? steps[failedAt].expected : upTo.map((s) => s.expected).filter(Boolean).join('\n'),
    actual_result: note,
    environment,
    test_result_id: result.id,
  }
}
