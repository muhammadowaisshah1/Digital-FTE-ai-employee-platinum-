"""
test_odoo_connection.py
========================
Tests connection to local Odoo 19 instance via XML-RPC API.
Uses only Python stdlib — no extra dependencies needed.

Usage:
    python test_odoo_connection.py

    # Or from Silver Tier project root:
    python Odoo_Integration/test_odoo_connection.py
"""

import os
import sys
import json
import xmlrpc.client
from pathlib import Path
from datetime import datetime

# ---------------------------------------------------------------------------
# Config — reads from .env if available, falls back to defaults
# ---------------------------------------------------------------------------
def _load_env():
    env_file = Path(__file__).parent.parent / ".env"
    env = {}
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip().strip('"')
    return env

_env = _load_env()

ODOO_URL      = _env.get("ODOO_URL",      "http://localhost:8069")
ODOO_DB       = _env.get("ODOO_DB",       "ai_employee_accounting")
ODOO_USERNAME = _env.get("ODOO_USERNAME", "syedowaisshahshah@gmail.com")
ODOO_PASSWORD = _env.get("ODOO_PASSWORD", "SilverAdmin2024")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _ok(msg):  print(f"  [PASS] {msg}")
def _fail(msg): print(f"  [FAIL] {msg}")
def _info(msg): print(f"  [INFO] {msg}")
def _section(title): print(f"\n{'='*55}\n  {title}\n{'='*55}")

# ---------------------------------------------------------------------------
# Test 1: Server reachable
# ---------------------------------------------------------------------------
def test_server_reachable():
    _section("TEST 1: Server Reachable")
    import urllib.request
    try:
        with urllib.request.urlopen(f"{ODOO_URL}/web/", timeout=5) as r:
            code = r.getcode()
            _ok(f"HTTP {code} — Odoo is running at {ODOO_URL}")
            return True
    except Exception as e:
        _fail(f"Cannot reach {ODOO_URL}: {e}")
        _info("Is Odoo running? Run: ~/odoo19/start_odoo.sh")
        return False

# ---------------------------------------------------------------------------
# Test 2: Authenticate and get uid
# ---------------------------------------------------------------------------
def test_authenticate():
    _section("TEST 2: Authenticate")
    try:
        common = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/common")
        version = common.version()
        _ok(f"Odoo version: {version['server_version']}")

        uid = common.authenticate(ODOO_DB, ODOO_USERNAME, ODOO_PASSWORD, {})
        if uid:
            _ok(f"Authenticated as '{ODOO_USERNAME}' — uid={uid}")
            return uid
        else:
            _fail(f"Authentication failed for '{ODOO_USERNAME}'")
            _info("Check ODOO_USERNAME and ODOO_PASSWORD in .env")
            return None
    except Exception as e:
        _fail(f"XML-RPC error: {e}")
        return None

# ---------------------------------------------------------------------------
# Test 3: Company information
# ---------------------------------------------------------------------------
def test_company_info(uid):
    _section("TEST 3: Company Information")
    try:
        models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object")
        companies = models.execute_kw(
            ODOO_DB, uid, ODOO_PASSWORD,
            'res.company', 'search_read',
            [[]],
            {'fields': ['name', 'email', 'currency_id', 'country_id', 'phone'], 'limit': 10}
        )
        for c in companies:
            _ok(f"Company: {c['name']}")
            _info(f"  Email   : {c.get('email') or '—'}")
            _info(f"  Phone   : {c.get('phone') or '—'}")
            _info(f"  Currency: {c['currency_id'][1] if c.get('currency_id') else '—'}")
            _info(f"  Country : {c['country_id'][1] if c.get('country_id') else '—'}")
        return True
    except Exception as e:
        _fail(f"Could not fetch companies: {e}")
        return False

# ---------------------------------------------------------------------------
# Test 4: Chart of Accounts
# ---------------------------------------------------------------------------
def test_chart_of_accounts(uid):
    _section("TEST 4: Chart of Accounts")
    try:
        models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object")
        accounts = models.execute_kw(
            ODOO_DB, uid, ODOO_PASSWORD,
            'account.account', 'search_read',
            [[]],
            {'fields': ['code', 'name', 'account_type'], 'limit': 5}
        )
        count = models.execute_kw(
            ODOO_DB, uid, ODOO_PASSWORD,
            'account.account', 'search_count', [[]]
        )
        _ok(f"Chart of Accounts loaded — {count} accounts total")
        _info("First 5 accounts:")
        for a in accounts:
            _info(f"  {a['code']:10s} | {a['name'][:40]:40s} | {a['account_type']}")
        return True
    except Exception as e:
        _fail(f"Could not fetch accounts: {e}")
        return False

# ---------------------------------------------------------------------------
# Test 5: Journals
# ---------------------------------------------------------------------------
def test_journals(uid):
    _section("TEST 5: Accounting Journals")
    try:
        models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object")
        journals = models.execute_kw(
            ODOO_DB, uid, ODOO_PASSWORD,
            'account.journal', 'search_read',
            [[]],
            {'fields': ['name', 'type', 'code'], 'limit': 10}
        )
        _ok(f"Found {len(journals)} journal(s)")
        for j in journals:
            _info(f"  [{j['code']:5s}] {j['name']:30s} type={j['type']}")
        return True
    except Exception as e:
        _fail(f"Could not fetch journals: {e}")
        return False

# ---------------------------------------------------------------------------
# Test 6: Create and delete a test invoice (dry run)
# ---------------------------------------------------------------------------
def test_invoice_api(uid):
    _section("TEST 6: Invoice API (create + delete test)")
    try:
        models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object")

        # Get first partner (customer)
        partners = models.execute_kw(
            ODOO_DB, uid, ODOO_PASSWORD,
            'res.partner', 'search_read',
            [[['customer_rank', '>', 0]]],
            {'fields': ['name'], 'limit': 1}
        )

        if not partners:
            # Use company itself as partner
            partners = models.execute_kw(
                ODOO_DB, uid, ODOO_PASSWORD,
                'res.partner', 'search_read',
                [[]],
                {'fields': ['name'], 'limit': 1}
            )

        partner_id = partners[0]['id'] if partners else 1
        partner_name = partners[0]['name'] if partners else 'Unknown'

        # Create draft invoice
        invoice_id = models.execute_kw(
            ODOO_DB, uid, ODOO_PASSWORD,
            'account.move', 'create',
            [{
                'move_type': 'out_invoice',
                'partner_id': partner_id,
                'invoice_date': datetime.today().strftime('%Y-%m-%d'),
                'ref': 'TEST-SILVER-TIER-AI',
            }]
        )
        _ok(f"Test invoice created — id={invoice_id}, partner='{partner_name}'")

        # Read it back
        inv = models.execute_kw(
            ODOO_DB, uid, ODOO_PASSWORD,
            'account.move', 'read',
            [[invoice_id]],
            {'fields': ['name', 'state', 'move_type', 'partner_id']}
        )[0]
        _info(f"  Invoice: {inv['name']} | state={inv['state']} | type={inv['move_type']}")

        # Delete test invoice
        models.execute_kw(
            ODOO_DB, uid, ODOO_PASSWORD,
            'account.move', 'unlink',
            [[invoice_id]]
        )
        _ok(f"Test invoice deleted — API write access confirmed")
        return True
    except Exception as e:
        _fail(f"Invoice API test failed: {e}")
        return False

# ---------------------------------------------------------------------------
# Test 7: User info
# ---------------------------------------------------------------------------
def test_user_info(uid):
    _section("TEST 7: Current User Info")
    try:
        models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object")
        users = models.execute_kw(
            ODOO_DB, uid, ODOO_PASSWORD,
            'res.users', 'read',
            [[uid]],
            {'fields': ['name', 'login', 'email']}
        )
        u = users[0]
        _ok(f"User: {u['name']} (login={u['login']})")
        _info(f"  Email : {u.get('email') or '—'}")
        return True
    except Exception as e:
        _fail(f"Could not fetch user info: {e}")
        return False

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    print("\n" + "="*55)
    print("  Odoo 19 Connection Test — Gold Tier AI Employee")
    print("="*55)
    print(f"  URL      : {ODOO_URL}")
    print(f"  Database : {ODOO_DB}")
    print(f"  Username : {ODOO_USERNAME}")
    print("="*55)

    results = {}

    # Test 1: Reachable
    results["server_reachable"] = test_server_reachable()
    if not results["server_reachable"]:
        print("\n[ABORT] Odoo not reachable. Start it first.\n")
        sys.exit(1)

    # Test 2: Auth
    uid = test_authenticate()
    results["authenticate"] = uid is not None
    if not uid:
        print("\n[ABORT] Authentication failed. Check credentials.\n")
        sys.exit(1)

    # Tests 3-7
    results["company_info"]       = test_company_info(uid)
    results["chart_of_accounts"]  = test_chart_of_accounts(uid)
    results["journals"]           = test_journals(uid)
    results["invoice_api"]        = test_invoice_api(uid)
    results["user_info"]          = test_user_info(uid)

    # Summary
    _section("SUMMARY")
    passed = sum(1 for v in results.values() if v)
    total  = len(results)
    for test_name, ok in results.items():
        status = "[PASS]" if ok else "[FAIL]"
        print(f"  {status} {test_name}")
    print(f"\n  Result: {passed}/{total} tests passed")

    if passed == total:
        print("\n  Odoo API fully operational!")
        print("  Ready for accounting automation.\n")
    else:
        print("\n  Some tests failed — check output above.\n")

    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
