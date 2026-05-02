# SILVER TIER EMAIL SYSTEM - IMPLEMENTATION GUIDE

## OVERVIEW

Your email system uses **Option 1: Task File + Approval System** which fulfills:
- ✅ Requirement #5: MCP Server (email-mcp)
- ✅ Requirement #6: Human-in-the-loop approval
- ✅ Requirement #4: Claude reasoning (Plan.md)
- ✅ Security + Rate limiting

---

## SYSTEM FLOW

```
1. CREATE EMAIL TASK
   python create_email_task.py or manual .md file
        ↓
2. ORCHESTRATOR ANALYZES (10 second polling)
   orchestrator.py reads Needs_Action/
        ↓
   Creates PLAN_*.md (Claude reasoning)
   Creates APPROVAL_*.md (approval request)
        ↓
3. HUMAN APPROVAL
   Desktop notification 🔔
   Move file: Pending_Approval/ → Approved/
        ↓
4. MCP EXECUTION
   approval_handler.py (watchdog real-time)
   Spawns: node mcp-servers/email-mcp/index.js
   Sends via Gmail API
        ↓
5. AUDIT & ARCHIVE
   Log: Logs/approvals.json
   Archive: Done/Approvals/
```

---

## QUICK START - SEND EMAIL NOW

### Step 1: Create Email Task

```bash
cd "d:/Digital_FTEs/Silver Tier"

python -c "
from datetime import datetime
from pathlib import Path

vault = Path('AI_Employee_Vault')
ts = datetime.now().strftime('%Y%m%d_%H%M%S')

# Create email task file
content = '''---
type: gmail
from: maviashah7654321@gmail.com
to: client@example.com
subject: Demo Email - Silver Tier AI Employee
body: Testing email functionality
action: email_send
---

Dear Client,

This email was sent automatically through the Silver Tier AI Employee system.

FEATURES WORKING:
✅ Email task automation
✅ Claude AI reasoning
✅ Human approval workflow
✅ MCP Gmail integration
✅ Automatic rate limiting

Best regards,
Your AI Employee'''

filename = f'{ts}_gmail.com_demo_email.md'
path = vault / 'Needs_Action' / filename
path.write_text(content)
print(f'✓ Email task created: {filename}')
print(f'  Status: In Needs_Action/')
print(f'  Next: Wait for orchestrator (10 seconds)')
"
```

### Step 2: Wait for Orchestrator (10 seconds)

Orchestrator automatically:
- Reads the task file
- Analyzes with Claude
- Creates PLAN_*.md with reasoning
- Creates APPROVAL_*.md request

Check folder: `AI_Employee_Vault/Pending_Approval/`

### Step 3: APPROVE

Move file from `Pending_Approval/` to `Approved/`:

**Option A (Desktop GUI):**
```
Open: AI_Employee_Vault/Pending_Approval/
Find: APPROVAL_*.md file
Drag to: Approved/ folder
```

**Option B (Command Line):**
```bash
# Find the approval file
ls "AI_Employee_Vault/Pending_Approval/" | head -1

# Move it
mv "AI_Employee_Vault/Pending_Approval/APPROVAL_*.md" "AI_Employee_Vault/Approved/"
```

### Step 4: Email Sends Automatically ✅

approval_handler.py detects the file in Approved/ and:
1. Extracts email details
2. Spawns MCP Email Server
3. Sends via Gmail API
4. Logs to Logs/approvals.json

---

## COMPLETE EMAIL TEMPLATE

Create `AI_Employee_Vault/Needs_Action/[TIMESTAMP]_gmail.com_[subject].md`:

```markdown
---
type: gmail
from: maviashah7654321@gmail.com
to: client@example.com
cc: manager@company.com
subject: Your Subject Line Here
body: Email body text
action: email_send
---

Dear Recipient,

Main email content goes here.

Best regards,
Muhammad Dawood
AI Solutions
```

**Fields:**
- `type`: Always "gmail"
- `from`: Your Gmail address
- `to`: Recipient email
- `cc`: Optional, comma-separated
- `subject`: Email subject line
- `body`: Short description (full body in markdown below ----)
- `action`: Always "email_send"

---

## RATE LIMITS (BUILT-IN PROTECTION)

```json
{
  "email_send":  {"max": 10, "window_hours": 1},
  "email_draft": {"max": 20, "window_hours": 1}
}
```

**Current Usage:**
```bash
cat AI_Employee_Vault/Logs/rate_limits.json
```

---

## AUDIT LOG

All emails logged in `Logs/approvals.json`:

```bash
cat AI_Employee_Vault/Logs/approvals.json | python -m json.tool | tail -20
```

**Example Log Entry:**
```json
{
  "timestamp": "2026-02-22 14:30:45",
  "action": "email_send",
  "to": "client@example.com",
  "subject": "Demo Email",
  "status": "success",
  "message_id": "abc123def456",
  "executed_by": "HITL-approved"
}
```

---

## TROUBLESHOOTING

### Email not sending?

1. **Check approval file moved:**
   ```bash
   ls AI_Employee_Vault/Approved/ | grep APPROVAL
   ```

2. **Check approval_handler logs:**
   ```bash
   tail -50 AI_Employee_Vault/Logs/approval_handler_2026-02-22.log
   ```

3. **Verify MCP server works:**
   ```bash
   cd mcp-servers/email-mcp
   node test_standalone.js
   ```

4. **Check rate limits:**
   ```bash
   cat AI_Employee_Vault/Logs/rate_limits.json
   ```

### Email in Pending_Approval but not moving?

1. **Check if approval_handler is running:**
   ```bash
   pm2 status | grep approval-handler
   ```

2. **Restart approval_handler:**
   ```bash
   pm2 restart approval-handler
   ```

### MCP Server errors?

1. **Check credentials:**
   ```bash
   ls -la credentials.json token.json
   ```

2. **Regenerate token:**
   ```bash
   cd mcp-servers/email-mcp
   node gmail_auth.js
   ```

3. **Check Gmail scopes:**
   - `gmail.send` — for sending
   - `gmail.compose` — for drafting
   - `gmail.readonly` — for searching

---

## TESTING

### Test 1: MCP Server Only
```bash
cd mcp-servers/email-mcp
node test_standalone.js
# Expected: ✓ MCP server is working!
```

### Test 2: Draft Email
```bash
cd mcp-servers/email-mcp
node test_draft.js
# Expected: ✓ Draft created in Gmail!
```

### Test 3: Full Approval Workflow
```bash
cd "d:/Digital_FTEs/Silver Tier"
python send_email_task.py
# Wait 15 seconds, check Pending_Approval/
# Move approval file to Approved/
# Email sends automatically
```

---

## FILES INVOLVED

| File | Purpose |
|------|---------|
| `mcp-servers/email-mcp/index.js` | MCP Email Server |
| `approval_handler.py` | Watches & executes approvals |
| `orchestrator.py` | Creates plans & approval requests |
| `credentials.json` | Gmail OAuth2 credentials |
| `token.json` | Gmail access tokens |
| `AI_Employee_Vault/Needs_Action/` | Where you create email tasks |
| `AI_Employee_Vault/Pending_Approval/` | Where orchestrator puts approvals |
| `AI_Employee_Vault/Approved/` | Where you approve (move files here) |
| `AI_Employee_Vault/Done/Approvals/` | Archive of executed emails |
| `Logs/approvals.json` | Audit trail |

---

## SECURITY FEATURES

✅ **Human-in-the-Loop**: You must approve every email before sending
✅ **Rate Limiting**: Maximum 10 emails per hour
✅ **Audit Trail**: All emails logged with timestamp + executor
✅ **Approval Expiry**: Requests expire after 24 hours
✅ **Timestamp Validation**: Prevents replay attacks
✅ **MCP Sandboxing**: Email server runs isolated, on-demand

---

## NEXT STEPS

1. Create test email task (see Quick Start)
2. Watch orchestrator process it
3. Approve in Approved/ folder
4. Check logs for success
5. Done! 🎉

For production use:
- Customize email templates
- Set up email schedules
- Monitor rate limits
- Review audit logs regularly
