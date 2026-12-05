import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'
import { api, ApiError, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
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

export function LoginPage() {
  const me = useMe()
  const login = useAuthMutation('/api/v1/auth/login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  if (me.data) return <Navigate to="/" replace />

  const submit = (event: FormEvent) => {
    event.preventDefault()
    login.mutate({ email, password })
  }

  return (
    <main className="auth">
      <span className="brand">
        <span className="brand-mark" aria-hidden="true" />
        FORGE
      </span>
      <h1>Log in to FORGE</h1>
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
      <p>
        New here? <Link to="/register">Create an account</Link>
      </p>
    </main>
  )
}

export function RegisterPage() {
  const me = useMe()
  const register = useAuthMutation('/api/v1/auth/register')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  if (me.data) return <Navigate to="/" replace />

  const submit = (event: FormEvent) => {
    event.preventDefault()
    register.mutate({ email, password, display_name: name })
  }

  return (
    <main className="auth">
      <span className="brand">
        <span className="brand-mark" aria-hidden="true" />
        FORGE
      </span>
      <h1>Create your FORGE account</h1>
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
