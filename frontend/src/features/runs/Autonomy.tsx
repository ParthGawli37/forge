import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'

import { allowed, LEVEL_TEXT, LEVELS, type AutonomyLevel } from './autonomyLevels'

/** Choose how much FORGE may do on its own for a new run, within the workspace's limit. */
export function AutonomyPicker({
  value,
  onChange,
  cap,
}: {
  value: AutonomyLevel
  onChange: (level: AutonomyLevel) => void
  cap: string
}) {
  return (
    <fieldset className="autonomy">
      <legend>How much may FORGE do on its own?</legend>
      {LEVELS.map((level) => {
        const ok = allowed(level, cap)
        return (
          <label key={level} className={ok ? undefined : 'muted'}>
            <input
              type="radio"
              name="autonomy"
              value={level}
              checked={value === level}
              disabled={!ok}
              onChange={() => onChange(level)}
            />
            <strong>{LEVEL_TEXT[level].label}</strong>: {LEVEL_TEXT[level].help}
            {!ok && ' A workspace owner can allow this.'}
          </label>
        )
      })}
    </fieldset>
  )
}

/** Owner-only: the most any run in this workspace may do without asking. */
export function AutonomyLimit({ workspaceId, cap }: { workspaceId: string; cap: string }) {
  const queryClient = useQueryClient()
  const change = useMutation({
    mutationFn: async (level: AutonomyLevel) =>
      unwrap(
        await api.PATCH('/api/v1/w/{workspace_id}', {
          params: { path: { workspace_id: workspaceId } },
          body: { max_autonomy: level },
        }),
      ),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.me })
    },
  })
  return (
    <div className="row">
      <label>
        Workspace limit for runs
        <select
          value={cap}
          disabled={change.isPending}
          onChange={(e) => change.mutate(e.target.value as AutonomyLevel)}
        >
          {LEVELS.map((level) => (
            <option key={level} value={level}>
              {LEVEL_TEXT[level].label}
            </option>
          ))}
        </select>
      </label>
      <span className="muted">Only owners see this. It applies to everyone's new runs.</span>
      <ErrorNote error={change.error} />
    </div>
  )
}
