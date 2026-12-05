import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { Highlighted, Markdown } from './markdown'

/** Browse and search the QA knowledge base. The search term lives in the URL (?q=). */
export function KnowledgePage() {
  const { workspaceId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const [draft, setDraft] = useState(q)

  const articles = useQuery({
    queryKey: queryKeys.knowledgeArticles,
    queryFn: async () => unwrap(await api.GET('/api/v1/knowledge/articles')),
    enabled: !q,
  })
  const results = useQuery({
    queryKey: queryKeys.knowledgeSearch(q),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/knowledge/search', { params: { query: { q, limit: 10 } } })),
    enabled: !!q,
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    const term = draft.trim()
    setParams(term ? { q: term } : {})
  }

  const href = (slug: string) => `/w/${workspaceId}/knowledge/${slug}`
  return (
    <section>
      <h1>Knowledge</h1>
      <p className="muted">Short, original guides to QA techniques. The assistant answers from these.</p>
      <form className="inline-form" role="search" onSubmit={submit}>
        <label htmlFor="kb-search">Search</label>
        <input
          id="kb-search"
          type="search"
          value={draft}
          maxLength={300}
          placeholder="e.g. boundary values"
          onChange={(e) => setDraft(e.target.value)}
        />
        <button type="submit">Search</button>
      </form>
      <ErrorNote error={articles.error ?? results.error} />
      {q ? (
        results.data && (
          <>
            {results.data.length === 0 ? (
              <p>No articles match “{q}”.</p>
            ) : (
              results.data[0].match === 'any' && <p className="muted">No exact match. Closest articles:</p>
            )}
            <ul className="list">
              {results.data.map((hit) => (
                <li key={hit.slug}>
                  <Link to={href(hit.slug)}>{hit.title}</Link>
                  {hit.heading !== hit.title && <span className="muted"> · {hit.heading}</span>}
                  <p className="muted">
                    <Highlighted text={hit.snippet} />
                  </p>
                </li>
              ))}
            </ul>
          </>
        )
      ) : (
        <ul className="list">
          {articles.data?.map((a) => (
            <li key={a.slug}>
              <Link to={href(a.slug)}>{a.title}</Link>
              <span className="muted"> · {a.tags.join(', ')}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function ArticlePage() {
  const { workspaceId = '', slug = '' } = useParams()
  const article = useQuery({
    queryKey: queryKeys.knowledgeArticle(slug),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/knowledge/articles/{slug}', { params: { path: { slug } } })),
  })
  return (
    <article className="kb-article">
      <p>
        <Link to={`/w/${workspaceId}/knowledge`}>← Knowledge</Link>
      </p>
      <ErrorNote error={article.error} />
      {article.data && (
        <>
          <h1>{article.data.title}</h1>
          <p className="muted">{article.data.tags.join(', ')}</p>
          <Markdown source={article.data.body} />
        </>
      )}
    </article>
  )
}
