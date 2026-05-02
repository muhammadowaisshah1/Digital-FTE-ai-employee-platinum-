# Vault Sync Skill — Platinum Tier

## Purpose
Git-based synchronization of the Obsidian vault between Cloud and Local agents.

## Tier
Platinum

## Component
- `vault_sync.py` — Git sync manager

## Commands
```bash
python vault_sync.py --init              # Initialize git repo + remote
python vault_sync.py --push              # Commit and push changes
python vault_sync.py --pull              # Pull remote changes
python vault_sync.py --auto              # Continuous sync loop (60s)
python vault_sync.py --status            # Show sync status
```

## Security Rules
Files that are NEVER synced:
- `.env`, `credentials.json`, `token.json`
- WhatsApp session data
- Banking credentials
- Any file matching `*.credentials`, `*.token`, `*.session`

## Conflict Resolution
When both agents modify the same file:
1. Parse frontmatter timestamps from both versions
2. Keep the version with the newer timestamp
3. Log the conflict resolution

## Configuration
```bash
VAULT_PATH=./AI_Employee_Vault
VAULT_REMOTE=git@github.com:user/vault.git
SYNC_INTERVAL=60
AGENT_NAME=local  # or "cloud"
```

## Heartbeat
Each sync cycle writes a heartbeat file to detect agent status:
- Cloud: `Updates/cloud_heartbeat.json`
- Local: `Heartbeats/local.json`
