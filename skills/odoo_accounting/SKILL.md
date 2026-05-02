# Odoo Accounting MCP Skill

**AI Employee can now interact with Odoo 19 accounting.**

MCP Server: `odoo-accounting`
Odoo URL: `http://localhost:8069`
Database: `ai_employee_accounting`
Company: Gold Tier AI

---

## Available Tools

### 1. `get_account_balance` — Read Only
Get current balances from the Chart of Accounts.

```
get_account_balance(
  account_type = "income"     # asset_current | asset_fixed | liability_current | equity | income | expense
  code_prefix  = "4"          # optional: "1"=assets "4"=income "5"=expenses
  limit        = 20
)
```

**Returns:** account code, name, type, current balance in PKR.
**No approval needed.** Safe to call anytime.

---

### 2. `create_invoice` — REQUIRES APPROVAL
Create a draft invoice for a customer.

```
create_invoice(
  customer_name  = "Ahmed Khan"
  customer_email = "ahmed@company.com"
  lines = [
    { description: "Web Development Services", quantity: 1, unit_price: 50000 },
    { description: "Monthly Maintenance",      quantity: 3, unit_price: 5000  }
  ]
  due_date = "2026-03-31"
  notes    = "Project Alpha - Phase 2"
  currency = "PKR"
)
```

**Returns:** `status: "pending_approval"` + path to approval file.

**What happens:**
1. MCP writes `APPROVAL_..._odoo_create_invoice.json` to `/Pending_Approval/`
2. Human reviews the JSON file
3. Human moves it to `/Approved/`
4. `approval_handler.py` picks it up and creates the invoice in Odoo

---

### 3. `log_expense` — REQUIRES APPROVAL
Log a business expense (vendor bill).

```
log_expense(
  vendor_name = "Microsoft"
  amount      = 15000
  category    = "Software"
  description = "Office 365 subscription - March 2026"
  date        = "2026-03-05"
  currency    = "PKR"
)
```

**Returns:** `status: "pending_approval"` + path to approval file.

**What happens:** Same HITL flow as create_invoice.

---

### 4. `get_transactions` — Read Only
Get recent posted journal entries.

```
get_transactions(
  limit        = 25
  journal_type = "sale"       # sale | purchase | bank | general
  date_from    = "2026-03-01"
  date_to      = "2026-03-31"
)
```

**Returns:** transaction list with date, partner, amount, journal.
**No approval needed.**

---

### 5. `get_financial_summary` — Read Only
Get a P&L snapshot for current week or month.

```
get_financial_summary(period = "monthly")  # or "weekly"
```

**Returns:**
```json
{
  "period":       "March 2026",
  "revenue":      250000,
  "expenses":     85000,
  "net_income":   165000,
  "tax_collected": 40000,
  "cash_received": 200000,
  "invoice_count": 8,
  "bill_count":    5,
  "margin_pct":   66.0
}
```
**No approval needed.**

---

## Approval Required Operations

| Tool | Reason | Vault Path |
|------|--------|-----------|
| `create_invoice` | Creates financial obligation | `/Pending_Approval/APPROVAL_*_create_invoice.json` |
| `log_expense` | Posts debit to expense account | `/Pending_Approval/APPROVAL_*_log_expense.json` |

**Rule:** Any action that writes money in or out of Odoo must pass through human approval.

---

## Approval File Format

When `create_invoice` or `log_expense` is called, a file like this is created:

```json
{
  "created_at":     "2026-03-05T14:30:00Z",
  "source":         "odoo-mcp",
  "action_type":    "create_invoice",
  "status":         "pending_approval",
  "requires_human": true,
  "payload": {
    "customer_name": "Ahmed Khan",
    "lines": [...],
    "total_amount": 65000,
    "due_date": "2026-03-31"
  },
  "instructions": "Review and move to /Approved to execute, or /Rejected to cancel."
}
```

---

## How to Register the MCP Server

Add to your Claude Code MCP config (`.claude/claude_code_config.json`):

```json
{
  "mcpServers": {
    "odoo-accounting": {
      "command": "node",
      "args": ["D:/Digital_FTEs/Silver Tier/mcp-servers/odoo-mcp/index.js"],
      "env": {
        "ODOO_URL":      "http://localhost:8069",
        "ODOO_DB":       "ai_employee_accounting",
        "ODOO_USERNAME": "syedowaisshahshah@gmail.com",
        "ODOO_PASSWORD": "SilverAdmin2024",
        "VAULT_PATH":    "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault"
      }
    }
  }
}
```

---

## Start the MCP Server Manually (for testing)

```bash
cd "d:/Digital_FTEs/Silver Tier/mcp-servers/odoo-mcp"
npm install
node index.js
```

---

## Best Practices

1. **Always use `get_financial_summary` before creating invoices** — know the current state.
2. **Never bypass `/Pending_Approval`** — all financial writes must have a human checkpoint.
3. **Use `get_transactions` to verify** after approval is processed.
4. **Odoo must be running** (`~/odoo19/start_odoo.sh`) before any MCP calls.
5. **Audit logs** are written to `Logs/audit_YYYY-MM-DD.jsonl` for every tool call.

---

## Audit Trail

Every tool call writes to `AI_Employee_Vault/Logs/audit_YYYY-MM-DD.jsonl`:

```jsonl
{"ts":"2026-03-05T14:30:00Z","action":"get_financial_summary","period":"monthly"}
{"ts":"2026-03-05T14:31:00Z","action":"create_invoice_queued","customer":"Ahmed Khan","total":65000}
```

---

## Files

| File | Purpose |
|------|---------|
| `mcp-servers/odoo-mcp/index.js` | MCP server (Node.js) |
| `mcp-servers/odoo-mcp/package.json` | Dependencies |
| `Odoo_Integration/odoo_mcp_config.json` | MCP config reference |
| `Odoo_Integration/ODOO_SETUP_GUIDE.md` | Full installation guide |
| `Odoo_Integration/test_odoo_connection.py` | Python API test (7/7 pass) |
