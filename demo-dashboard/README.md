# Demo dashboard

The orchestrator's demo app: Keycloak login (PKCE), chat with approval cards and a session
list, built on `@bitswan/orchestrator-ui`, and an admin panel for agents, tool policies and
pending approvals.

`docker compose up --build` in the repository root runs it at <http://localhost:5173>. For
development against an orchestrator on your machine:

```bash
cp .env.example .env
npm ci
npm run dev
```

The UI package is linked from `../packages/orchestrator-ui`: after changing its `src/`, run
`npm run build` there.
