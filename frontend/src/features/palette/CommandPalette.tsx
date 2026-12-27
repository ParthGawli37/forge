import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { Icon, type IconName } from '../../components/Icon'
import { useProjects } from '../dashboard/useWorkspaceStats'
import { useHudMode } from '../hud/hudMode'
import { fuzzyScore } from './fuzzy'

export type Command = { id: string; label: string; group: string; icon: IconName; run: () => void }

/**
 * Ctrl/⌘+K command palette: jump anywhere or start an action by typing a few letters.
 * Built on <dialog>, so focus is trapped and Escape closes it natively.
 */
export function CommandPalette({
  workspaceId,
  open,
  onClose,
  onCapture,
}: {
  workspaceId: string
  open: boolean
  onClose: () => void
  onCapture: () => void
}) {
  const navigate = useNavigate()
  const dialog = useRef<HTMLDialogElement>(null)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const projects = useProjects(workspaceId)
  const [hud, setHud] = useHudMode()

  useEffect(() => {
    const d = dialog.current
    if (!d) return
    if (open && !d.open) {
      setQuery('')
      setActive(0)
      if (typeof d.showModal === 'function') d.showModal()
      else d.setAttribute('open', '')
    } else if (!open && d.open) {
      if (typeof d.close === 'function') d.close()
      else d.removeAttribute('open')
    }
  }, [open])

  const commands = useMemo<Command[]>(() => {
    const go = (to: string) => () => void navigate(to)
    const base = `/w/${workspaceId}`
    const list: Command[] = [
      { id: 'today', label: 'Today', group: 'Go to', icon: 'check', run: go(base) },
      { id: 'dash', label: 'Mission control', group: 'Go to', icon: 'dashboard', run: go(`${base}/dashboard`) },
      { id: 'projects', label: 'Projects', group: 'Go to', icon: 'folder', run: go(`${base}/projects`) },
      { id: 'assistant', label: 'Assistant', group: 'Go to', icon: 'chat', run: go(`${base}/assistant`) },
      { id: 'knowledge', label: 'Knowledge base', group: 'Go to', icon: 'book', run: go(`${base}/knowledge`) },
      { id: 'learn', label: 'Learning Lab missions', group: 'Go to', icon: 'learn', run: go(`${base}/learn`) },
      { id: 'design', label: 'Test design techniques', group: 'Go to', icon: 'flask', run: go(`${base}/design`) },
      { id: 'runs', label: 'Agent runs and approvals', group: 'Go to', icon: 'bolt', run: go(`${base}/runs`) },
      { id: 'activity', label: 'Activity, XP and time log', group: 'Go to', icon: 'trophy', run: go(`${base}/activity`) },
      { id: 'capture', label: 'Capture a screenshot for a bug report', group: 'Action', icon: 'camera', run: onCapture },
      { id: 'hud', label: hud ? 'Turn HUD mode off' : 'Turn HUD mode on', group: 'View', icon: 'hud', run: () => setHud(!hud) },
    ]
    for (const p of projects.data?.items ?? []) {
      list.push({ id: `p-${p.id}`, label: p.name, group: 'Project', icon: 'folder', run: go(`${base}/projects/${p.id}`) })
      list.push({ id: `n-${p.id}`, label: `New test case in ${p.name}`, group: 'Action', icon: 'plus', run: go(`${base}/projects/${p.id}/cases/new`) })
    }
    return list
  }, [navigate, workspaceId, projects.data, onCapture, hud, setHud])

  const results = useMemo(() => {
    if (!query.trim()) return commands.filter((c) => !c.id.startsWith('n-')).slice(0, 9)
    return commands
      .map((c) => ({ c, s: fuzzyScore(query, c.label) }))
      .filter((r) => r.s >= 0)
      .sort((a, b) => b.s - a.s)
      .slice(0, 9)
      .map((r) => r.c)
  }, [commands, query])

  const choose = (c: Command | undefined) => {
    if (!c) return
    onClose()
    c.run()
  }

  return (
    <dialog ref={dialog} className="palette" aria-label="Command palette" onClose={onClose} onCancel={onClose}>
      <input
        aria-label="Search commands"
        role="combobox"
        aria-expanded="true"
        aria-controls="palette-results"
        aria-activedescendant={results[active] ? `cmd-${results[active].id}` : undefined}
        placeholder="Jump to a project, start a test case, capture a bug…"
        value={query}
        autoFocus
        onChange={(e) => {
          setQuery(e.target.value)
          setActive(0)
        }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') {
            e.preventDefault()
            setActive((i) => Math.min(results.length - 1, i + 1))
          } else if (e.key === 'ArrowUp') {
            e.preventDefault()
            setActive((i) => Math.max(0, i - 1))
          } else if (e.key === 'Enter') {
            e.preventDefault()
            choose(results[active])
          }
        }}
      />
      <ul id="palette-results" role="listbox" aria-label="Commands">
        {results.map((c, i) => (
          <li
            key={c.id}
            id={`cmd-${c.id}`}
            role="option"
            aria-selected={i === active}
            onMouseEnter={() => setActive(i)}
            onClick={() => choose(c)}
          >
            <Icon name={c.icon} />
            {c.label}
            <span className="group">{c.group}</span>
          </li>
        ))}
        {results.length === 0 && <li className="muted">No matches. Try a project name.</li>}
      </ul>
      <div className="palette-foot">
        <span><kbd>↑</kbd> <kbd>↓</kbd> move</span>
        <span><kbd>Enter</kbd> open</span>
        <span><kbd>Esc</kbd> close</span>
      </div>
    </dialog>
  )
}
