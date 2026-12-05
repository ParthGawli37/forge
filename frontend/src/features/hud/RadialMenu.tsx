import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { Icon, type IconName } from '../../components/Icon'

export type RadialAction = { label: string; icon: IconName; run: () => void }

/**
 * A round launcher that fans its actions out in an arc. A real menu for assistive tech: a button
 * with aria-expanded, items in a role=menu, Escape closes and returns focus.
 */
export function RadialMenu({ actions }: { actions: RadialAction[] }) {
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const button = useRef<HTMLButtonElement>(null)
  const first = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (open) first.current?.focus()
  }, [open])
  const toggle = () => {
    setActive(0)
    setOpen((o) => !o)
  }
  const close = () => {
    setOpen(false)
    button.current?.focus()
  }
  const n = actions.length
  return (
    <div className={open ? 'radial open' : 'radial'} onKeyDown={(e) => e.key === 'Escape' && close()}>
      {open && <div className="radial-scrim" aria-hidden="true" onClick={close} />}
      {open && (
        <ul role="menu" aria-label="Quick actions">
          {actions.map((a, i) => {
            // fan from straight up (90°) to straight left (180°)
            const angle = (Math.PI / 2) * (1 + i / Math.max(1, n - 1))
            const style = { '--x': `${Math.cos(angle) * 7}rem`, '--y': `${-Math.sin(angle) * 7}rem`, '--i': i } as CSSProperties
            return (
              <li key={a.label} role="none" style={style}>
                <button
                  ref={i === 0 ? first : undefined}
                  type="button"
                  role="menuitem"
                  aria-label={a.label}
                  onFocus={() => setActive(i)}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => {
                    setOpen(false)
                    a.run()
                  }}
                >
                  <Icon name={a.icon} />
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {open && actions[active] && (
        <p className="radial-readout" aria-hidden="true">
          <span>›</span> {actions[active].label}
        </p>
      )}
      <button
        ref={button}
        type="button"
        className="radial-core"
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={open ? 'Close quick actions' : 'Open quick actions'}
        onClick={toggle}
      >
        <Icon name={open ? 'close' : 'bolt'} />
      </button>
    </div>
  )
}
