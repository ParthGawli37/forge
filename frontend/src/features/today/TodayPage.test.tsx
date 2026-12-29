import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, OTHER_WS, renderAt, route, WS } from '../../test/utils'
import { chatNameFrom } from './chatName'
import { periodRange } from './period'
import { reminderDue } from './reminder'

const SOURCE = { id: 's1', kind: 'github', name: 'acme/shop', me: '', status: 'ok', last_error: null, checked_until: '2026-12-27T10:00:00Z' }
const item = (id: string, over: object) => ({
  id, source_id: 's1', kind: 'pull', action: 'opened', title: 'Fix login', body: '', author: 'asha',
  url: 'https://github.com/acme/shop/pull/214', topic: '#214', reason: '', due_at: null, file: null, occurred_at: '2026-12-27T09:00:00Z', ...over,
})
const asked = item('i1', { action: 'review requested', reason: 'Your review is requested' })
const LINE = { id: 'l1', title: 'Review PR #214: Fix login', due_at: null, done_at: null, task_url: '', created_at: '2026-12-27T09:00:00Z', item: asked }
const TODAY = {
  github: 'ready',
  chats: 'ready',
  clickup: 'ready',
  inbox: null as object | null,
  alerts: null as object | null,
  phone: 'needs_setup',
  phones: [] as object[],
  task_list: null as object | null,
  unsure: [] as object[],
  total_unsure: 0,
  sources: [SOURCE],
  checklist: [LINE],
  items: [
    item('i3', { kind: 'commit', action: 'pushed', title: 'Tidy styles', topic: '' }),
    asked,
    item('i2', { kind: 'comment', action: 'commented', title: 'Comment on #214', body: 'please retest' }),
  ],
  total_items: 3,
}
const url = `/api/v1/w/${WS}/monitor`
const setup = (page: () => object, ...more: ReturnType<typeof route>[]) =>
  mockApi(route('GET', '/api/v1/auth/me', () => json(me)), route('GET', url, () => json(page())), ...more)

describe('Today', () => {
  it('shows what needs you with its source, and groups related activity in the original words', async () => {
    setup(() => TODAY)
    renderAt(`/w/${WS}`)
    expect(await screen.findByText('1 thing needs you.')).toBeDefined()
    expect(screen.getByText(/Your review is requested · from asha/)).toBeDefined()
    const topic = screen.getByRole('heading', { name: /#214 Fix login/ }).closest('article')!
    expect(within(topic).getByText('please retest')).toBeDefined()
    expect(within(topic).getByText('On your checklist')).toBeDefined()
    expect(within(topic).queryByText(/Tidy styles/)).toBeNull()
    expect(screen.getByText('1 commit · 1 comment')).toBeDefined()
  })

  it('ticks a line off', async () => {
    let done = false
    const requests = setup(
      () => ({ ...TODAY, checklist: [{ ...LINE, done_at: done ? '2026-12-27T11:00:00Z' : null }] }),
      route('PATCH', `${url}/checklist/l1`, () => {
        done = true
        return json({ ...LINE, done_at: '2026-12-27T11:00:00Z' })
      }),
    )
    renderAt(`/w/${WS}`)
    await userEvent.setup().click(await screen.findByRole('checkbox', { name: /Review PR #214/ }))
    expect(await screen.findByText('Done (1)')).toBeDefined()
    expect(await requests.find((r) => r.method === 'PATCH')!.json()).toEqual({ done: true })
  })

  it('says plainly when a check failed instead of looking quiet', async () => {
    setup(() => ({ ...TODAY, items: [], total_items: 0, checklist: [], sources: [{ ...SOURCE, status: 'error', last_error: 'GitHub refused the token.' }] }))
    renderAt(`/w/${WS}`)
    expect(await screen.findByText(/GitHub refused the token\./)).toBeDefined()
    expect(screen.getByText(/has not been able to check everything/)).toBeDefined()
  })

  const CHAT = { ...SOURCE, id: 's2', kind: 'whatsapp', name: 'QA Group', me: 'Parth Gavli' }
  const message = (id: string, over: object) =>
    item(id, { source_id: 's2', kind: 'message', action: 'sent', url: '', topic: '', author: 'Ravi', ...over })

  it('puts a chat message and its file beside the pull request it talks about', async () => {
    const file = { id: 'f1', name: 'spec.pdf', path: 'QA Group/2026-12-27/spec.pdf', size: 9 }
    setup(() => ({
      ...TODAY,
      sources: [SOURCE, CHAT],
      items: [...TODAY.items, message('m1', { title: 'PR 214 spec', topic: '#214', file }), message('m2', { title: 'Lunch?' })],
    }))
    renderAt(`/w/${WS}`)
    const topic = (await screen.findByRole('heading', { name: /#214 Fix login/ })).closest('article')!
    expect(within(topic).getByText('PR 214 spec')).toBeDefined()
    expect(within(topic).getByRole('link', { name: 'spec.pdf' }).getAttribute('href')).toBe(`${url}/files/f1`)
    const chat = screen.getByRole('heading', { name: 'QA Group' }).closest('article')!
    expect(within(chat).getByText('Lunch?')).toBeDefined()
  })

  it('asks about unsure messages and accepts "Not for me"', async () => {
    let open = [message('m1', { title: 'please check the cart', reason: 'A request to the group' })]
    const requests = setup(
      () => ({ ...TODAY, sources: [CHAT], unsure: open, total_unsure: open.length }),
      route('POST', `${url}/items/m1/dismiss`, () => {
        open = []
        return new Response(null, { status: 204 })
      }),
    )
    renderAt(`/w/${WS}`)
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Not for me: please check the cart' }))
    await waitFor(() => expect(screen.queryByRole('heading', { name: 'Check these' })).toBeNull())
    expect(requests.some((r) => r.url.endsWith('/items/m1/dismiss'))).toBe(true)
  })

  it('searches every day', async () => {
    const requests = setup(
      () => TODAY,
      route('GET', `${url}/search`, () => json([message('m9', { title: 'Old login note' })])),
    )
    renderAt(`/w/${WS}`)
    const user = userEvent.setup()
    await user.type(await screen.findByRole('searchbox'), 'login{Enter}')
    expect(await screen.findByText('Old login note')).toBeDefined()
    expect(requests.some((r) => r.url.includes('q=login'))).toBe(true)
  })

  it('connects a ClickUp list and links lines to their tasks', async () => {
    let list: object | null = null
    const requests = setup(
      () => ({ ...TODAY, task_list: list, checklist: [{ ...LINE, task_url: list ? 'https://app.clickup.com/t/t1' : '' }] }),
      route('PUT', `${url}/task-list`, () => {
        list = { list_id: '901200', name: 'Work', with_text: false, last_error: null, synced_at: null }
        return json(list)
      }),
    )
    renderAt(`/w/${WS}`)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('ClickUp list link'), '901200')
    expect(screen.getByText(/Your 1 open checklist line and all new ones/)).toBeDefined()
    await user.click(screen.getByRole('checkbox', { name: /Copy the message text/ }))
    await user.click(screen.getByRole('button', { name: 'Connect list' }))
    expect(await screen.findByText('Tasks leave out the message text.', { exact: false })).toBeDefined()
    expect(screen.getByRole('link', { name: /in ClickUp$/ }).getAttribute('href')).toBe('https://app.clickup.com/t/t1')
    expect(await requests.find((r) => r.method === 'PUT')!.json()).toEqual({ link: '901200', with_text: false })
  })

  const INBOX = { me: 'Parth Gavli', remind_at: null, read_at: null, results: [] as object[] }
  const result = (over: object) => ({
    name: 'QA Group', at: '2026-12-27T12:30:00Z', error: '', read: 0, asked: 0, unsure: 0, files: 0, notes: [], ...over,
  })

  it('says that exports are deleted before it is switched on', async () => {
    let inbox: object | null = null
    const requests = setup(
      () => ({ ...TODAY, inbox }),
      route('PUT', `${url}/inbox`, () => {
        inbox = INBOX
        return json(inbox)
      }),
    )
    renderAt(`/w/${WS}`)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Your name in WhatsApp chats'), 'Parth Gavli')
    expect(screen.getByText('delete that export file')).toBeDefined()
    await user.click(screen.getByRole('button', { name: 'Start' }))
    expect(await screen.findByLabelText('Or pick them here')).toBeDefined()
    expect(await requests.find((r) => r.method === 'PUT')!.json()).toMatchObject({ me: 'Parth Gavli', remind_at: '18:00' })
  })

  it('reads several exports in one step and sums up what was new', async () => {
    let results: object[] = []
    const requests = setup(
      () => ({ ...TODAY, inbox: { ...INBOX, results } }),
      route('POST', `${url}/chats`, () => {
        results = [
          result({ read: 42, asked: 3, unsure: 2, files: 1 }),
          result({ name: 'Team' }),
          result({ name: 'notes.txt', error: 'This is not a chat export.' }),
        ]
        return json({})
      }),
    )
    renderAt(`/w/${WS}`)
    await userEvent
      .setup()
      .upload(await screen.findByLabelText('Or pick them here'), [new File(['a'], 'QA Group.zip'), new File(['b'], 'Team.zip')])
    expect(await screen.findByText('42 new messages: 3 on your checklist, 2 to check, 1 file saved.')).toBeDefined()
    expect(screen.getByText('Nothing new.')).toBeDefined()
    expect(screen.getByText('This is not a chat export.')).toBeDefined()
    expect(requests.filter((r) => r.method === 'POST')).toHaveLength(2)
  })

  it('reads alerts of ticked chats and shows when it was not listening', async () => {
    let alerts: object = {
      me: 'Parth Gavli',
      status: 'link_closed',
      seen_at: '2026-12-28T10:00:00Z',
      last_alert_at: null,
      gaps: [{ since: '2026-12-28T10:00:00Z', until: '2026-12-28T12:00:00Z', chats: ['QA Group'] }],
      chats: [{ name: 'QA Group', group: true, picked: false }],
    }
    const change = (more: object) => () => json((alerts = { ...alerts, ...more }))
    setup(
      () => ({ ...TODAY, alerts }),
      route('PUT', `${url}/alerts/chats`, change({ chats: [{ name: 'QA Group', group: true, picked: true }] })),
      route('DELETE', `${url}/alerts/gaps`, change({ gaps: [] })),
    )
    renderAt(`/w/${WS}`)
    const user = userEvent.setup()
    expect(await screen.findByText(/Phone Link is not open on this PC/)).toBeDefined()
    expect(screen.getByRole('list', { name: 'Times FORGE was not listening' }).textContent).toContain('QA Group')
    await user.click(screen.getByRole('checkbox', { name: 'QA Group' }))
    await waitFor(() => expect(screen.getByRole<HTMLInputElement>('checkbox', { name: 'QA Group' }).checked).toBe(true))
    await user.click(screen.getByRole('button', { name: 'I checked these myself' }))
    await waitFor(() => expect(screen.queryByText(/FORGE was not listening/)).toBeNull())
  })

  it('shows the code for a phone until the phone has used it', async () => {
    const phone = { id: 'p1', me: 'Parth Gavli', seen_at: null as string | null, created_at: '2026-12-28T10:00:00Z', backup_at: '2026-12-28T10:00:00Z', backup_note: 'Not found in the backup: Muted.' }
    let phones: object[] = []
    setup(
      () => ({ ...TODAY, phone: 'ready', phones }),
      route('POST', `${url}/phones`, () => {
        phones = [phone]
        return json({ phone, code: 'forge-phone:1:x', qr: 'data:image/svg+xml,x' }, 201)
      }),
      route('DELETE', `${url}/phones/p1`, () => {
        phones = []
        return new Response(null, { status: 204 })
      }),
    )
    renderAt(`/w/${WS}`)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Your name as others see it in WhatsApp'), 'Parth Gavli')
    await user.click(screen.getByRole('button', { name: 'Connect a phone' }))
    expect(await screen.findByRole('img', { name: 'Code to scan with the FORGE app' })).toBeDefined()
    expect(screen.getByText(/Not found in the backup: Muted/)).toBeDefined()
    await user.click(screen.getByRole('button', { name: 'Disconnect' }))
    await waitFor(() => expect(screen.queryByRole('img', { name: 'Code to scan with the FORGE app' })).toBeNull())
  })

  it('explains the token when it is missing', async () => {
    setup(() => ({ ...TODAY, github: 'needs_token' }))
    renderAt(`/w/${WS}`)
    expect(await screen.findByRole('link', { name: 'Create a fine-grained token' })).toBeDefined()
    expect(screen.getByRole('button', { name: 'Check now' })).toHaveProperty('disabled', true)
  })

  it('does not ask the server for the feed when the person is a member', async () => {
    const requests = mockApi(route('GET', '/api/v1/auth/me', () => json(me)))
    renderAt(`/w/${OTHER_WS}`)
    expect(await screen.findByText(/belongs to the workspace owner/)).toBeDefined()
    await waitFor(() => expect(requests.some((r) => r.url.includes('/monitor'))).toBe(false))
  })
})

it('reads the chat name from the export', () => {
  expect(chatNameFrom('WhatsApp Chat with QA Group.zip')).toBe('QA Group')
  expect(chatNameFrom('WhatsApp Chat - QA (web) (2).zip')).toBe('QA (web)')
  expect(chatNameFrom('QA GROUP (1).zip')).toBe('QA GROUP')
  expect(chatNameFrom('notes.txt')).toBe('')
})

it('periods start at local midnight', () => {
  const now = new Date(2026, 11, 27, 15, 30)
  const day = (d: number) => new Date(2026, 11, d).toISOString()
  expect(periodRange('today', now)).toEqual({ since: day(27), until: day(28) })
  expect(periodRange('yesterday', now)).toEqual({ since: day(26), until: day(27) })
  expect(periodRange('week', now)).toEqual({ since: day(21), until: day(28) })
})

it('reminds from the chosen time until an export was read', () => {
  const now = new Date(2026, 11, 28, 18, 5).getTime()
  const read = (day: number, hour: number) => new Date(2026, 11, day, hour).toISOString()
  const due = (remind_at: string | null, read_at: string | null) => reminderDue({ remind_at, read_at }, now)
  expect(due('18:00:00', null)).toBe(true)
  expect(due('18:00:00', read(27, 18))).toBe(true)
  expect(due('18:00:00', read(28, 9))).toBe(true)
  expect(due('18:00:00', read(28, 17))).toBe(false)
  expect(due('18:30:00', null)).toBe(false)
  expect(due(null, null)).toBe(false)
  expect(reminderDue(null, now)).toBe(false)
})
