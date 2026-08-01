import type { AuthProviderProps } from 'react-oidc-context'

// react-oidc-context (oidc-client-ts under the hood) defaults a public
// client to Authorization Code + PKCE — no extra config needed for that.
// The orchestrator never sees this flow at all; it only validates the
// access_token that comes out of it (see core/auth/oidc.py TokenVerifier).
export const oidcConfig: AuthProviderProps = {
  authority: import.meta.env.VITE_OIDC_ISSUER,
  client_id: import.meta.env.VITE_OIDC_CLIENT_ID,
  redirect_uri: window.location.origin,
  onSigninCallback: () => {
    // Strip the ?code=&state= query params Keycloak appends after redirecting back
    window.history.replaceState({}, document.title, window.location.pathname)
  },
}
