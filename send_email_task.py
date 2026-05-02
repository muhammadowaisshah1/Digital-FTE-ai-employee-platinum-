from datetime import datetime
from pathlib import Path

vault = Path("AI_Employee_Vault")
ts = datetime.now().strftime("%Y%m%d_%H%M%S")
filename = f"{ts}_gmail.com_send_invoice_reminder.md"

content = f"""---
type: gmail
from: maviashah7654321@gmail.com
subject: Invoice Payment Reminder
to: syedowaisshahshah@gmail.com
body: This is a test invoice reminder email sent by AI Employee
action: email_send
---

Dear Client,

Your invoice is pending. Please process payment at your earliest convenience.

Thank you,
AI Employee
"""

path = vault / "Needs_Action" / filename
path.write_text(content)
print(f"✓ Email task created: {filename}")
print(f"  Check Pending_Approval/ in 15 seconds for approval request")
