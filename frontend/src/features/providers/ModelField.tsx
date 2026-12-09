import { useId, useState } from 'react'
import type { ModelListState } from './useModelList'

/** Long lists (OpenRouter, NVIDIA) get a filter box above the dropdown. */
const FILTER_FROM = 15

/**
 * Model dropdown filled from the provider's live list, with typing as the fallback when the list
 * can't be fetched or the owner prefers it (ADR 0039).
 */
export function ModelField({
  providerLabel,
  needsKey,
  listing,
  value,
  onChange,
  placeholder,
}: {
  providerLabel: string
  needsKey: boolean
  listing: ModelListState & { retry: () => void }
  value: string
  onChange: (model: string) => void
  placeholder: string
}) {
  const [typing, setTyping] = useState(false)
  const [filter, setFilter] = useState('')
  const statusId = useId()
  const models = listing.status === 'ready' ? listing.models : []
  const dropdown = !typing && models.length > 0
  const needle = filter.trim().toLowerCase()
  const shown = needle
    ? models.filter((m) => m.id.toLowerCase().includes(needle) || m.label.toLowerCase().includes(needle))
    : models
  // Keep the current choice visible even when the filter hides it.
  const options = shown.some((m) => m.id === value) || !value ? shown : [{ id: value, label: value }, ...shown]

  let status: string
  if (listing.status === 'waiting') {
    status = needsKey ? `Enter your API key to load ${providerLabel}'s models.` : `Models from ${providerLabel} will appear here.`
  } else if (listing.status === 'loading') status = `Loading ${providerLabel}'s models…`
  else if (listing.status === 'failed') status = `Couldn't load the model list: ${listing.reason.replace(/\.?$/, '.')} Type the model id instead.`
  else if (models.length === 0) status = `${providerLabel} listed no models. Type the model id instead.`
  else status = `${models.length} model${models.length === 1 ? '' : 's'} available from ${providerLabel}.`

  return (
    <div className="model-field">
      <div className="row">
        {dropdown && models.length >= FILTER_FROM && (
          <label>
            Filter models{' '}
            <input type="search" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="e.g. llama" />
          </label>
        )}
        {dropdown ? (
          <label style={{ flex: '1 1 18rem' }}>
            Model{' '}
            <select value={value} onChange={(e) => onChange(e.target.value)} aria-describedby={statusId} required>
              {options.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label === m.id ? m.id : `${m.label} (${m.id})`}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <label style={{ flex: '1 1 18rem' }}>
            Model{' '}
            <input
              value={value}
              placeholder={placeholder}
              onChange={(e) => onChange(e.target.value)}
              maxLength={200}
              aria-describedby={statusId}
              required
            />
          </label>
        )}
        {models.length > 0 && (
          <button type="button" className="secondary" onClick={() => setTyping(!typing)}>
            {typing ? 'Pick from the list' : 'Type a model id'}
          </button>
        )}
        {listing.status === 'failed' && (
          <button type="button" className="secondary" onClick={listing.retry}>
            Try again
          </button>
        )}
      </div>
      <p id={statusId} className="muted" role="status" aria-live="polite">
        {status}
      </p>
    </div>
  )
}
