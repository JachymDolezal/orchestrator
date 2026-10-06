/** Dev-only bypass for running against an orchestrator started with
 *  AUTH_DISABLED=true. Never enable this against a real deployment.
 *
 *  Two constraints shape this. The orchestrator skips signature verification
 *  when AUTH_DISABLED is set, but HTTPBearer still rejects a request with no
 *  Authorization header at all (api/deps.py) — so the UI must send *some*
 *  token. And Workspace derives roles by decoding that token client-side. A
 *  JWT-shaped unsigned token satisfies both, so rolesFromToken and every
 *  Bearer header keep working untouched.
 */

export const DEV_NO_AUTH = import.meta.env.VITE_DEV_NO_AUTH === 'true'

export const DEV_USERNAME = import.meta.env.VITE_DEV_USERNAME ?? 'local-dev'

// Keep in sync with the orchestrator's AUTH_DISABLED_ROLES, otherwise the UI
// and the server disagree about what this user may do.
const DEV_ROLES = (import.meta.env.VITE_DEV_ROLES ?? 'admin')
  .split(',')
  .map((r: string) => r.trim())
  .filter(Boolean)

function b64url(value: unknown): string {
  return btoa(JSON.stringify(value))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')
}

export const DEV_TOKEN = DEV_NO_AUTH
  ? [
      b64url({ alg: 'none', typ: 'JWT' }),
      b64url({
        sub: DEV_USERNAME,
        preferred_username: DEV_USERNAME,
        realm_access: { roles: DEV_ROLES },
      }),
      '',
    ].join('.')
  : ''
