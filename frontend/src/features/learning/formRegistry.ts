import type React from 'react'
import { BugReportForm, DecisionTableForm, type FormProps, PartitionsForm, PlaywrightForm, RatingsForm, ValuesForm } from './forms'

/** Maps a mission's `form` name (from the API) to the component that collects its answer. */
export const FORMS: Record<string, (p: FormProps) => React.JSX.Element> = {
  values: ValuesForm,
  partitions: PartitionsForm,
  bug_report: BugReportForm,
  ratings: RatingsForm,
  decision_table: DecisionTableForm,
  playwright: PlaywrightForm,
}
