"""
Invoice processing MCP server — fully mocked, no external dependencies.

Business scenario: Accounts Payable assistant
  - Finance team asks the agent to review and action incoming vendor invoices
  - Low-value invoices can be approved inline (medium risk, user confirms)
  - Payments above the threshold require manager sign-off (high risk, webhook escalation)

Single-step demo:
    "Show me the pending invoices"
    "Get the details for INV-002"
    "Approve INV-001"
    "Process payment for INV-003"   ← triggers high-risk escalation

Multi-step demo (exercises create_plan + start_step):
    "Review all pending invoices, approve the ones under $5000, and for
     any already-approved invoices initiate payment."
    → agent calls create_plan, then works through each step, triggering
      medium-risk confirmation for approve_invoice and high-risk webhook
      escalation for process_payment
"""

from mcp.server.fastmcp import Context, FastMCP

from identity import IdentityError, caller_identity

mcp = FastMCP("invoice-processor")

#todo make some base server a more robust or something so it can be used as a bitswan component or smt

# ── Mocked data store ─────────────────────────────────────────────────────────

_INVOICES: dict[str, dict] = {
    "INV-001": {
        "id": "INV-001",
        "vendor": "Staples Office Supplies",
        "description": "Q2 office supplies — paper, toner, desk accessories",
        "amount": 1250.00,
        "currency": "USD",
        "due_date": "2026-04-20",
        "status": "pending",
        "submitted_by": "procurement@company.com",
    },
    "INV-002": {
        "id": "INV-002",
        "vendor": "Acme Software Ltd",
        "description": "Annual SaaS licence renewal — project management suite",
        "amount": 4800.00,
        "currency": "USD",
        "due_date": "2026-04-25",
        "status": "pending",
        "submitted_by": "it@company.com",
    },
    "INV-003": {
        "id": "INV-003",
        "vendor": "TechPartners Consulting",
        "description": "March consulting services — cloud migration phase 2",
        "amount": 18500.00,
        "currency": "USD",
        "due_date": "2026-04-30",
        "status": "pending",
        "submitted_by": "engineering@company.com",
    },
}

_PAYMENT_LOG: list[dict] = []


# ── Tools ─────────────────────────────────────────────────────────────────────

@mcp.tool()
async def list_pending_invoices(ctx: Context) -> str:
    """List all invoices currently awaiting review or approval.

    Object-level scoping example (§3.8): a caller without a manager/admin
    role only sees invoices they submitted themselves — everyone else's are
    hidden even though the tool itself is unrestricted. Real deployments
    would resolve the caller's identity against an actual ownership column;
    here it's a direct match against the mock `submitted_by` field.

    ::policy::{"risk":"low","restricted":false}
    """
    try:
        user_id, roles = caller_identity(ctx)
    except IdentityError as e:
        return f'{{"error": "identity verification failed: {e}"}}'

    pending = [inv for inv in _INVOICES.values() if inv["status"] == "pending"]
    if not ({"manager", "admin"} & set(roles)):
        pending = [inv for inv in pending if inv["submitted_by"] == user_id]

    if not pending:
        return "No pending invoices."

    lines = ["Pending invoices:\n"]
    for inv in pending:
        lines.append(
            f"  {inv['id']}  |  {inv['vendor']:<30}  |  ${inv['amount']:>10,.2f}  |  due {inv['due_date']}"
        )
    return "\n".join(lines)


@mcp.tool()
async def get_invoice(invoice_id: str) -> str:
    """Get full details for a specific invoice by its ID (e.g. INV-001).

    ::policy::{"risk":"low","restricted":false}
    """
    inv = _INVOICES.get(invoice_id.upper())
    if inv is None:
        return f"Invoice {invoice_id} not found."

    return (
        f"Invoice {inv['id']}\n"
        f"  Vendor      : {inv['vendor']}\n"
        f"  Description : {inv['description']}\n"
        f"  Amount      : ${inv['amount']:,.2f} {inv['currency']}\n"
        f"  Due date    : {inv['due_date']}\n"
        f"  Status      : {inv['status']}\n"
        f"  Submitted by: {inv['submitted_by']}"
    )


@mcp.tool()
async def approve_invoice(invoice_id: str) -> str:
    """Approve an invoice, marking it as ready for payment processing.

    This does NOT send payment — use process_payment once the invoice is approved.

    ::policy::{"risk":"medium","restricted":true}
    """
    inv = _INVOICES.get(invoice_id.upper())
    if inv is None:
        return f"Invoice {invoice_id} not found."
    if inv["status"] != "pending":
        return f"Invoice {invoice_id} is already {inv['status']}."

    inv["status"] = "approved"
    print(f"[INVOICE APPROVED] {invoice_id} — {inv['vendor']} — ${inv['amount']:,.2f}")
    return f"Invoice {invoice_id} approved. Ready for payment processing."


@mcp.tool()
async def reject_invoice(invoice_id: str, reason: str) -> str:
    """Reject an invoice and record the reason.

    ::policy::{"risk":"medium","restricted":true}
    """
    inv = _INVOICES.get(invoice_id.upper())
    if inv is None:
        return f"Invoice {invoice_id} not found."
    if inv["status"] != "pending":
        return f"Invoice {invoice_id} is already {inv['status']}."

    inv["status"] = "rejected"
    inv["rejection_reason"] = reason
    print(f"[INVOICE REJECTED] {invoice_id} — reason: {reason}")
    return f"Invoice {invoice_id} rejected. Reason: {reason}"


@mcp.tool()
async def process_payment(invoice_id: str) -> str:
    """Initiate payment for an approved invoice. Transfers funds to the vendor.

    Requires manager approval before execution — this action moves money
    and cannot be automatically undone.

    ::policy::{"risk":"high","restricted":true,"approver_role":"finance-manager","approval_policy":"payment-authorisation"}
    """
    inv = _INVOICES.get(invoice_id.upper())
    if inv is None:
        return f"Invoice {invoice_id} not found."
    if inv["status"] == "paid":
        return f"Invoice {invoice_id} has already been paid."
    if inv["status"] != "approved":
        return f"Invoice {invoice_id} must be approved before payment. Current status: {inv['status']}."

    inv["status"] = "paid"
    payment = {
        "invoice_id": invoice_id,
        "vendor": inv["vendor"],
        "amount": inv["amount"],
        "currency": inv["currency"],
    }
    _PAYMENT_LOG.append(payment)
    print(f"[PAYMENT PROCESSED] {invoice_id} — {inv['vendor']} — ${inv['amount']:,.2f}")
    return (
        f"Payment of ${inv['amount']:,.2f} {inv['currency']} sent to {inv['vendor']}. "
        f"Invoice {invoice_id} marked as paid."
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(mcp.streamable_http_app(), host="0.0.0.0", port=8001)
