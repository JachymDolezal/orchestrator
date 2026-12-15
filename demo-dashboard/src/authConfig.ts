import type { AuthProviderProps } from 'react-oidc-context'

// react-oidc-context (oidc-client-ts under the hood) defaults a public
// client to Authorization Code + PKCE — no extra config needed for that.
// The orchestrator never sees this flow at all; it only validates the
// access_token that comes out of it (see core/auth/oidc.py TokenVerifier).
// Placeholders keep UserManager constructible when the OIDC vars are unset —
// AuthProvider still mounts in DEV_NO_AUTH mode, it just never signs in.
export const oidcConfig: AuthProviderProps = {
  authority: import.meta.env.VITE_OIDC_ISSUER ?? 'http://localhost:8080/realms/orchestrator',
  client_id: import.meta.env.VITE_OIDC_CLIENT_ID ?? 'dashboard',
  redirect_uri: window.location.origin,
  onSigninCallback: () => {
    // Strip the ?code=&state= query params Keycloak appends after redirecting back
    window.history.replaceState({}, document.title, window.location.pathname)
  },
}
