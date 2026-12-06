import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import { api, ApiError, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { authErrorText, googleStartUrl, useAuthMethods } from './useAuthMethods'
import { useMe } from './useMe'

function errorText(error: unknown): string | null {
  if (!error) return null
  if (error instanceof ApiError) {
    if (error.code === 'validation_error') return 'Check the fields: passwords need at least 12 characters.'
    return error.message
  }
  return 'Something went wrong. Try again.'
}

function useAuthMutation(path: '/api/v1/auth/login' | '/api/v1/auth/register') {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  return useMutation({
    mutationFn: async (body: { email: string; password: string; display_name?: string }) =>
      path === '/api/v1/auth/login'
        ? unwrap(await api.POST(path, { body }))
        : unwrap(await api.POST(path, { body: { display_name: '', ...body } })),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.me })
      await navigate('/')
    },
  })
}

/** Google's multicolour "G", drawn inline (no third-party request, CSP-safe). */
function GoogleMark() {
  return (
    <svg className="google-mark" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  )
}

export function GoogleButton({ label = 'Continue with Google', next, intent }: { label?: string; next?: string; intent?: 'link' }) {
  // A link, not a fetch: the whole page goes to Google and comes back to the backend.
  return (
    <a className="google-button" href={googleStartUrl({ next, intent })}>
      <GoogleMark />
      <span>{label}</span>
    </a>
  )
}

function Brand() {
  return (
    <span className="brand">
      <span className="brand-mark" aria-hidden="true" />
      FORGE
    </span>
  )
}

/** Local mode: FORGE runs on the user's own computer for one person, so there is no login. */
function LocalEntry() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const started = useRef(false)
  const enter = useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/v1/auth/local')),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.me })
      await navigate('/', { replace: true })
    },
  })
  useEffect(() => {
    if (started.current) return // once, also under React's double-invoked effects
    started.current = true
    enter.mutate()
  }, [enter])

  return (
    <main className="auth" aria-busy={enter.isPending}>
      <Brand />
      <h1>Entering FORGE…</h1>
      {enter.error ? (
        <>
          <p role="alert">{errorText(enter.error)}</p>
          <button type="button" onClick={() => enter.mutate()}>
            Try again
          </button>
        </>
      ) : (
        <p className="muted">Local mode: no login needed on this computer.</p>
      )}
    </main>
  )
}

export function LoginPage() {
  const me = useMe()
  const methods = useAuthMethods()
  const login = useAuthMutation('/api/v1/auth/login')
  const [params] = useSearchParams()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  if (me.data) return <Navigate to="/" replace />
  if (methods.data?.local) return <LocalEntry />

  // Until the methods load (or if they fail) show the password form: it works on every install
  // that has it, and the backend refuses it with a clear message where it is turned off.
  const showGoogle = methods.data?.google ?? false
  const showPassword = methods.data?.password ?? true
  const callbackError = authErrorText(params.get('error'))

  const submit = (event: FormEvent) => {
    event.preventDefault()
    login.mutate({ email, password })
  }

  return (
    <main className="auth">
      <Brand />
      <h1>Log in to FORGE</h1>
      {callbackError && (
        <p role="alert" className="auth-notice">
          {callbackError}
        </p>
      )}
      {showGoogle && <GoogleButton />}
      {showGoogle && showPassword && (
        <p className="auth-divider" role="separator">
          <span>or use your email</span>
        </p>
      )}
      {showPassword && (
      <form onSubmit={submit}>
        <label>
          Email
          <input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Password
          <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {login.error && <p role="alert">{errorText(login.error)}</p>}
        <button type="submit" disabled={login.isPending}>
          {login.isPending ? 'Logging in…' : 'Log in'}
        </button>
      </form>
      )}
      {showPassword && (
        <p>
          New here? <Link to="/register">Create an account</Link>
        </p>
      )}
      {showGoogle && !showPassword && <p className="muted">New here? Continuing with Google creates your account.</p>}
    </main>
  )
}

export function RegisterPage() {
  const me = useMe()
  const methods = useAuthMethods()
  const register = useAuthMutation('/api/v1/auth/register')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  if (me.data) return <Navigate to="/" replace />
  if (methods.data && (methods.data.local || !methods.data.password)) return <Navigate to="/login" replace />
  const showGoogle = methods.data?.google ?? false

  const submit = (event: FormEvent) => {
    event.preventDefault()
    register.mutate({ email, password, display_name: name })
  }

  return (
    <main className="auth">
      <Brand />
      <h1>Create your FORGE account</h1>
      {showGoogle && (
        <>
          <GoogleButton label="Sign up with Google" />
          <p className="auth-divider" role="separator">
            <span>or with your email</span>
          </p>
        </>
      )}
      <form onSubmit={submit}>
        <label>
          Your name
          <input required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          Email
          <input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Password (at least 12 characters)
          <input type="password" autoComplete="new-password" required minLength={12} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {register.error && <p role="alert">{errorText(register.error)}</p>}
        <button type="submit" disabled={register.isPending}>
          {register.isPending ? 'Creating…' : 'Create account'}
        </button>
      </form>
      <p>
        Already registered? <Link to="/login">Log in</Link>
      </p>
    </main>
  )
}

const METHOD_LABELS: Record<string, string> = { password: 'Email and password', google: 'Google' }

/** The signed-in user's account: how they sign in, and connecting Google. */
export function AccountPage() {
  const me = useMe()
  const methods = useAuthMethods()
  const [params] = useSearchParams()

  if (me.isPending) return <p className="center">Loading…</p>
  if (!me.data) return <Navigate to="/login" replace />

  const linked = me.data.sign_in_methods.includes('google')
  const error = authErrorText(params.get('error'))
  const firstWorkspace = me.data.workspaces[0]

  return (
    <main className="auth account">
      <Brand />
      <h1>Your account</h1>
      {params.get('google') === 'linked' && (
        <p role="status" className="auth-notice ok">
          Google is connected. You can now sign in with it.
        </p>
      )}
      {error && (
        <p role="alert" className="auth-notice">
          {error}
        </p>
      )}
      <dl className="account-facts">
        <dt>Name</dt>
        <dd>{me.data.display_name}</dd>
        <dt>Email</dt>
        <dd>{me.data.email}</dd>
        <dt>Signs in with</dt>
        <dd>
          {me.data.sign_in_methods.length
            ? me.data.sign_in_methods.map((m) => METHOD_LABELS[m] ?? m).join(', ')
            : methods.data?.local
              ? 'Local mode (no login on this computer)'
              : 'No sign-in method yet'}
        </dd>
      </dl>
      {methods.data?.google && !linked && (
        <>
          <p className="muted">Connect a Google account to sign in with one click.</p>
          <GoogleButton label="Connect Google" intent="link" />
        </>
      )}
      <p>
        <Link to={firstWorkspace ? `/w/${firstWorkspace.id}` : '/'}>Back to FORGE</Link>
      </p>
    </main>
  )
}
