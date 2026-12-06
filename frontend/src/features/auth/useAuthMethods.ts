import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'

export type AuthMethods = Schemas['MethodsRead']

/** Which sign-in methods this install offers (password, Google, single-user local mode). */
export function useAuthMethods() {
  return useQuery({
    queryKey: queryKeys.authMethods,
    queryFn: async (): Promise<AuthMethods> => unwrap(await api.GET('/api/v1/auth/methods')),
    staleTime: 5 * 60_000,
    retry: false,
  })
}

/** A full-page navigation to the backend, which redirects to Google. Never a fetch: the browser
 * must leave the app so Google's consent screen and the redirect back work. */
export function googleStartUrl(options: { next?: string; intent?: 'link' } = {}): string {
  const params = new URLSearchParams()
  if (options.next && options.next !== '/') params.set('next', options.next)
  if (options.intent) params.set('intent', options.intent)
  const query = params.toString()
  return `/api/v1/auth/google/start${query ? `?${query}` : ''}`
}

/** Plain-language text for the error codes the Google callback puts in ?error=. */
export const AUTH_ERRORS: Record<string, string> = {
  google_cancelled: 'Google sign-in was cancelled. Try again when you are ready.',
  google_state: 'That sign-in link expired or was opened in another browser. Please try again.',
  google_failed: 'Google could not confirm your account. Please try again.',
  google_unavailable: 'Google is not reachable right now. Try again in a moment.',
  google_email_unverified: 'Your Google account email is not verified, so FORGE cannot use it.',
  google_account_exists:
    'An account with this email already exists. Log in with your password, then connect Google from Account.',
  google_already_linked: 'That Google account is already connected to another FORGE user.',
  google_other_linked: 'Your account is already connected to a different Google account.',
  account_disabled: 'This account is disabled. Ask your workspace owner for help.',
  signed_out: 'Your session ended. Log in again to continue.',
}

export const authErrorText = (code: string | null): string | null =>
  code ? (AUTH_ERRORS[code] ?? 'Sign-in did not complete. Please try again.') : null
