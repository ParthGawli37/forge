import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap, type Schemas } from '../../api/client'
import { ErrorNote } from '../../components/ErrorNote'

type Alerts = Schemas['AlertsRead']
type Props = {
  workspaceId: string
  alerts: Alerts | null
  me: string
  onChange: () => Promise<void>
}

/** WhatsApp alerts that Phone Link shows on this PC: which chats FORGE reads, and what it may have missed. */
export function AlertsPanel({ workspaceId, alerts, me: knownMe, onChange }: Props) {
  const params = { path: { workspace_id: workspaceId } }
  const [typedMe, setMe] = useState<string | null>(null)
  const me = typedMe ?? knownMe
  const save = useMutation({
    mutationFn: async () => unwrap(await api.PUT('/api/v1/w/{workspace_id}/monitor/alerts', { params, body: { me } })),
    onSuccess: onChange,
  })
  const pick = useMutation({
    mutationFn: async (body: Schemas['AlertChatPick']) =>
      unwrap(await api.PUT('/api/v1/w/{workspace_id}/monitor/alerts/chats', { params, body })),
    onSettled: onChange,
  })
  const forget = useMutation({
    mutationFn: async () => unwrap(await api.DELETE('/api/v1/w/{workspace_id}/monitor/alerts/gaps', { params })),
    onSettled: onChange,
  })
  const stop = useMutation({
    mutationFn: async () => unwrap(await api.DELETE('/api/v1/w/{workspace_id}/monitor/alerts', { params })),
    onSuccess: onChange,
  })
  const error = save.error ?? pick.error ?? forget.error ?? stop.error
  return (
    <section className="panel" aria-labelledby="alerts">
      <h2 id="alerts">WhatsApp alerts on this PC</h2>
      {alerts ? (
        <>
          <Status alerts={alerts} />
          {alerts.gaps.length > 0 && (
            <div role="note">
              <p>
                <strong>FORGE was not listening for a while.</strong> Messages from these times may be missing. Export
                the chats to fill them; nothing is added twice.
              </p>
              <ul className="list" aria-label="Times FORGE was not listening">
                {alerts.gaps.map((g) => (
                  <li key={g.since}>
                    {when(g.since)} to {when(g.until)}: {g.chats.join(', ')}
                  </li>
                ))}
              </ul>
              <button type="button" className="quiet" disabled={forget.isPending} onClick={() => forget.mutate()}>
                I checked these myself
              </button>
            </div>
          )}
          {alerts.chats.length === 0 ? (
            <p>Chats appear here once they show an alert. Then tick the ones FORGE may read.</p>
          ) : (
            <fieldset>
              <legend>Read these chats</legend>
              {alerts.chats.map((c) => (
                <label key={c.name} className="check">
                  <input
                    type="checkbox"
                    checked={pick.isPending && pick.variables.name === c.name ? pick.variables.picked : c.picked}
                    disabled={pick.isPending}
                    onChange={(e) => pick.mutate({ name: c.name, picked: e.target.checked })}
                  />{' '}
                  {c.name}
                  {!c.group && <span className="muted"> (person)</span>}
                </label>
              ))}
            </fieldset>
          )}
          <p className="muted">
            Of chats that aren’t ticked FORGE keeps only the name.{' '}
            <button type="button" className="quiet" disabled={stop.isPending} onClick={() => stop.mutate()}>
              Stop reading alerts
            </button>
          </p>
        </>
      ) : (
        <form
          className="chat-form"
          onSubmit={(e) => {
            e.preventDefault()
            save.mutate()
          }}
        >
          <p>FORGE can read the WhatsApp alerts that Microsoft Phone Link shows here, from the chats you tick.</p>
          <label>
            Your name in WhatsApp alerts
            <input value={me} onChange={(e) => setMe(e.target.value)} maxLength={200} required />
          </label>
          <button type="submit" disabled={save.isPending || !me.trim()}>
            Read alerts
          </button>
        </form>
      )}
      {error && <ErrorNote error={error} />}
    </section>
  )
}

function Status({ alerts }: { alerts: Alerts }) {
  if (alerts.status === 'off')
    return (
      <p role="status">
        {alerts.seen_at ? <>Not listening. FORGE last looked {when(alerts.seen_at)}. </> : 'Not listening yet. '}
        Run <code>forge alerts on</code> on this PC.
      </p>
    )
  return (
    <p role="status">
      {alerts.status === 'listening'
        ? 'Listening for alerts from Phone Link.'
        : 'Phone Link is not open on this PC, so no alerts arrive. Open it to go on.'}{' '}
      {alerts.last_alert_at
        ? `The last alert from your phone, from any app, came ${when(alerts.last_alert_at)}.`
        : 'No alert has come from your phone yet.'}{' '}
      <span className="muted">FORGE can’t see whether your phone is connected to Phone Link.</span>
    </p>
  )
}

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
