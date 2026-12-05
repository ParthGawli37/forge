import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, renderAt, route, WS } from '../../test/utils'

const CID = '55555555-5555-4555-8555-555555555555'
const msg = (id: string, role: string, content: string) => ({
  id, role, content, intent: null, confidence: null, answered_by: null, created_at: '',
})

describe('assistant page', () => {
  it('sends a message and shows the reply', async () => {
    const messages: unknown[] = []
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', `/api/v1/w/${WS}/conversations`, () =>
        json([{ id: CID, title: 'Chat', created_at: '', updated_at: '' }]),
      ),
      route('GET', `/api/v1/w/${WS}/conversations/${CID}`, () =>
        json({ id: CID, title: 'Chat', created_at: '', updated_at: '', messages }),
      ),
      route('POST', `/api/v1/w/${WS}/conversations/${CID}/messages`, () => {
        messages.push(msg('1', 'user', 'remember something'), msg('2', 'assistant', 'What should I remember?'))
        return json({ user_message: messages[0], reply: messages[1] }, 201)
      }),
    )
    renderAt(`/w/${WS}/assistant/${CID}`)
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Message'), 'remember something')
    await user.click(screen.getByRole('button', { name: 'Send' }))

    expect(await screen.findByText('What should I remember?')).toBeDefined()
    const post = requests.find((r) => r.method === 'POST')!
    expect(await post.json()).toEqual({ text: 'remember something' })
    await waitFor(() => expect((screen.getByLabelText('Message') as HTMLInputElement).value).toBe(''))
  })
})
