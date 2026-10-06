/** Decodes a JWT payload client-side for display only — this is NOT
 * verification. The orchestrator independently verifies the signature on
 * every request (core/auth/oidc.py); the frontend never needs to. */
export function decodeJwtPayload(token: string): Record<string, unknown> {
  try {
    const payload = token.split('.')[1]
    const json = atob(payload.replace(/-/g, '+').replace(/_/g, '/'))
    return JSON.parse(decodeURIComponent(escape(json)))
  } catch {
    return {}
  }
}

export function rolesFromToken(token: string): string[] {
  const claims = decodeJwtPayload(token)
  const realmAccess = claims.realm_access as { roles?: string[] } | undefined
  return realmAccess?.roles ?? []
}
