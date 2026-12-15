import { useAuth } from 'react-oidc-context'
import { AlertCircleIcon } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Alert, AlertTitle, AlertDescription } from '@/components/ui/alert'
import Workspace from './Workspace'
import { DEV_NO_AUTH } from './devAuth'

function Centered({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-screen flex-col items-center justify-center gap-4 p-6">
      {children}
    </div>
  )
}

export default function App() {
  const auth = useAuth()

  // Before the OIDC gates: with auth disabled there is no provider to wait on.
  if (DEV_NO_AUTH) {
    return <Workspace />
  }

  if (auth.isLoading) {
    return <Centered><p className="text-muted-foreground text-sm">Loading…</p></Centered>
  }

  if (auth.error) {
    return (
      <Centered>
        <Alert variant="destructive" className="max-w-md">
          <AlertCircleIcon />
          <AlertTitle>Authentication failed</AlertTitle>
          <AlertDescription>{auth.error.message}</AlertDescription>
        </Alert>
        <Button onClick={() => auth.signinRedirect()}>Try again</Button>
      </Centered>
    )
  }

  if (!auth.isAuthenticated) {
    return (
      <Centered>
        <Card className="w-full max-w-sm">
          <CardContent className="flex flex-col items-center gap-4 text-center">
            <h1 className="text-xl font-semibold">Orchestrator test app</h1>
            <p className="text-muted-foreground text-sm">
              Log in via Keycloak — try <code className="font-mono">test-admin</code>,{' '}
              <code className="font-mono">test-manager</code> or{' '}
              <code className="font-mono">test-user</code> to see different tools
              available in the chat.
            </p>
            <Button className="w-full" onClick={() => auth.signinRedirect()}>
              Log in
            </Button>
          </CardContent>
        </Card>
      </Centered>
    )
  }

  return <Workspace />
}
