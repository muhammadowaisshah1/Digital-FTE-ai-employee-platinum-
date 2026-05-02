# Odoo 19 Community Edition — Setup Guide
## Gold Tier AI Employee — Accounting Integration

> **Status:** Installed and running on this machine
> **URL:** http://localhost:8069
> **Database:** ai_employee_accounting
> **Company:** Gold Tier AI

---

## 1. Architecture

Odoo runs inside **WSL2 (Ubuntu 24.04)** on Windows 11.
Windows Chrome accesses it at `http://localhost:8069` — WSL2 forwards ports automatically.

```
Windows Chrome
      |
      | http://localhost:8069
      v
WSL2 Ubuntu 24.04
  ├── PostgreSQL 16  (port 5432)
  └── Odoo 19        (port 8069)
        └── ~/odoo19/
              ├── odoo/          ← source code (git clone)
              ├── venv/          ← Python virtualenv
              ├── odoo.conf      ← configuration
              └── logs/          ← odoo.log
```

---

## 2. Installation (already done on this machine)

### Prerequisites
```bash
# WSL2 Ubuntu 24.04
sudo apt update && sudo apt install -y \
  postgresql postgresql-contrib \
  git python3-pip python3-dev python3-venv \
  libxml2-dev libxslt1-dev libldap2-dev libsasl2-dev \
  libtiff5-dev libjpeg8-dev libopenjp2-7-dev zlib1g-dev \
  libfreetype6-dev liblcms2-dev libwebp-dev \
  libharfbuzz-dev libfribidi-dev libxcb1-dev \
  libpq-dev build-essential wkhtmltopdf
```

### PostgreSQL Setup
```bash
sudo service postgresql start
sudo -u postgres psql -c "CREATE USER odoo_user WITH CREATEDB PASSWORD 'odoo_admin_2024';"
```

### Odoo Source
```bash
git clone --depth=1 --branch=19.0 https://github.com/odoo/odoo.git ~/odoo19/odoo
python3 -m venv ~/odoo19/venv
source ~/odoo19/venv/bin/activate
pip install -r ~/odoo19/odoo/requirements.txt
```

### Configuration File: `~/odoo19/odoo.conf`
```ini
[options]
db_host = localhost
db_port = 5432
db_user = odoo_user
db_password = odoo_admin_2024
db_name = False
admin_passwd = SilverTierAdmin2024!
http_port = 8069
http_interface = 0.0.0.0
logfile = /home/owais/odoo19/logs/odoo.log
log_level = info
addons_path = /home/owais/odoo19/odoo/addons
workers = 0
```

### Install Accounting Module
```bash
source ~/odoo19/venv/bin/activate
cd ~/odoo19/odoo
python odoo-bin -c ~/odoo19/odoo.conf \
  -d ai_employee_accounting \
  -i account \
  --stop-after-init
```

### Start / Stop Odoo
```bash
# Start
~/odoo19/start_odoo.sh

# Stop
pkill -f "odoo-bin"

# Check logs
tail -f ~/odoo19/logs/odoo.log
```

---

## 3. JSON-RPC API

Odoo Community Edition has a **built-in JSON-RPC API** — no configuration needed.
It is enabled by default and accessible at:

```
http://localhost:8069/jsonrpc
http://localhost:8069/web/dataset/call_kw   ← legacy endpoint (also works)
```

### Authentication Flow
```
1. POST /jsonrpc  →  common.authenticate()  →  returns uid (int)
2. POST /jsonrpc  →  object.execute_kw()    →  all subsequent calls use uid
```

### Authenticate (get uid)
```python
import xmlrpc.client

url = "http://localhost:8069"
db  = "ai_employee_accounting"
username = "syedowaisshahshah@gmail.com"
password = "SilverAdmin2024"

common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
uid = common.authenticate(db, username, password, {})
# uid = 2  (integer, your user id)
```

> Odoo supports both **XML-RPC** (built-in Python xmlrpc) and **JSON-RPC**.
> XML-RPC is simpler for Python — no extra dependencies needed.

### Call any model
```python
models = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object")

# Read company info
companies = models.execute_kw(
    db, uid, password,
    'res.company', 'search_read',
    [[]], {'fields': ['name', 'email', 'currency_id'], 'limit': 5}
)

# Create invoice
invoice_id = models.execute_kw(
    db, uid, password,
    'account.move', 'create',
    [{'move_type': 'out_invoice', 'partner_id': 1}]
)
```

---

## 4. Key API Models for Accounting

| Model | Purpose |
|-------|---------|
| `res.company` | Company info |
| `res.partner` | Customers / Vendors |
| `account.move` | Invoices & Bills |
| `account.move.line` | Invoice line items |
| `account.account` | Chart of Accounts |
| `account.journal` | Journals (Sales, Purchase, Bank) |
| `account.payment` | Payments |
| `res.currency` | Currencies |

---

## 5. Credentials (also in .env)

| Key | Value |
|-----|-------|
| `ODOO_URL` | `http://localhost:8069` |
| `ODOO_DB` | `ai_employee_accounting` |
| `ODOO_USERNAME` | `syedowaisshahshah@gmail.com` |
| `ODOO_PASSWORD` | `SilverAdmin2024` |
| `ODOO_ADMIN_PASSWORD` | `SilverTierAdmin2024!` |

---

## 6. Startup After Reboot

WSL2 services don't auto-start on Windows reboot. Run this in WSL:
```bash
~/odoo19/start_odoo.sh
```

Or add to Windows Task Scheduler to auto-run on login:
```
wsl -e bash -c "sudo service postgresql start && cd ~/odoo19/odoo && source ~/odoo19/venv/bin/activate && python odoo-bin -c ~/odoo19/odoo.conf &"
```
