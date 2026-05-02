# Domain Router Skill — Platinum Tier

## Purpose
Routes incoming tasks to the correct domain folder and manages claim-by-move ownership between Cloud and Local agents.

## Tier
Platinum

## Component
- `domain_router.py` — Domain routing + claim management

## Domains
| Domain | Owner | Trigger Patterns |
|--------|-------|-----------------|
| email | cloud | email, gmail, inbox, mail |
| social | cloud | linkedin, facebook, instagram, twitter, post |
| whatsapp | local | whatsapp, wa_, chat |
| payments | local | payment, invoice, odoo, bank, transaction |
| files | local | file_, document, upload, drop |

## Claim-by-Move Rule
1. Task arrives in `/Needs_Action/<domain>/`
2. First agent to move it to `/In_Progress/<agent>/` owns it
3. Other agent must ignore claimed tasks
4. Claim metadata written as `.claim.json` alongside the task

## Usage
```bash
# Route all unclassified tasks
python domain_router.py --route-all --agent local

# Show domain statistics
python domain_router.py --stats --agent cloud
```

## Dashboard Single-Writer
- `DashboardWriter` class — ONLY used by Local Agent
- `CloudUpdateWriter` class — Used by Cloud Agent to write to `/Updates/`
- Local merges cloud updates into Dashboard.md
