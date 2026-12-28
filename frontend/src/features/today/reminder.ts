import type { Schemas } from '../../api/client'

type Inbox = Schemas['InboxRead']

/** Shown from the reminder time until an export was read that day (or in the two hours before it). */
export function reminderDue(inbox: Pick<Inbox, 'remind_at' | 'read_at'> | null, now: number): boolean {
  if (!inbox?.remind_at) return false
  const [hours = 0, minutes = 0] = inbox.remind_at.split(':').map(Number)
  const at = new Date(now).setHours(hours, minutes, 0, 0)
  return now >= at && (inbox.read_at === null || Date.parse(inbox.read_at) < at - 2 * 60 * 60 * 1000)
}
