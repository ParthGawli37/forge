import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Navigate, NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { FxProvider } from '../../components/fx/FxProvider'
import { Icon } from '../../components/Icon'
import { useAuthMethods } from '../auth/useAuthMethods'
import { useMe } from '../auth/useMe'
import { canCaptureScreen, grabScreen } from '../capture/capture'
import { CaptureStudio } from '../capture/CaptureStudio'
import { CommandPalette } from '../palette/CommandPalette'
import { ShellContext } from './shellContext'

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)

/**
 * Signed-in shell: navigation, workspace switcher, command palette (Ctrl/⌘+K) and quick bug
 * capture (Alt+Shift+S). Redirects to login without a session.
 */
export function AppLayout() {
  const me = useMe()
  const methods = useAuthMethods()
  const { workspaceId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const location = useLocation()
  // The phone menu is open only on the page where it was opened, so navigating closes it.
  const [menuOpenAt, setMenuOpenAt] = useState<string | null>(null)
  const menuOpen = menuOpenAt === location.pathname
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [capture, setCapture] = useState<{ key: number; image: string | null } | null>(null)

  const logout = useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/v1/auth/logout')),
    onSettled: async () => {
      queryClient.clear() // nothing from this user may remain cached
      await navigate('/login')
    },
  })

  const openPalette = useCallback(() => setPaletteOpen(true), [])
  const startCapture = useCallback(async () => {
    setPaletteOpen(false)
    let image: string | null = null
    if (canCaptureScreen()) {
      try {
        image = await grabScreen()
      } catch {
        image = null // cancelled or blocked: open the studio so the user can paste or pick instead
      }
    }
    setCapture({ key: Date.now(), image })
  }, [])

  const shell = useMemo(() => ({ openPalette, startCapture: () => void startCapture() }), [openPalette, startCapture])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen((o) => !o)
      } else if (e.altKey && e.shiftKey && e.code === 'KeyS') {
        e.preventDefault()
        void startCapture()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [startCapture])

  if (me.isPending) return <p className="loading">Loading…</p>
  if (me.isError) return <p role="alert">Could not reach the server.</p>
  if (!me.data) return <Navigate to="/login" replace />

  const workspaces = me.data.workspaces
  const current = workspaces.find((w) => w.id === workspaceId)
  if (!workspaceId || !current) {
    return workspaces[0] ? <Navigate to={`/w/${workspaces[0].id}`} replace /> : <p>No workspace.</p>
  }
  const base = `/w/${current.id}`
  const navClass = ({ isActive }: { isActive: boolean }) => (isActive ? 'nav-link active' : 'nav-link')

  return (
    <FxProvider>
      <ShellContext.Provider value={shell}>
      <div className="shell">
        <header className="topbar">
          <strong className="brand">
            <span className="brand-mark" aria-hidden="true" />
            FORGE
          </strong>
          <button
            type="button"
            className="menu-button"
            aria-expanded={menuOpen}
            aria-controls="main-nav"
            onClick={() => setMenuOpenAt(menuOpen ? null : location.pathname)}
          >
            {menuOpen ? 'Close' : 'Menu'}
          </button>
        </header>
        <nav id="main-nav" className={menuOpen ? 'sidebar open' : 'sidebar'} aria-label="Main">
          <strong className="brand desktop-only">
            <span className="brand-mark" aria-hidden="true" />
            FORGE
          </strong>
          <label>
            Workspace
            <select value={current.id} onChange={(e) => navigate(`/w/${e.target.value}`)}>
              {workspaces.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
                </option>
              ))}
            </select>
          </label>
          <NavLink to={base} end className={navClass}>
            <Icon name="chat" /> Chat
          </NavLink>
          <NavLink to={`${base}/dashboard`} className={navClass}>
            <Icon name="dashboard" /> Mission control
          </NavLink>
          <NavLink to={`${base}/projects`} className={navClass}>
            <Icon name="folder" /> Projects
          </NavLink>
          <NavLink to={`${base}/assistant`} className={navClass}>
            <Icon name="chat" /> Assistant
          </NavLink>
          <NavLink to={`${base}/knowledge`} className={navClass}>
            <Icon name="book" /> Knowledge
          </NavLink>
          <NavLink to={`${base}/learn`} className={navClass}>
            <Icon name="learn" /> Learning Lab
          </NavLink>
          <NavLink to={`${base}/design`} className={navClass}>
            <Icon name="flask" /> Test design
          </NavLink>
          <NavLink to={`${base}/runs`} className={navClass}>
            <Icon name="bolt" /> Runs
          </NavLink>
          <NavLink to={`${base}/activity`} className={navClass}>
            <Icon name="trophy" /> Activity
          </NavLink>
          {methods.data?.models && (
            <NavLink to={`${base}/models`} className={navClass}>
              <Icon name="box" /> Models
            </NavLink>
          )}
          <NavLink to={`${base}/actors`} className={navClass}>
            <Icon name="key" /> AI actors
          </NavLink>
          <div className="sidebar-foot">
            <span className="who">
              {me.data.display_name} · {current.role === 'owner' ? 'Owner' : 'Member'}
            </span>
            <NavLink to="/account" className="nav-link">
              <Icon name="user" /> Account
            </NavLink>
            {/* Local mode signs straight back in, so logging out would do nothing. */}
            {!methods.data?.local && (
              <button type="button" className="secondary" onClick={() => logout.mutate()}>
                <Icon name="logout" /> Log out
              </button>
            )}
          </div>
        </nav>
        <div className="main-col">
          <div className="commandbar">
            <button type="button" className="search-trigger" onClick={() => setPaletteOpen(true)}>
              <Icon name="search" /> Jump to anything…
              <kbd>{isMac ? '⌘' : 'Ctrl'} K</kbd>
            </button>
            <button
              type="button"
              className="capture-trigger"
              onClick={() => void startCapture()}
              aria-label="Capture a screenshot for a bug report"
              title="Capture a screenshot (Alt+Shift+S)"
            >
              <Icon name="camera" /> <span className="label">Capture</span>
            </button>
          </div>
          <main className="content" key={location.pathname}>
            <Outlet />
          </main>
        </div>
        <CommandPalette
          workspaceId={current.id}
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          onCapture={() => void startCapture()}
        />
        {capture && (
          <CaptureStudio
            key={capture.key}
            image={capture.image}
            open
            onClose={() => setCapture(null)}
            onImage={(image) => setCapture((c) => (c ? { ...c, image } : c))}
          />
        )}
      </div>
      </ShellContext.Provider>
    </FxProvider>
  )
}
