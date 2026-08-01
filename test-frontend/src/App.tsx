import { useAuth } from 'react-oidc-context'
import Workspace from './Workspace'

function Centered({ children }: { children: React.ReactNode }) {
  return (
    <div style={{
      display: 'flex', flexDirection: 'column', alignItems: 'center',
      justifyContent: 'center', height: '100vh', gap: 16,
    }}>
      {children}
    </div>
  )
}

export default function App() {
  const auth = useAuth()

  if (auth.isLoading) return <Centered>Loading…</Centered>

  if (auth.error) {
    return (
      <Centered>
        <p>Auth error: {auth.error.message}</p>
        <button onClick={() => auth.signinRedirect()}>Try again</button>
      </Centered>
    )
  }

  if (!auth.isAuthenticated) {
    return (
      <Centered>
        <h1 style={{ margin: 0 }}>Orchestrator test app</h1>
        <p style={{ color: '#888', maxWidth: 360, textAlign: 'center' }}>
          Log in via Keycloak — try test-admin, test-manager, or test-user to
          see different tools available in the chat.
        </p>
        <button onClick={() => auth.signinRedirect()} style={{ padding: '8px 20px' }}>
          Log in
        </button>
      </Centered>
    )
  }

  return <Workspace />
}
