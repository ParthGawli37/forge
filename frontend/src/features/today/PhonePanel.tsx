import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap, type Schemas } from '../../api/client'
import { ErrorNote } from '../../components/ErrorNote'

type Props = {
  workspaceId: string
  state: Schemas['TodayRead']['phone']
  phones: Schemas['PhoneRead'][]
  me: string
  onChange: () => Promise<void>
}

/** Connects the FORGE app on the user's Android phone, which sends new WhatsApp messages here. */
export function PhonePanel({ workspaceId, state, phones, me: knownMe, onChange }: Props) {
  const path = { workspace_id: workspaceId }
  const [typedMe, setMe] = useState<string | null>(null)
  const me = typedMe ?? knownMe
  const connect = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/v1/w/{workspace_id}/monitor/phones', { params: { path }, body: { me } })),
    onSuccess: onChange,
    gcTime: 0, // the code is a key: don't keep it once the page is left
  })
  const remove = useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.DELETE('/api/v1/w/{workspace_id}/monitor/phones/{phone_id}', {
          params: { path: { ...path, phone_id: id } },
        }),
      ),
    onSuccess: async (_, id) => {
      if (connect.data?.phone.id === id) connect.reset()
      await onChange()
    },
  })
  // Off until `forge phone on` was run: alerts through Phone Link need no app from outside the Play Store.
  if (state === 'needs_local_mode' || (state === 'needs_setup' && phones.length === 0)) return null
  // The code disappears once the phone has used it.
  const waiting = connect.data && phones.some((p) => p.id === connect.data.phone.id && !p.seen_at)
  return (
    <section className="panel" aria-labelledby="phone">
      <h2 id="phone">Your phone</h2>
      <p className="muted">
        The FORGE app on your Android phone sends new messages from the chats you pick, over your own Wi-Fi.
      </p>
      <ul className="list" aria-label="Connected phones">
        {phones.map((p) => (
          <li key={p.id}>
            <p>
              {p.seen_at ? (
                <>
                  Last heard from <time dateTime={p.seen_at}>{when(p.seen_at)}</time>
                </>
              ) : (
                'Waiting for the phone to scan its code'
              )}{' '}
              <button type="button" className="quiet" disabled={remove.isPending} onClick={() => remove.mutate(p.id)}>
                Disconnect
              </button>
            </p>
            {p.backup_at && (
              <p className="muted">
                {p.backup_note ? 'WhatsApp backup: ' : 'WhatsApp backup read '}
                {p.backup_note || <time dateTime={p.backup_at}>{when(p.backup_at)}</time>}
              </p>
            )}
          </li>
        ))}
      </ul>
      {waiting && (
        <div role="note">
          <p>In the FORGE app, tap Scan code and point it here. Anyone with this code can send messages as your phone.</p>
          <img className="pairing" src={connect.data.qr} alt="Code to scan with the FORGE app" />
        </div>
      )}
      {state === 'needs_setup' ? (
        <p role="note">
          First run <code>forge phone on</code> on this PC. It opens one way in from your Wi-Fi, for your phone’s messages
          only.
        </p>
      ) : (
        !waiting && (
          <form
            className="chat-form"
            onSubmit={(e) => {
              e.preventDefault()
              connect.mutate()
            }}
          >
            <label>
              Your name as others see it in WhatsApp
              <input value={me} onChange={(e) => setMe(e.target.value)} maxLength={200} required />
            </label>
            <button type="submit" disabled={connect.isPending || !me.trim()}>
              Connect a phone
            </button>
          </form>
        )
      )}
      {(connect.error ?? remove.error) && <ErrorNote error={(connect.error ?? remove.error)!} />}
    </section>
  )
}

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
