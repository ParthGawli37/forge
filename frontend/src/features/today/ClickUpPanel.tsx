import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap, type Schemas } from '../../api/client'
import { ErrorNote } from '../../components/ErrorNote'

type Today = Schemas['TodayRead']

/** Sends the checklist to one ClickUp list. Ticking a task off works in either place. */
export function ClickUpPanel({
  workspaceId,
  state,
  list,
  openLines,
  onChange,
}: {
  workspaceId: string
  state: Today['clickup']
  list: Today['task_list']
  openLines: number
  onChange: () => Promise<void>
}) {
  const params = { path: { workspace_id: workspaceId } }
  const [link, setLink] = useState('')
  const [withText, setWithText] = useState(true)
  const connect = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.PUT('/api/v1/w/{workspace_id}/monitor/task-list', { params, body: { link, with_text: withText } }),
      ),
    onSuccess: async () => {
      setLink('')
      await onChange()
    },
  })
  const sync = useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/v1/w/{workspace_id}/monitor/task-list/sync', { params })),
    onSuccess: onChange,
  })
  const disconnect = useMutation({
    mutationFn: async () => unwrap(await api.DELETE('/api/v1/w/{workspace_id}/monitor/task-list', { params })),
    onSuccess: onChange,
  })
  const error = connect.error ?? sync.error ?? disconnect.error
  return (
    <section className="panel" aria-labelledby="clickup">
      <h2 id="clickup">ClickUp</h2>
      {list ? (
        <>
          <p>
            Your checklist goes to <strong>{list.name}</strong>.{' '}
            {list.with_text ? 'Tasks include the message text.' : 'Tasks leave out the message text.'}
          </p>
          {state !== 'ready' ? (
            <p className="muted">Paused: FORGE can’t use your ClickUp token.</p>
          ) : list.last_error ? (
            <p className="error">{list.last_error}</p>
          ) : (
            <p className="muted">
              {list.synced_at
                ? `Last matched at ${new Date(list.synced_at).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}.`
                : 'Sending your checklist…'}
            </p>
          )}
          <p>
            <button type="button" className="quiet" disabled={state !== 'ready' || sync.isPending} onClick={() => sync.mutate()}>
              Sync now
            </button>{' '}
            <button type="button" className="quiet" disabled={disconnect.isPending} onClick={() => disconnect.mutate()}>
              Disconnect
            </button>
          </p>
          <p className="muted">Disconnecting, or removing a line here, leaves its task in ClickUp.</p>
        </>
      ) : state === 'ready' ? (
        <form
          className="chat-form"
          onSubmit={(e) => {
            e.preventDefault()
            connect.mutate()
          }}
        >
          <label>
            ClickUp list link
            <input
              value={link}
              onChange={(e) => setLink(e.target.value)}
              placeholder="https://app.clickup.com/…/v/li/…"
              maxLength={500}
              required
            />
          </label>
          <label className="choice">
            <input type="checkbox" checked={withText} onChange={(e) => setWithText(e.target.checked)} />
            <span>Copy the message text into the task</span>
          </label>
          <p className="muted">
            {openLines === 0
              ? 'New checklist lines will become tasks assigned to you.'
              : `Your ${openLines} open checklist ${openLines === 1 ? 'line' : 'lines'} and all new ones will become tasks assigned to you.`}{' '}
            Work messages will be stored in ClickUp, so check that your company allows it.
          </p>
          <button type="submit" disabled={connect.isPending || !link.trim()}>
            {connect.isPending ? 'Connecting…' : 'Connect list'}
          </button>
        </form>
      ) : state === 'needs_local_mode' ? (
        <p className="muted">ClickUp can be connected only when FORGE runs on your own computer.</p>
      ) : (
        <Setup bad={state === 'bad_token'} />
      )}
      {error && <ErrorNote error={error} />}
    </section>
  )
}

function Setup({ bad }: { bad: boolean }) {
  return (
    <div role="note">
      <p>{bad ? 'The saved value is not a ClickUp personal token. To add the right one:' : 'To send your checklist to ClickUp:'}</p>
      <ol>
        <li>In ClickUp, open Settings, then the API page (it may be under Apps), and copy your personal token. It starts with pk_.</li>
        <li>
          Add the line <code>CLICKUP_TOKEN=your token</code> to <code>.env.demo</code> on your PC, then run{' '}
          <code>forge start</code>.
        </li>
      </ol>
      <p className="muted">
        This token can do everything you can in ClickUp, so never share it. FORGE uses it only for the list you choose.
      </p>
    </div>
  )
}
