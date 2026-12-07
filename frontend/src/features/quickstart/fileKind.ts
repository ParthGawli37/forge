/**
 * Decides what a dropped or picked file can start, before anything is uploaded. The server
 * checks everything again (type, size, content); this only gives a fast, clear answer.
 */
export type QuickStartKind = 'cases' | 'playwright'

export type FileVerdict = { ok: true; kind: QuickStartKind } | { ok: false; message: string }

const MB = 1024 * 1024
/** The server limits: spreadsheets 5 MB (ADR 0021), Playwright reports 20 MB (ADR 0024). */
export const LIMITS: Record<QuickStartKind, number> = { cases: 5 * MB, playwright: 20 * MB }

export const ACCEPT = '.xlsx,.csv,.json,application/json,text/csv'

function extension(name: string): string {
  const dot = name.lastIndexOf('.')
  return dot < 0 ? '' : name.slice(dot + 1).toLowerCase()
}

export function classifyFile(file: Pick<File, 'name' | 'size'>): FileVerdict {
  const ext = extension(file.name)
  let kind: QuickStartKind
  if (ext === 'xlsx' || ext === 'csv') kind = 'cases'
  else if (ext === 'json') kind = 'playwright'
  else if (ext === 'xlsm' || ext === 'xls')
    return {
      ok: false,
      message:
        ext === 'xlsm'
          ? 'Macro-enabled workbooks are refused for safety. Save it as .xlsx and try again.'
          : 'Old .xls workbooks are not supported. Save it as .xlsx and try again.',
    }
  else if (ext === 'pdf' || ext === 'docx' || ext === 'doc')
    return {
      ok: false,
      message:
        'PDF and Word files can be downloaded from FORGE but not imported yet. Copy the table into Excel or save it as CSV, then drop that.',
    }
  else
    return {
      ok: false,
      message: 'This file type is not supported. Use an Excel (.xlsx) or CSV file of test cases, or a Playwright JSON report.',
    }
  if (file.size === 0) return { ok: false, message: 'This file is empty.' }
  if (file.size > LIMITS[kind])
    return { ok: false, message: `This file is larger than ${LIMITS[kind] / MB} MB, the limit for this kind of file.` }
  return { ok: true, kind }
}

/** "checkout_regression-v2.xlsx" becomes "checkout regression v2". */
export function projectNameFrom(filename: string): string {
  const dot = filename.lastIndexOf('.')
  const base = dot > 0 ? filename.slice(0, dot) : filename
  const name = base.replace(/[_\-.]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 200)
  return name || 'New project'
}

export function describeKind(kind: QuickStartKind): string {
  return kind === 'cases' ? 'Test cases from a spreadsheet' : 'Playwright test results'
}
