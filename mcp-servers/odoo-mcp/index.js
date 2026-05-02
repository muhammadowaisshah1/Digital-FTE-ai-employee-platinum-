/**
 * odoo-mcp/index.js
 * ==================
 * MCP server exposing Odoo 19 accounting tools to Claude Code:
 *
 *   - get_account_balance    : Read current balances from Chart of Accounts
 *   - create_invoice         : Draft invoice → writes to /Pending_Approval (HITL)
 *   - log_expense            : Log a vendor bill → writes to /Pending_Approval (HITL)
 *   - get_transactions       : Recent journal entries / transactions
 *   - get_financial_summary  : Weekly or monthly P&L snapshot
 *
 * Transport: stdio  (Claude Code spawns this process)
 *
 * Environment variables:
 *   ODOO_URL          http://localhost:8069
 *   ODOO_DB           ai_employee_accounting
 *   ODOO_USERNAME     syedowaisshahshah@gmail.com
 *   ODOO_PASSWORD     SilverAdmin2024
 *   VAULT_PATH        D:/Digital_FTEs/Silver Tier/AI_Employee_Vault
 *
 * Sensitive operations (create_invoice, log_expense) NEVER execute directly.
 * They write a structured approval request to /Pending_Approval and return
 * the file path so the orchestrator can pick it up.
 */

import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import xmlrpc from "xmlrpc";
import fs from "fs";
import path from "path";

// ---------------------------------------------------------------------------
// Logging — stderr only (stdout is the MCP stdio channel)
// ---------------------------------------------------------------------------
const log  = (...a) => process.stderr.write(`[odoo-mcp] ${a.join(" ")}\n`);
const warn = (...a) => process.stderr.write(`[odoo-mcp WARN] ${a.join(" ")}\n`);
const err  = (...a) => process.stderr.write(`[odoo-mcp ERROR] ${a.join(" ")}\n`);

// ---------------------------------------------------------------------------
// Config from environment
// ---------------------------------------------------------------------------
const ODOO_URL      = process.env.ODOO_URL      || "http://localhost:8069";
const ODOO_DB       = process.env.ODOO_DB       || "ai_employee_accounting";
const ODOO_USERNAME = process.env.ODOO_USERNAME || "syedowaisshahshah@gmail.com";
const ODOO_PASSWORD = process.env.ODOO_PASSWORD || "SilverAdmin2024";
const VAULT_PATH    = process.env.VAULT_PATH    || "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault";

const PENDING_APPROVAL = path.join(VAULT_PATH, "Pending_Approval");
const LOGS_DIR         = path.join(VAULT_PATH, "Logs");

// Parse host/port from URL
function parseOdooUrl(url) {
  const u = new URL(url);
  return {
    host: u.hostname,
    port: parseInt(u.port) || (u.protocol === "https:" ? 443 : 80),
    secure: u.protocol === "https:",
  };
}

// ---------------------------------------------------------------------------
// Odoo XML-RPC client
// ---------------------------------------------------------------------------
const { host, port, secure } = parseOdooUrl(ODOO_URL);
const createClient = (endpoint) => {
  const factory = secure ? xmlrpc.createSecureClient : xmlrpc.createClient;
  return factory({ host, port, path: endpoint });
};

let _uid = null;

/**
 * Authenticate and cache uid. Re-auth on next call if session expires.
 */
async function getUid() {
  if (_uid) return _uid;
  const common = createClient("/xmlrpc/2/common");
  return new Promise((resolve, reject) => {
    common.methodCall("authenticate", [ODOO_DB, ODOO_USERNAME, ODOO_PASSWORD, {}], (e, uid) => {
      if (e) return reject(new Error(`Odoo auth failed: ${e.message}`));
      if (!uid) return reject(new Error("Odoo auth returned uid=false — check credentials"));
      log(`Authenticated uid=${uid}`);
      _uid = uid;
      resolve(uid);
    });
  });
}

/**
 * Call any Odoo model method.
 */
async function odooCall(model, method, args, kwargs = {}) {
  const uid = await getUid();
  const models = createClient("/xmlrpc/2/object");
  return new Promise((resolve, reject) => {
    models.methodCall(
      "execute_kw",
      [ODOO_DB, uid, ODOO_PASSWORD, model, method, args, kwargs],
      (e, result) => {
        if (e) {
          _uid = null; // reset so next call re-authenticates
          return reject(new Error(`Odoo ${model}.${method} failed: ${e.message}`));
        }
        resolve(result);
      }
    );
  });
}

// ---------------------------------------------------------------------------
// Vault helpers
// ---------------------------------------------------------------------------
function ensureDir(dir) {
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
}

function writeApprovalRequest(type, payload) {
  ensureDir(PENDING_APPROVAL);
  const ts   = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  const name = `APPROVAL_${ts}_odoo_${type}.json`;
  const file = path.join(PENDING_APPROVAL, name);
  const entry = {
    created_at:    new Date().toISOString(),
    source:        "odoo-mcp",
    action_type:   type,
    status:        "pending_approval",
    requires_human: true,
    payload,
    instructions: `Review and move to /Approved to execute, or /Rejected to cancel.\nApproved files will be processed by approval_handler.py`,
  };
  fs.writeFileSync(file, JSON.stringify(entry, null, 2), "utf8");
  log(`Approval request written: ${name}`);
  return file;
}

function appendAuditLog(entry) {
  ensureDir(LOGS_DIR);
  const today = new Date().toISOString().slice(0, 10);
  const logFile = path.join(LOGS_DIR, `audit_${today}.jsonl`);
  fs.appendFileSync(logFile, JSON.stringify({ ...entry, ts: new Date().toISOString() }) + "\n", "utf8");
}

// ---------------------------------------------------------------------------
// Tool implementations
// ---------------------------------------------------------------------------

/**
 * TOOL 1: get_account_balance
 * Returns balances for accounts matching the given type or code prefix.
 */
async function toolGetAccountBalance({ account_type, code_prefix, limit }) {
  const domain = [];
  if (account_type) domain.push(["account_type", "=", account_type]);
  if (code_prefix)  domain.push(["code", "like", `${code_prefix}%`]);

  const accounts = await odooCall(
    "account.account", "search_read",
    [domain.length ? domain : []],
    {
      fields: ["code", "name", "account_type", "current_balance"],
      limit: limit || 20,
      order: "code asc",
    }
  );

  const rows = accounts.map(a => ({
    code:    a.code,
    name:    a.name,
    type:    a.account_type,
    balance: typeof a.current_balance === "number"
      ? Number(a.current_balance.toFixed(2))
      : null,
  }));

  appendAuditLog({ action: "get_account_balance", account_type, code_prefix, rows_returned: rows.length });

  return {
    accounts: rows,
    total_accounts: rows.length,
    currency: "PKR",
    as_of: new Date().toISOString(),
  };
}

/**
 * TOOL 2: create_invoice
 * Writes to /Pending_Approval — NEVER executes directly.
 */
async function toolCreateInvoice({ customer_name, customer_email, lines, due_date, notes, currency }) {
  // Validate customer exists (read-only check)
  let partner_id = null;
  const partners = await odooCall(
    "res.partner", "search_read",
    [[["name", "ilike", customer_name]]],
    { fields: ["id", "name", "email"], limit: 1 }
  );
  if (partners.length > 0) {
    partner_id = partners[0].id;
  }

  const total = lines.reduce((sum, l) => sum + (l.quantity * l.unit_price), 0);

  const payload = {
    action:        "create_invoice",
    customer_name,
    customer_email,
    partner_id,
    lines,
    due_date:      due_date || null,
    notes:         notes || "",
    currency:      currency || "PKR",
    total_amount:  Number(total.toFixed(2)),
    odoo_model:    "account.move",
    move_type:     "out_invoice",
  };

  const approvalFile = writeApprovalRequest("create_invoice", payload);
  appendAuditLog({ action: "create_invoice_queued", customer: customer_name, total, approval_file: path.basename(approvalFile) });

  return {
    status:        "pending_approval",
    message:       `Invoice for ${customer_name} (${currency || "PKR"} ${total.toFixed(2)}) queued for human approval.`,
    approval_file: approvalFile,
    total_amount:  total,
    partner_found: partner_id !== null,
    next_step:     "A human must approve the file in /Pending_Approval before the invoice is created in Odoo.",
  };
}

/**
 * TOOL 3: log_expense
 * Writes to /Pending_Approval — NEVER executes directly.
 */
async function toolLogExpense({ vendor_name, amount, category, description, date, currency }) {
  // Lookup vendor
  let vendor_id = null;
  const vendors = await odooCall(
    "res.partner", "search_read",
    [[["name", "ilike", vendor_name]]],
    { fields: ["id", "name"], limit: 1 }
  );
  if (vendors.length > 0) vendor_id = vendors[0].id;

  // Lookup expense account by category keyword
  let account_id = null;
  const accounts = await odooCall(
    "account.account", "search_read",
    [[["account_type", "in", ["expense", "expense_depreciation"]], ["name", "ilike", category]]],
    { fields: ["id", "code", "name"], limit: 1 }
  );
  if (accounts.length > 0) account_id = accounts[0].id;

  const payload = {
    action:      "log_expense",
    vendor_name,
    vendor_id,
    amount:      Number(amount),
    category,
    account_id,
    description,
    date:        date || new Date().toISOString().slice(0, 10),
    currency:    currency || "PKR",
    odoo_model:  "account.move",
    move_type:   "in_invoice",
  };

  const approvalFile = writeApprovalRequest("log_expense", payload);
  appendAuditLog({ action: "log_expense_queued", vendor: vendor_name, amount, approval_file: path.basename(approvalFile) });

  return {
    status:        "pending_approval",
    message:       `Expense of ${currency || "PKR"} ${amount} from ${vendor_name} queued for approval.`,
    approval_file: approvalFile,
    vendor_found:  vendor_id !== null,
    account_found: account_id !== null,
    next_step:     "A human must approve in /Pending_Approval before this expense is posted to Odoo.",
  };
}

/**
 * TOOL 4: get_transactions
 * Read-only — returns recent journal entries directly.
 */
async function toolGetTransactions({ limit, journal_type, date_from, date_to }) {
  const domain = [["state", "=", "posted"]];
  if (journal_type) domain.push(["journal_id.type", "=", journal_type]);
  if (date_from)    domain.push(["date", ">=", date_from]);
  if (date_to)      domain.push(["date", "<=", date_to]);

  const moves = await odooCall(
    "account.move", "search_read",
    [domain],
    {
      fields: ["name", "date", "move_type", "partner_id", "amount_total", "currency_id", "journal_id", "state"],
      limit:  limit || 25,
      order:  "date desc",
    }
  );

  const rows = moves.map(m => ({
    name:        m.name,
    date:        m.date,
    type:        m.move_type,
    partner:     m.partner_id ? m.partner_id[1] : null,
    amount:      m.amount_total,
    currency:    m.currency_id ? m.currency_id[1] : "PKR",
    journal:     m.journal_id ? m.journal_id[1] : null,
    state:       m.state,
  }));

  appendAuditLog({ action: "get_transactions", rows_returned: rows.length, journal_type, date_from, date_to });

  return {
    transactions: rows,
    count: rows.length,
    filters: { journal_type, date_from, date_to },
  };
}

/**
 * TOOL 5: get_financial_summary
 * Returns a P&L-style snapshot for the requested period.
 */
async function toolGetFinancialSummary({ period }) {
  const today = new Date();
  let date_from, date_to, label;

  if (period === "weekly") {
    const monday = new Date(today);
    monday.setDate(today.getDate() - today.getDay() + 1);
    date_from = monday.toISOString().slice(0, 10);
    date_to   = today.toISOString().slice(0, 10);
    label     = `Week of ${date_from}`;
  } else {
    // monthly (default)
    date_from = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-01`;
    date_to   = today.toISOString().slice(0, 10);
    label     = `${today.toLocaleString("default", { month: "long" })} ${today.getFullYear()}`;
  }

  const domain = [["state", "=", "posted"], ["date", ">=", date_from], ["date", "<=", date_to]];

  // Invoices (revenue)
  const invoices = await odooCall(
    "account.move", "search_read",
    [[...domain, ["move_type", "=", "out_invoice"]]],
    { fields: ["amount_untaxed", "amount_tax", "amount_total"], limit: 1000 }
  );
  const revenue = invoices.reduce((s, i) => s + i.amount_total, 0);
  const tax_collected = invoices.reduce((s, i) => s + i.amount_tax, 0);

  // Vendor bills (expenses)
  const bills = await odooCall(
    "account.move", "search_read",
    [[...domain, ["move_type", "=", "in_invoice"]]],
    { fields: ["amount_total"], limit: 1000 }
  );
  const expenses = bills.reduce((s, b) => s + b.amount_total, 0);

  // Payments received
  const payments = await odooCall(
    "account.payment", "search_read",
    [[["state", "=", "posted"], ["date", ">=", date_from], ["date", "<=", date_to], ["payment_type", "=", "inbound"]]],
    { fields: ["amount"], limit: 1000 }
  );
  const cash_received = payments.reduce((s, p) => s + p.amount, 0);

  const net_income = revenue - expenses;

  appendAuditLog({ action: "get_financial_summary", period, date_from, date_to });

  return {
    period: label,
    date_from,
    date_to,
    currency: "PKR",
    revenue:       Number(revenue.toFixed(2)),
    expenses:      Number(expenses.toFixed(2)),
    net_income:    Number(net_income.toFixed(2)),
    tax_collected: Number(tax_collected.toFixed(2)),
    cash_received: Number(cash_received.toFixed(2)),
    invoice_count: invoices.length,
    bill_count:    bills.length,
    margin_pct:    revenue > 0 ? Number(((net_income / revenue) * 100).toFixed(1)) : 0,
  };
}

// ---------------------------------------------------------------------------
// MCP Server setup
// ---------------------------------------------------------------------------
const server = new McpServer({
  name:    "odoo-accounting",
  version: "1.0.0",
});

// ── TOOL 1 ──────────────────────────────────────────────────────────────────
server.tool(
  "get_account_balance",
  "Get current balances from Odoo Chart of Accounts. Filter by account type or code prefix.",
  {
    account_type: z.string().optional().describe(
      "Odoo account type: 'asset_current', 'asset_fixed', 'liability_current', 'equity', 'income', 'expense'. Leave empty for all."
    ),
    code_prefix: z.string().optional().describe(
      "Filter by account code prefix, e.g. '1' for assets, '4' for income, '5' for expenses."
    ),
    limit: z.number().optional().default(20).describe("Max accounts to return (default 20)."),
  },
  async (args) => {
    try {
      log(`get_account_balance: type=${args.account_type} prefix=${args.code_prefix}`);
      const result = await toolGetAccountBalance(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`get_account_balance: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ── TOOL 2 ──────────────────────────────────────────────────────────────────
server.tool(
  "create_invoice",
  "Create a draft invoice for a customer. REQUIRES HUMAN APPROVAL — writes to /Pending_Approval vault folder. Never executes directly.",
  {
    customer_name:  z.string().describe("Customer name (used to look up partner in Odoo)."),
    customer_email: z.string().email().optional().describe("Customer email address."),
    lines: z.array(z.object({
      description: z.string().describe("Line item description."),
      quantity:    z.number().positive().describe("Quantity."),
      unit_price:  z.number().nonnegative().describe("Unit price in local currency."),
    })).min(1).describe("Invoice line items."),
    due_date: z.string().optional().describe("Due date in YYYY-MM-DD format."),
    notes:    z.string().optional().describe("Internal notes or reference."),
    currency: z.string().optional().default("PKR").describe("Currency code (default PKR)."),
  },
  async (args) => {
    try {
      log(`create_invoice: customer=${args.customer_name} lines=${args.lines.length}`);
      const result = await toolCreateInvoice(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`create_invoice: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ── TOOL 3 ──────────────────────────────────────────────────────────────────
server.tool(
  "log_expense",
  "Log a business expense (vendor bill). REQUIRES HUMAN APPROVAL — writes to /Pending_Approval. Never posts directly to Odoo.",
  {
    vendor_name:  z.string().describe("Vendor or supplier name."),
    amount:       z.number().positive().describe("Expense amount in local currency."),
    category:     z.string().describe("Expense category, e.g. 'Travel', 'Software', 'Office Supplies'."),
    description:  z.string().describe("Description of the expense."),
    date:         z.string().optional().describe("Expense date YYYY-MM-DD (default today)."),
    currency:     z.string().optional().default("PKR").describe("Currency code (default PKR)."),
  },
  async (args) => {
    try {
      log(`log_expense: vendor=${args.vendor_name} amount=${args.amount}`);
      const result = await toolLogExpense(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`log_expense: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ── TOOL 4 ──────────────────────────────────────────────────────────────────
server.tool(
  "get_transactions",
  "Get recent posted transactions from Odoo. Read-only, no approval needed.",
  {
    limit:        z.number().optional().default(25).describe("Number of transactions to return (default 25)."),
    journal_type: z.enum(["sale", "purchase", "bank", "general"]).optional().describe(
      "Filter by journal type: 'sale' (invoices), 'purchase' (bills), 'bank', 'general'."
    ),
    date_from: z.string().optional().describe("Start date YYYY-MM-DD."),
    date_to:   z.string().optional().describe("End date YYYY-MM-DD."),
  },
  async (args) => {
    try {
      log(`get_transactions: limit=${args.limit} type=${args.journal_type}`);
      const result = await toolGetTransactions(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`get_transactions: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ── TOOL 5 ──────────────────────────────────────────────────────────────────
server.tool(
  "get_financial_summary",
  "Get a financial summary (revenue, expenses, net income) for the current week or month.",
  {
    period: z.enum(["weekly", "monthly"]).default("monthly").describe(
      "'weekly' = current week Mon-today. 'monthly' = current month 1st-today."
    ),
  },
  async (args) => {
    try {
      log(`get_financial_summary: period=${args.period}`);
      const result = await toolGetFinancialSummary(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`get_financial_summary: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------
log(`Starting Odoo MCP server...`);
log(`Odoo: ${ODOO_URL} | DB: ${ODOO_DB} | User: ${ODOO_USERNAME}`);
log(`Vault: ${VAULT_PATH}`);

const transport = new StdioServerTransport();
await server.connect(transport);
log("Odoo MCP server ready.");
