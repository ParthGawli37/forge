import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap, type Schemas } from '../../api/client'
import { ErrorNote } from '../../components/ErrorNote'
import { chatNameFrom } from './chatName'

type Inbox = Schemas['InboxRead']
type Result = Schemas['ExportResult']
type Props = {
  workspaceId: string
  chats: Schemas['TodayRead']['chats']
  inbox: Inbox | null
  onChange: () => Promise<void>
}

/** Hand over chat exports: put them in one folder on the PC, or pick them here. */
export function ChatExports(props: Props) {
  const { chats, inbox } = props
  const [editing, setEditing] = useState(false)
  if (chats === 'needs_local_mode')
    return <p className="muted">WhatsApp chats can be read only when FORGE runs on your own computer.</p>
  return (
    <>
      <h3>WhatsApp chat exports</h3>
      {inbox && !editing ? (
        <HandOver {...props} inbox={inbox} onEdit={() => setEditing(true)} />
      ) : (
        <SetUp {...props} onDone={() => setEditing(false)} />
      )}
      {chats === 'needs_folder' && (
        <p className="muted">FORGE has no folder on this PC, so pick exports here. Their files won’t be saved.</p>
      )}
    </>
  )
}

function SetUp({ workspaceId, inbox, onChange, onDone }: Props & { onDone: () => void }) {
  const [me, setMe] = useState(inbox?.me ?? '')
  const [remind, setRemind] = useState(inbox ? (inbox.remind_at?.slice(0, 5) ?? '') : '18:00')
  const save = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.PUT('/api/v1/w/{workspace_id}/monitor/inbox', {
          params: { path: { workspace_id: workspaceId } },
          body: { me, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, remind_at: remind || null },
        }),
      ),
    onSuccess: async () => {
      await onChange()
      onDone()
    },
  })
  return (
    <form
      className="chat-form"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      <label>
        Your name in WhatsApp chats
        <input value={me} onChange={(e) => setMe(e.target.value)} maxLength={200} required />
      </label>
      <label>
        Remind me here every day at (optional)
        <input type="time" value={remind} onChange={(e) => setRemind(e.target.value)} />
      </label>
      <p role="note">
        FORGE will read every chat export you put in <code>Downloads\Forge\Inbox</code> and then{' '}
        <strong>delete that export file</strong>. If it can’t read one, it leaves the file there and tells you here.
      </p>
      <button type="submit" disabled={save.isPending || !me.trim()}>
        {inbox ? 'Save' : 'Start'}
      </button>
      {save.error && <ErrorNote error={save.error} />}
    </form>
  )
}

function HandOver({ workspaceId, inbox, onChange, onEdit }: Props & { inbox: Inbox; onEdit: () => void }) {
  const [failed, setFailed] = useState<{ name: string; error: Error }[]>([])
  const send = useMutation({
    mutationFn: async (files: File[]) => {
      const problems: typeof failed = []
      for (const file of files) {
        const data = new FormData()
        data.append('file', file)
        data.append('name', chatNameFrom(file.name))
        data.append('me', inbox.me)
        data.append('timezone', Intl.DateTimeFormat().resolvedOptions().timeZone)
        try {
          unwrap(
            await api.POST('/api/v1/w/{workspace_id}/monitor/chats', {
              params: { path: { workspace_id: workspaceId } },
              body: data as never,
              bodySerializer: (body) => body as unknown as FormData,
            }),
          )
        } catch (error) {
          problems.push({ name: file.name, error: error as Error })
        }
      }
      setFailed(problems)
    },
    onSettled: onChange,
  })
  return (
    <>
      <p>
        Put your exports in <code>Downloads\Forge\Inbox</code>. FORGE reads them within seconds and deletes the files.
      </p>
      <label>
        Or pick them here
        <input
          type="file"
          accept=".zip,.txt"
          multiple
          disabled={send.isPending}
          onChange={(e) => {
            const files = Array.from(e.target.files ?? [])
            e.target.value = ''
            if (files.length) send.mutate(files)
          }}
        />
      </label>
      {send.isPending && <p role="status">Reading…</p>}
      {failed.map(({ name, error }) => (
        <div key={name}>
          <p>
            <strong>{name}</strong> was not read.
          </p>
          <ErrorNote error={error} />
        </div>
      ))}
      <ul className="list" aria-label="Last chat exports" aria-live="polite">
        {inbox.results.map((r) => (
          <li key={r.name}>
            <strong>{r.name}</strong> <time dateTime={r.at}>{when(r.at)}</time>
            <p className={r.error ? 'error' : undefined}>{r.error || outcome(r)}</p>
            {r.notes.map((note) => (
              <p key={note} className="muted">
                {note}
              </p>
            ))}
          </li>
        ))}
      </ul>
      <p className="muted">
        FORGE keeps only messages that need you, with their documents. The rest of the chat is not stored.{' '}
        {inbox.remind_at ? `Daily reminder at ${inbox.remind_at.slice(0, 5)}.` : 'No daily reminder.'}{' '}
        <button type="button" className="quiet" onClick={onEdit}>
          Change
        </button>
      </p>
      <details>
        <summary>How to export a chat</summary>
        <ol>
          <li>On your phone, open the chat in WhatsApp and choose Export chat from its menu.</li>
          <li>Choose Include media if you want its documents too.</li>
          <li>Send the export to this PC, into the Inbox folder. You can export the same chat every day.</li>
        </ol>
      </details>
    </>
  )
}

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })

function outcome(r: Result): string {
  if (r.read === 0) return 'Nothing new.'
  const parts = [
    r.asked > 0 && `${r.asked} on your checklist`,
    r.unsure > 0 && `${r.unsure} to check`,
    r.files > 0 && `${r.files} ${r.files === 1 ? 'file' : 'files'} saved`,
  ].filter(Boolean)
  return `${r.read} new ${r.read === 1 ? 'message' : 'messages'}: ${parts.join(', ') || 'nothing needs you'}.`
}
