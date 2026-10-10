#!/usr/bin/env bash
# Registers the invoice-processor agent + tool role policy against a running
# orchestrator (must be started with .env.testfrontend — real Keycloak auth).
# Safe to re-run any time the test DB gets reset (scripts/testdb_down.sh wipes it).
set -euo pipefail

KC_URL="http://localhost:8080/realms/orchestrator/protocol/openid-connect/token"
ORCH_URL="http://localhost:8000"
MCP_URL="http://localhost:8001"
# Confidential client with an admin-role service account (keycloak/realm-export.json).
# The fallback matches the dev realm's secret — set the env var for anything else.
KC_CLIENT_ID="${KC_AUTOMATION_CLIENT_ID:-orchestrator-automation}"
KC_CLIENT_SECRET="${KC_AUTOMATION_CLIENT_SECRET:-dev-automation-secret}"

echo "Getting service-account token from Keycloak (client credentials)..."
ADMIN_JWT=$(curl -sf -X POST "$KC_URL" \
  -d "grant_type=client_credentials" \
  -d "client_id=$KC_CLIENT_ID" -d "client_secret=$KC_CLIENT_SECRET" \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['access_token'])")

echo "Registering agent..."
AGENT_JSON=$(curl -sf -X POST "$ORCH_URL/agents" \
  -H "Authorization: Bearer $ADMIN_JWT" -H "Content-Type: application/json" \
  -d "{
    \"name\": \"Invoice Assistant (test)\",
    \"system_prompt\": \"You are an AI assistant embedded in an accounts-payable test app. You help review and action vendor invoices. Always query the database before answering questions about invoices — never guess at values. Before approving, rejecting, or paying an invoice, tell the user what you are about to do. Use the link field from tool results verbatim if present.\",
    \"mcp_servers\": [\"$MCP_URL\"],
    \"allowed_roles\": []
  }")
AGENT_ID=$(echo "$AGENT_JSON" | python3 -c "import json,sys; print(json.load(sys.stdin)['agent_id'])")
echo "  agent_id=$AGENT_ID"

echo "Configuring tool role policy (default-deny until set — §3.6)..."
curl -sf -X PUT "$ORCH_URL/tool-policies/approve_invoice" \
  -H "Authorization: Bearer $ADMIN_JWT" -H "Content-Type: application/json" \
  -d '{"allowed_roles": ["manager", "admin"]}' > /dev/null
curl -sf -X PUT "$ORCH_URL/tool-policies/reject_invoice" \
  -H "Authorization: Bearer $ADMIN_JWT" -H "Content-Type: application/json" \
  -d '{"allowed_roles": ["manager", "admin"]}' > /dev/null
curl -sf -X PUT "$ORCH_URL/tool-policies/process_payment" \
  -H "Authorization: Bearer $ADMIN_JWT" -H "Content-Type: application/json" \
  -d '{"allowed_roles": ["manager", "admin"], "approver_role": "admin"}' > /dev/null
echo "  approve_invoice, reject_invoice -> manager, admin"
echo "  process_payment -> manager, admin (escalates; approver_role=admin)"
echo "  list_pending_invoices, get_invoice stay unrestricted (restricted:false in the tool's own policy)"

echo
echo "Done. Set this in test-frontend/.env:"
echo "  VITE_ORCHESTRATOR_AGENT_ID=$AGENT_ID"
