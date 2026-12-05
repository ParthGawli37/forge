import { ApiError } from '../api/client'

/** Shows a backend error message, or a generic one for network failures. Renders nothing without an error. */
export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null
  const text = error instanceof ApiError ? error.message : 'Something went wrong. Try again.'
  return (
    <p role="alert" className="error">
      {text}
    </p>
  )
}
