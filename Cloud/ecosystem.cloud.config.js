// =============================================================================
// Platinum Digital FTE - PM2 Cloud Ecosystem Config
// Processes that run in the cloud deployment only
// =============================================================================

module.exports = {
  apps: [
    // -------------------------------------------------------------------------
    // Cloud Orchestrator - main decision loop for cloud-based task processing
    // -------------------------------------------------------------------------
    {
      name: "cloud-orchestrator",
      script: "python",
      args: "cloud_orchestrator.py",
      cwd: "/app",
      watch: false,
      autorestart: true,
      max_restarts: 10,
      restart_delay: 5000,
      env: {
        AGENT_MODE: "cloud",
      },
    },

    // -------------------------------------------------------------------------
    // Gmail Watcher - monitors inbox for new tasks / approvals
    // -------------------------------------------------------------------------
    {
      name: "gmail-watcher",
      script: "python",
      args: "gmail_watcher.py",
      cwd: "/app",
      watch: false,
      autorestart: true,
      max_restarts: 10,
      restart_delay: 10000,
    },

    // -------------------------------------------------------------------------
    // LinkedIn Watcher - monitors LinkedIn for engagement opportunities
    // -------------------------------------------------------------------------
    {
      name: "linkedin-watcher",
      script: "python",
      args: "linkedin_watcher.py",
      cwd: "/app",
      watch: false,
      autorestart: true,
      max_restarts: 10,
      restart_delay: 10000,
    },

    // -------------------------------------------------------------------------
    // Vault Sync - keeps local vault in sync with remote git repository
    // -------------------------------------------------------------------------
    {
      name: "vault-sync",
      script: "python",
      args: "vault_sync.py --auto",
      cwd: "/app",
      watch: false,
      autorestart: true,
      max_restarts: 5,
      restart_delay: 15000,
    },

    // -------------------------------------------------------------------------
    // Health Check - continuous health monitoring loop
    // -------------------------------------------------------------------------
    {
      name: "health-check",
      script: "python",
      args: "health_check.py --loop",
      cwd: "/app",
      watch: false,
      autorestart: true,
      max_restarts: 10,
      restart_delay: 5000,
    },

    // -------------------------------------------------------------------------
    // Log Rotation - daily cron to rotate and compress log files
    // -------------------------------------------------------------------------
    {
      name: "log-rotation",
      script: "python",
      args: "log_rotation.py",
      cwd: "/app",
      cron_restart: "0 2 * * *",  // daily at 02:00 UTC
      watch: false,
      autorestart: false,         // cron handles restart
    },
  ],
};
