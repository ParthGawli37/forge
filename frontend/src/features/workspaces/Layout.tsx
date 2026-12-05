import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Navigate, NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { useMe } from '../auth/useMe'

/** Signed-in shell: workspace switcher, navigation and logout. Redirects to login without a session. */
export function AppLayout() {
  const me = useMe()
  const { workspaceId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const location = useLocation()
  // The phone menu is open only on the page where it was opened, so navigating closes it.
  const [menuOpenAt, setMenuOpenAt] = useState<string | null>(null)
  const menuOpen = menuOpenAt === location.pathname
  const logout = useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/v1/auth/logout')),
    onSettled: async () => {
      queryClient.clear() // nothing from this user may remain cached
      await navigate('/login')
    },
  })

  if (me.isPending) return <p className="loading">Loading…</p>
  if (me.isError) return <p role="alert">Could not reach the server.</p>
  if (!me.data) return <Navigate to="/login" replace />

  const workspaces = me.data.workspaces
  const current = workspaces.find((w) => w.id === workspaceId)
  if (!workspaceId || !current) {
    return workspaces[0] ? <Navigate to={`/w/${workspaces[0].id}`} replace /> : <p>No workspace.</p>
  }

  return (
    <div className="shell">
      <header className="topbar">
        <strong className="brand">FORGE</strong>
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
        <strong className="brand desktop-only">FORGE</strong>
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
        <NavLink to={`/w/${current.id}`} end>
          Projects
        </NavLink>
        <NavLink to={`/w/${current.id}/assistant`}>Assistant</NavLink>
        <NavLink to={`/w/${current.id}/knowledge`}>Knowledge</NavLink>
        <NavLink to={`/w/${current.id}/design`}>Test design</NavLink>
        <span className="who">
          {me.data.display_name} · {current.role === 'owner' ? 'Owner' : 'Member'}
        </span>
        <button type="button" onClick={() => logout.mutate()}>
          Log out
        </button>
      </nav>
      <main className="content">
        <Outlet />
      </main>
    </div>
  )
}
