# Ralph Wiggum Autonomous Loop

**"I'm helping!"** — Ralph Wiggum

The Ralph Wiggum loop keeps Claude working on multi-step tasks autonomously
until the task file reaches `/Done`, with a hard cap of 10 iterations to prevent
runaway loops.

---

## What It Does

Instead of processing a task in one pass, Ralph monitors the task file through
the entire pipeline, re-triggering reasoning and execution at each stuck state:

```
Needs_Action → In_Progress → [Plans/] → [Pending_Approval/] → [Approved/] → Done
     ^                                          |
     |                                          |
     +---- re-trigger plan_builder if stuck ----+
```

Each iteration:
1. Locate the task file (scan all vault folders)
2. Detect current state
3. Take the appropriate next action (plan / wait / auto-approve / execute)
4. Wait for the system to react (orchestrator + approval_handler)
5. If not Done → re-run with accumulated context
6. Hard stop at 10 iterations

---

## Files

| File | Purpose |
|------|---------|
| `ralph_wiggum_hook.py` | Main loop implementation |
| `ralph-loop.bat` | Windows CLI wrapper |
| `skills/ralph_wiggum/SKILL.md` | This documentation |

### Logs Written
- `Logs/ralph_loops.json` — structured JSON log of every loop run and iteration
- `Logs/ralph_wiggum.log` — human-readable operation log (rotating, 500 KB max)

---

## When the Orchestrator Uses Ralph

When the orchestrator picks up a new task from `/Needs_Action`, it checks for
multi-step signals before processing:

**Signals that trigger Ralph loop:**
- File contains `ralph_loop: true` or `multi_step: true` (explicit opt-in)
- 2+ of these patterns appear in the task:
  - Numbered steps ("Step 1:", "1. Read email")
  - Transition words ("then send", "after approval")
  - Keywords: "workflow", "sequence", "multi-step", "requires approval then"

Single-step tasks (email send, LinkedIn post) go through the standard pipeline.

---

## CLI Usage

```bash
# Basic: run loop on an existing task file
python ralph_wiggum_hook.py --task "20260304_095023_email_task.md"

# With auto-approve (testing/demo)
python ralph_wiggum_hook.py --task "task.md" --auto-approve

# Create task and immediately run the loop
python ralph_wiggum_hook.py --create-and-run \
  --prompt "Read the latest client email, draft a reply, get approval, send it." \
  --to "client@example.com" \
  --subject "Re: Project Update" \
  --body "See attached notes."

# Limit iterations
python ralph_wiggum_hook.py --task "task.md" --max-iter 5

# Windows wrapper (same args pass through)
ralph-loop.bat --task "task.md" --auto-approve
```

---

## State Machine

| State | Action Taken |
|-------|-------------|
| `needs_action` | Call plan_builder to create PLAN_ and APPROVAL_ files |
| `in_progress` | Wait (orchestrator is working) — re-plan if stuck >2 iterations |
| `pending_approval` | Wait for human, or auto-approve if `--auto-approve` flag |
| `approved` | Execute task directly (call orchestrator's execute_task) |
| `done` | Loop exits successfully |
| `not_found` | Warn and exit after 3 misses |

---

## Loop Limits

- **Max 10 iterations** — hard cap, never infinite
- **Poll interval** — 8 seconds between state checks (configurable)
- **Approval timeout** — 120 seconds (configurable), then logs "approval pending"
- On timeout: loop exits with `success: False, final_state: "pending_approval"`

---

## Audit Trail

Every loop run writes to `Logs/ralph_loops.json`:
```json
{
  "task_stem": "20260304_email_task",
  "started_at": "2026-03-04T09:50:23Z",
  "completed_at": "2026-03-04T09:52:41Z",
  "success": true,
  "iterations": 4,
  "final_state": "done",
  "iteration_log": [
    {"iteration": 1, "state": "needs_action", "action": "run_plan_builder"},
    {"iteration": 2, "state": "pending_approval", "action": "waiting"},
    {"iteration": 3, "state": "approved", "action": "execute_task"},
    {"iteration": 4, "state": "done", "action": "complete"}
  ]
}
```

---

## PM2 Integration

Ralph loop is not a PM2 daemon — it runs as a subprocess for individual tasks.
The orchestrator and approval_handler PM2 processes handle the pipeline;
Ralph supervises across those boundaries.

---

## Testing

```bash
# Quick demo (auto-approves, shows all state transitions)
python ralph_wiggum_hook.py --create-and-run \
  --prompt "Step 1: Draft reply to client. Step 2: Get approval. Step 3: Send." \
  --to "demo@example.com" --subject "Test" --body "Test body" \
  --auto-approve --max-iter 10

# Check the loop log
python view_logs.py --action task_completed --last 1
```
