import { Navigate } from 'react-router'
import { useAuthMethods } from '../auth/useAuthMethods'
import { ProvidersPage } from './ProvidersPage'

/** The Models page, only when this install has model connections switched on
 * (MODEL_PROVIDERS_ENABLED). Otherwise an old bookmark lands on AI actors, where Claude or
 * another assistant connects to FORGE instead. */
export function ModelsRoute() {
  const methods = useAuthMethods()
  if (methods.isPending) return null
  if (!methods.data?.models) return <Navigate to="../actors" relative="path" replace />
  return <ProvidersPage />
}
