import { useEffect, useState, useCallback } from 'react'
import * as api from './api'
import type { Agent, ToolPolicy, PendingApproval } from './api'
import { AlertCircleIcon, PlusIcon, TriangleAlertIcon } from 'lucide-react'

import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

interface AdminPanelProps {
  accessToken: string
  currentUsername: string
  onAgentsChanged: () => void
}

function ErrorLine({ message }: { message: string }) {
  if (!message) return null
  return (
    <Alert variant="destructive" className="mb-4">
      <AlertCircleIcon />
      <AlertDescription>{message}</AlertDescription>
    </Alert>
  )
}

export default function AdminPanel({ accessToken, currentUsername, onAgentsChanged }: AdminPanelProps) {
  return (
    <ScrollArea className="flex-1">
      <div className="mx-auto w-full max-w-4xl p-6">
        <Tabs defaultValue="agents" className="gap-6">
          <TabsList>
            <TabsTrigger value="agents">Agents</TabsTrigger>
            <TabsTrigger value="policies">Tool policies</TabsTrigger>
            <TabsTrigger value="approvals">Pending approvals</TabsTrigger>
          </TabsList>

          <TabsContent value="agents">
            <AgentsTab accessToken={accessToken} onChanged={onAgentsChanged} />
          </TabsContent>
          <TabsContent value="policies">
            <PoliciesTab accessToken={accessToken} />
          </TabsContent>
          <TabsContent value="approvals">
            <ApprovalsTab accessToken={accessToken} currentUsername={currentUsername} />
          </TabsContent>
        </Tabs>
      </div>
    </ScrollArea>
  )
}

// ── Agents ───────────────────────────────────────────────────────────────────

function AgentsTab({ accessToken, onChanged }: { accessToken: string; onChanged: () => void }) {
  const [agents, setAgents] = useState<Agent[]>([])
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<Partial<Agent> | null>(null)

  const refresh = useCallback(() => {
    api.listAgents(accessToken).then(setAgents).catch(e => setError(e.message))
  }, [accessToken])

  useEffect(() => { refresh() }, [refresh])

  async function save() {
    if (!editing) return
    try {
      const rolesArr = (editing as unknown as { allowed_roles_raw?: string }).allowed_roles_raw
        ?.split(',').map(r => r.trim()).filter(Boolean) ?? editing.allowed_roles ?? []
      const payload = {
        name: editing.name ?? '', system_prompt: editing.system_prompt ?? '',
        mcp_servers: editing.mcp_servers ?? [], model: editing.model ?? null,
        allowed_roles: rolesArr,
      }
      if (editing.agent_id) await api.updateAgent(accessToken, editing.agent_id, payload)
      else await api.createAgent(accessToken, payload)
      setEditing(null)
      refresh()
      onChanged()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div>
      <ErrorLine message={error} />

      <Card className="py-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="pl-4">Name</TableHead>
              <TableHead>MCP servers</TableHead>
              <TableHead>Allowed roles</TableHead>
              <TableHead className="pr-4" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {agents.length === 0 && (
              <TableRow>
                <TableCell colSpan={4} className="text-muted-foreground py-6 text-center">
                  No agents registered.
                </TableCell>
              </TableRow>
            )}
            {agents.map(a => (
              <TableRow key={a.agent_id}>
                <TableCell className="pl-4 font-medium">{a.name}</TableCell>
                <TableCell className="text-muted-foreground font-mono text-xs">
                  {a.mcp_servers.join(', ') || '—'}
                </TableCell>
                <TableCell>
                  {a.allowed_roles.length
                    ? <div className="flex flex-wrap gap-1">{a.allowed_roles.map(r => <Badge key={r} variant="secondary">{r}</Badge>)}</div>
                    : <span className="text-muted-foreground text-xs">any authenticated user</span>}
                </TableCell>
                <TableCell className="pr-4">
                  <div className="flex justify-end gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setEditing({ ...a, ['allowed_roles_raw' as never]: a.allowed_roles.join(', ') })}
                    >
                      Edit
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-destructive hover:bg-destructive/10 hover:text-destructive"
                      onClick={() => api.deleteAgent(accessToken, a.agent_id).then(() => { refresh(); onChanged() })}
                    >
                      Delete
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      {!editing && (
        <Button className="mt-4" onClick={() => setEditing({})}>
          <PlusIcon />
          New agent
        </Button>
      )}

      {editing && (
        <Card className="mt-4">
          <CardHeader>
            <CardTitle>{editing.agent_id ? 'Edit agent' : 'New agent'}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="flex flex-col gap-2">
              <Label htmlFor="agent-name">Name</Label>
              <Input
                id="agent-name"
                value={editing.name ?? ''}
                onChange={e => setEditing({ ...editing, name: e.target.value })}
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor="agent-prompt">System prompt</Label>
              <Textarea
                id="agent-prompt"
                rows={5}
                value={editing.system_prompt ?? ''}
                onChange={e => setEditing({ ...editing, system_prompt: e.target.value })}
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor="agent-mcp">MCP servers</Label>
              <Input
                id="agent-mcp"
                placeholder="http://localhost:8001, …"
                value={(editing.mcp_servers ?? []).join(', ')}
                onChange={e => setEditing({ ...editing, mcp_servers: e.target.value.split(',').map(s => s.trim()).filter(Boolean) })}
              />
              <p className="text-muted-foreground text-xs">Comma-separated URLs.</p>
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor="agent-roles">Allowed roles</Label>
              <Input
                id="agent-roles"
                placeholder="manager, user"
                defaultValue={(editing as unknown as { allowed_roles_raw?: string }).allowed_roles_raw ?? ''}
                onChange={e => setEditing({ ...editing, ['allowed_roles_raw' as never]: e.target.value } as Partial<Agent>)}
              />
              <p className="text-muted-foreground text-xs">
                Comma-separated. Empty = any authenticated user.
              </p>
            </div>
            <div className="flex gap-2">
              <Button onClick={save}>Save</Button>
              <Button variant="outline" onClick={() => setEditing(null)}>Cancel</Button>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

// ── Tool policies ──────────────────────────────────────────────────────────────

function PoliciesTab({ accessToken }: { accessToken: string }) {
  const [policies, setPolicies] = useState<ToolPolicy[]>([])
  const [error, setError] = useState('')
  const [newTool, setNewTool] = useState('')
  const [newRoles, setNewRoles] = useState('')
  const [newApprover, setNewApprover] = useState('')

  const refresh = useCallback(() => {
    api.listToolPolicies(accessToken).then(setPolicies).catch(e => setError(e.message))
  }, [accessToken])

  useEffect(() => { refresh() }, [refresh])

  async function submit() {
    try {
      await api.setToolPolicy(accessToken, newTool.trim(), newRoles.split(',').map(r => r.trim()).filter(Boolean), newApprover.trim())
      setNewTool(''); setNewRoles(''); setNewApprover('')
      refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div>
      <p className="text-muted-foreground mb-4 text-sm">
        No row for a tool = default-deny for any <code className="font-mono">restricted: true</code> tool.
        Unrestricted tools don't need an entry.
      </p>

      <ErrorLine message={error} />

      <Card className="py-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="pl-4">Tool</TableHead>
              <TableHead>Allowed roles</TableHead>
              <TableHead>Approver role</TableHead>
              <TableHead>Updated by</TableHead>
              <TableHead className="pr-4" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {policies.length === 0 && (
              <TableRow>
                <TableCell colSpan={5} className="text-muted-foreground py-6 text-center">
                  No tool policies set.
                </TableCell>
              </TableRow>
            )}
            {policies.map(p => (
              <TableRow key={p.tool_name}>
                <TableCell className="pl-4 font-mono text-xs">{p.tool_name}</TableCell>
                <TableCell>
                  {p.allowed_roles.length
                    ? <div className="flex flex-wrap gap-1">{p.allowed_roles.map(r => <Badge key={r} variant="secondary">{r}</Badge>)}</div>
                    : '—'}
                </TableCell>
                <TableCell>{p.approver_role || '—'}</TableCell>
                <TableCell className="text-muted-foreground">{p.updated_by ?? '—'}</TableCell>
                <TableCell className="pr-4">
                  <div className="flex justify-end">
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-destructive hover:bg-destructive/10 hover:text-destructive"
                      onClick={() => api.deleteToolPolicy(accessToken, p.tool_name).then(refresh)}
                    >
                      Delete
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <Card className="mt-4">
        <CardHeader><CardTitle>Set policy</CardTitle></CardHeader>
        <CardContent className="flex flex-wrap items-end gap-3">
          <div className="flex min-w-48 flex-1 flex-col gap-2">
            <Label htmlFor="pol-tool">Tool name</Label>
            <Input id="pol-tool" value={newTool} onChange={e => setNewTool(e.target.value)} />
          </div>
          <div className="flex min-w-48 flex-1 flex-col gap-2">
            <Label htmlFor="pol-roles">Allowed roles</Label>
            <Input id="pol-roles" placeholder="manager, user" value={newRoles} onChange={e => setNewRoles(e.target.value)} />
          </div>
          <div className="flex min-w-48 flex-1 flex-col gap-2">
            <Label htmlFor="pol-approver">Approver role</Label>
            <Input id="pol-approver" placeholder="high-risk only" value={newApprover} onChange={e => setNewApprover(e.target.value)} />
          </div>
          <Button onClick={submit} disabled={!newTool.trim()}>Set policy</Button>
        </CardContent>
      </Card>
    </div>
  )
}

// ── Pending approvals ──────────────────────────────────────────────────────────

function ApprovalsTab({ accessToken, currentUsername }: { accessToken: string; currentUsername: string }) {
  const [role, setRole] = useState('admin')
  const [approvals, setApprovals] = useState<PendingApproval[]>([])
  const [error, setError] = useState('')

  const refresh = useCallback(() => {
    api.listPendingApprovals(accessToken, role).then(setApprovals).catch(e => setError(e.message))
  }, [accessToken, role])

  useEffect(() => { refresh() }, [refresh])

  async function decide(id: string, approved: boolean) {
    try {
      await api.respondApproval(accessToken, id, approved, currentUsername)
      refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div>
      <p className="text-muted-foreground mb-4 text-sm">
        There's no escalation service in this test setup — this is where a high-risk
        request (e.g. <code className="font-mono">process_payment</code>) actually gets resolved.
      </p>

      <div className="mb-4 flex max-w-xs flex-col gap-2">
        <Label htmlFor="approver-role">Approver role</Label>
        <Input id="approver-role" value={role} onChange={e => setRole(e.target.value)} />
      </div>

      <ErrorLine message={error} />

      {approvals.length === 0 && (
        <p className="text-muted-foreground text-sm">No pending approvals for this role.</p>
      )}

      <div className="flex flex-col gap-3">
        {approvals.map(a => (
          <Card key={a.approval_id} className="border-warning/40">
            <CardHeader className="flex-row items-center gap-2">
              <TriangleAlertIcon className="text-warning size-4" />
              <CardTitle className="font-mono text-sm">{a.tool}</CardTitle>
              <Badge variant="warning">{a.risk}</Badge>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              <pre className="bg-muted overflow-x-auto rounded-md p-3 font-mono text-xs">
                {JSON.stringify(a.args, null, 2)}
              </pre>
              <div className="flex gap-2">
                <Button variant="success" size="sm" onClick={() => decide(a.approval_id, true)}>Approve</Button>
                <Button variant="destructive" size="sm" onClick={() => decide(a.approval_id, false)}>Reject</Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  )
}
