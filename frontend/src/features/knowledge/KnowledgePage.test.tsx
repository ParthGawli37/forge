import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { json, me, mockApi, renderAt, route, WS } from '../../test/utils'
import { Highlighted, Markdown } from './markdown'

describe('knowledge page', () => {
  it('lists articles, searches with highlights, and opens an article', async () => {
    const requests = mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', '/api/v1/knowledge/articles', () =>
        json([{ slug: 'flaky-tests', title: 'Flaky tests', tags: ['automation'] }]),
      ),
      route('GET', '/api/v1/knowledge/search', () =>
        json([
          {
            slug: 'boundary-value-analysis',
            title: 'Boundary value analysis',
            heading: 'Example',
            snippet: 'Test the [[boundary]] itself',
            match: 'all',
          },
        ]),
      ),
      route('GET', '/api/v1/knowledge/articles/boundary-value-analysis', () =>
        json({
          slug: 'boundary-value-analysis',
          title: 'Boundary value analysis',
          tags: ['test-design'],
          body: 'Intro.\n\n## How to apply it\n1. Find ranges.\n2. Test edges.',
        }),
      ),
    )
    renderAt(`/w/${WS}/knowledge`)
    const user = userEvent.setup()
    expect(await screen.findByRole('link', { name: 'Flaky tests' })).toBeDefined()

    await user.type(screen.getByRole('searchbox'), 'boundary')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    const mark = await screen.findByText('boundary', { selector: 'mark' })
    expect(mark).toBeDefined()
    const search = requests.find((r) => new URL(r.url).pathname.endsWith('/search'))!
    expect(new URL(search.url).searchParams.get('q')).toBe('boundary')

    await user.click(screen.getByRole('link', { name: 'Boundary value analysis' }))
    expect(await screen.findByRole('heading', { name: 'How to apply it' })).toBeDefined()
    expect(screen.getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'Find ranges.',
      'Test edges.',
    ])
  })

  it('says when nothing matches', async () => {
    mockApi(
      route('GET', '/api/v1/auth/me', () => json(me)),
      route('GET', '/api/v1/knowledge/search', () => json([])),
    )
    renderAt(`/w/${WS}/knowledge?q=zebra`)
    expect(await screen.findByText('No articles match “zebra”.')).toBeDefined()
  })
})

describe('markdown renderer', () => {
  it('renders markup in article text as plain text, never as HTML', () => {
    const { container } = render(
      <Markdown source={'<img src=x onerror=alert(1)> and `<b>code</b>`\n\n- <script>x</script>'} />,
    )
    expect(container.querySelector('img, script, b')).toBeNull()
    expect(container.textContent).toContain('<img src=x onerror=alert(1)>')
    expect(container.querySelector('code')?.textContent).toBe('<b>code</b>')
  })

  it('only marks bracketed snippet text', () => {
    const { container } = render(<Highlighted text={'a [[b]] c <i>d</i>'} />)
    expect(container.querySelectorAll('mark')).toHaveLength(1)
    expect(container.querySelector('i')).toBeNull()
  })
})
