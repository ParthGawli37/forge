import { Fragment, type ReactNode } from 'react'

/**
 * A deliberately tiny Markdown renderer for knowledge articles: `##`/`###` headings, paragraphs,
 * `-` and `1.` lists, and `inline code`. It builds React elements from text and never sets HTML,
 * so article content cannot inject markup or scripts.
 */
export function Markdown({ source }: { source: string }) {
  const blocks: ReactNode[] = []
  const lines = source.replace(/\r\n/g, '\n').split('\n')
  let i = 0
  while (i < lines.length) {
    const line = lines[i]
    if (!line.trim()) {
      i++
    } else if (/^#{2,3} /.test(line)) {
      const level = line.startsWith('### ') ? 3 : 2
      const text = line.replace(/^#{2,3} /, '')
      blocks.push(level === 2 ? <h2 key={i}>{inline(text)}</h2> : <h3 key={i}>{inline(text)}</h3>)
      i++
    } else if (/^(- |\d+\. )/.test(line)) {
      const ordered = /^\d+\. /.test(line)
      const marker = ordered ? /^\d+\. / : /^- /
      const items: ReactNode[] = []
      const start = i
      while (i < lines.length && marker.test(lines[i])) {
        items.push(<li key={i}>{inline(lines[i].replace(marker, ''))}</li>)
        i++
      }
      blocks.push(ordered ? <ol key={start}>{items}</ol> : <ul key={start}>{items}</ul>)
    } else {
      const start = i
      const para: string[] = []
      while (i < lines.length && lines[i].trim() && !/^(#{2,3} |- |\d+\. )/.test(lines[i])) {
        para.push(lines[i])
        i++
      }
      blocks.push(<p key={start}>{inline(para.join(' '))}</p>)
    }
  }
  return <>{blocks}</>
}

function inline(text: string): ReactNode {
  return text.split(/(`[^`]+`)/).map((part, i) =>
    part.startsWith('`') && part.endsWith('`') && part.length > 1 ? (
      <code key={i}>{part.slice(1, -1)}</code>
    ) : (
      <Fragment key={i}>{part}</Fragment>
    ),
  )
}

/** Renders a search snippet, turning the API's [[matched words]] markers into <mark>. */
export function Highlighted({ text }: { text: string }) {
  return (
    <>
      {text.split(/(\[\[[^\]]*\]\])/).map((part, i) =>
        part.startsWith('[[') && part.endsWith(']]') ? (
          <mark key={i}>{part.slice(2, -2)}</mark>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  )
}
