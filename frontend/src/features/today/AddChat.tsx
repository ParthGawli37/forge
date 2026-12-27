import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap, type Schemas } from '../../api/client'
import { ErrorNote } from '../../components/ErrorNote'
import { chatNameFrom } from './chatName'

export function AddChat({
  workspaceId,
  chats,
  sources,
  onChange,
}: {
  workspaceId: string
  chats: Schemas['TodayRead']['chats']
  sources: Schemas['SourceRead'][]
  onChange: () => Promise<void>
}) {
  const known = sources.filter((s) => s.kind === 'whatsapp')
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState('')
  const [typedMe, setMe] = useState<string | null>(null)
  const me = typedMe ?? known.find((s) => s.name === name)?.me ?? known[0]?.me ?? ''
  const send = useMutation({
    mutationFn: async () => {
      const data = new FormData()
      data.append('file', file!)
      data.append('name', name)
      data.append('me', me)
      data.append('timezone', Intl.DateTimeFormat().resolvedOptions().timeZone)
      return unwrap(
        await api.POST('/api/v1/w/{workspace_id}/monitor/chats', {
          params: { path: { workspace_id: workspaceId } },
          body: data as never,
          bodySerializer: (body) => body as unknown as FormData,
        }),
      )
    },
    onSuccess: async () => {
      setFile(null)
      setName('')
      await onChange()
    },
  })
  if (chats === 'needs_local_mode')
    return <p className="muted">WhatsApp chats can be added only when FORGE runs on your own computer.</p>
  const done = send.data
  return (
    <>
      <h3>Add or update a WhatsApp chat</h3>
      <form
        key={send.submittedAt}
        className="chat-form"
        onSubmit={(e) => {
          e.preventDefault()
          send.mutate()
        }}
      >
        <label>
          Chat export (.zip or .txt)
          <input
            type="file"
            accept=".zip,.txt"
            required={!file}
            onChange={(e) => {
              const picked = e.target.files?.[0] ?? null
              setFile(picked)
              if (picked) setName(chatNameFrom(picked.name))
            }}
          />
        </label>
        <label>
          Chat name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />
        </label>
        <label>
          Your name in this chat
          <input value={me} onChange={(e) => setMe(e.target.value)} maxLength={200} required />
        </label>
        <button type="submit" disabled={send.isPending || !file || !name.trim() || !me.trim()}>
          {send.isPending ? 'Importing…' : 'Import chat'}
        </button>
      </form>
      {send.error && <ErrorNote error={send.error} />}
      {done && (
        <div role="status">
          <p>
            {done.source.name}: {done.added} new messages and {done.files} files. {done.known} were already here.
            {done.too_old > 0 && ` ${done.too_old} older than 31 days were left out.`}
          </p>
          {done.notes.map((note) => (
            <p key={note} className="muted">
              {note}
            </p>
          ))}
        </div>
      )}
      <details>
        <summary>How to export a chat</summary>
        <ol>
          <li>On your phone, open the chat in WhatsApp and choose Export chat from its menu.</li>
          <li>Choose Include media if you want the files too, then send the export to this PC.</li>
          <li>Pick it above. You can import the same chat every day; FORGE adds only what is new.</li>
        </ol>
      </details>
      {chats === 'needs_folder' && <p className="muted">Files won’t be saved, because FORGE has no folder for them.</p>}
    </>
  )
}
