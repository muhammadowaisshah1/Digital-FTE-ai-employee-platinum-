// ================================================================
// ecosystem.config.js  —  AI Employee Platinum Tier
// PM2 process manager configuration
//
// LOCAL processes (run on user's machine):
//   local-agent, whatsapp-watcher, approval-handler,
//   vault-sync, health-check, log-rotation, log-analytics, ceo-briefing
//
// CLOUD processes defined in: Cloud/ecosystem.cloud.config.js
//   cloud-agent, gmail-watcher, linkedin-watcher, vault-sync-cloud
//
// Start:   pm2 start ecosystem.config.js
// Stop:    pm2 stop all
// Status:  pm2 status
// Logs:    pm2 logs
// Monitor: pm2 monit
// ================================================================

const BASE  = 'D:/Digital_FTEs/Platinum';
const VAULT = `${BASE}/AI_Employee_Vault`;
const LOGS  = `${BASE}/pm2-logs`;

// Shared env for all local processes
const commonEnv = {
  VAULT_PATH:  VAULT,
  GMAIL_CREDS: `${BASE}/credentials.json`,
  GMAIL_TOKEN: `${BASE}/token.json`,
  DRY_RUN:     'false',
  AGENT_MODE:  'local',
};

module.exports = {
  apps: [

    // ------------------------------------------------------------------
    // 1. LOCAL AGENT — Platinum tier local orchestrator
    //    Executes approved tasks, handles local-only domains,
    //    single-writer for Dashboard.md
    // ------------------------------------------------------------------
    {
      name:               'local-agent',
      script:             'local_orchestrator.py',
      interpreter:        'python',
      args:               '--live',
      cwd:                BASE,
      instances:          1,
      autorestart:        true,
      watch:              false,
      max_memory_restart: '500M',
      restart_delay:      5000,
      env:                {
        ...commonEnv,
        EMAIL_MCP_SERVER: `${BASE}/mcp-servers/email-mcp/index.js`,
        ODOO_MCP_SERVER:  `${BASE}/mcp-servers/odoo-mcp/index.js`,
      },
      error_file:         `${LOGS}/local-agent-error.log`,
      out_file:           `${LOGS}/local-agent-out.log`,
      log_date_format:    'YYYY-MM-DD HH:mm:ss',
    },

    // ------------------------------------------------------------------
    // 2. Legacy Orchestrator (backward compat — handles root Needs_Action)
    // ------------------------------------------------------------------
    {
      name:               'orchestrator',
      script:             'orchestrator.py',
      interpreter:        'python',
      args:               '--live',
      cwd:                BASE,
      instances:          1,
      autorestart:        true,
      watch:              false,
      max_memory_restart: '500M',
      restart_delay:      5000,
      env:                commonEnv,
      error_file:         `${LOGS}/orchestrator-error.log`,
      out_file:           `${LOGS}/orchestrator-out.log`,
      log_date_format:    'YYYY-MM-DD HH:mm:ss',
    },

    // ------------------------------------------------------------------
    // 3. WhatsApp Watcher — LOCAL only (Platinum: local owns WhatsApp)
    // ------------------------------------------------------------------
    {
      name:               'whatsapp-watcher',
      script:             'whatsapp_watcher.py',
      interpreter:        'python',
      cwd:                BASE,
      instances:          1,
      autorestart:        true,
      watch:              false,
      max_memory_restart: '600M',
      restart_delay:      10000,
      env: {
        VAULT_PATH:             VAULT,
        WHATSAPP_SESSION_PATH:  `${BASE}/.whatsapp_session`,
      },
      error_file:         `${LOGS}/whatsapp-error.log`,
      out_file:           `${LOGS}/whatsapp-out.log`,
      log_date_format:    'YYYY-MM-DD HH:mm:ss',
    },

    // ------------------------------------------------------------------
    // 4. Approval Handler — watches Pending_Approval / Approved / Rejected
    // ------------------------------------------------------------------
    {
      name:               'approval-handler',
      script:             'approval_handler.py',
      interpreter:        'python',
      args:               '--live',
      cwd:                BASE,
      instances:          1,
      autorestart:        true,
      watch:              false,
      max_memory_restart: '200M',
      restart_delay:      5000,
      env:                commonEnv,
      error_file:         `${LOGS}/approval-error.log`,
      out_file:           `${LOGS}/approval-out.log`,
      log_date_format:    'YYYY-MM-DD HH:mm:ss',
    },

    // ------------------------------------------------------------------
    // 5. Vault Sync — Git-based sync with Cloud (Platinum)
    //    Pulls/pushes vault changes every 60 seconds
    // ------------------------------------------------------------------
    {
      name:               'vault-sync',
      script:             'vault_sync.py',
      interpreter:        'python',
      args:               '--auto',
      cwd:                BASE,
      instances:          1,
      autorestart:        true,
      watch:              false,
      max_memory_restart: '200M',
      restart_delay:      5000,
      env: {
        ...commonEnv,
        VAULT_REMOTE:   '',  // Set to your Git remote URL
        SYNC_INTERVAL:  '60',
        AGENT_NAME:     'local',
      },
      error_file:         `${LOGS}/vault-sync-error.log`,
      out_file:           `${LOGS}/vault-sync-out.log`,
      log_date_format:    'YYYY-MM-DD HH:mm:ss',
    },

    // ------------------------------------------------------------------
    // 6. Health Check — runs every 5 minutes
    // ------------------------------------------------------------------
    {
      name:               'health-check',
      script:             'health_check.py',
      interpreter:        'python',
      args:               '--loop --interval 300',
      cwd:                BASE,
      instances:          1,
      autorestart:        true,
      watch:              false,
      max_memory_restart: '200M',
      restart_delay:      5000,
      env: {
        ...commonEnv,
        BASE_DIR: BASE,
      },
      error_file:         `${LOGS}/health-check-error.log`,
      out_file:           `${LOGS}/health-check-out.log`,
      log_date_format:    'YYYY-MM-DD HH:mm:ss',
    },

    // ------------------------------------------------------------------
    // 7. Log Rotation — daily at midnight
    // ------------------------------------------------------------------
    {
      name:               'log-rotation',
      script:             'log_rotation.py',
      interpreter:        'python',
      cwd:                BASE,
      instances:          1,
      autorestart:        false,
      watch:              false,
      max_memory_restart: '200M',
      cron_restart:       '0 0 * * *',
      env: {
        ...commonEnv,
        BASE_DIR: BASE,
      },
      error_file:         `${LOGS}/log-rotation-error.log`,
      out_file:           `${LOGS}/log-rotation-out.log`,
      log_date_format:    'YYYY-MM-DD HH:mm:ss',
    },

    // ------------------------------------------------------------------
    // 8. Log Analytics — daily at 00:05
    // ------------------------------------------------------------------
    {
      name:               'log-analytics',
      script:             'log_analytics.py',
      interpreter:        'python',
      cwd:                BASE,
      instances:          1,
      autorestart:        false,
      watch:              false,
      max_memory_restart: '200M',
      cron_restart:       '5 0 * * *',
      env: {
        ...commonEnv,
        BASE_DIR: BASE,
      },
      error_file:         `${LOGS}/log-analytics-error.log`,
      out_file:           `${LOGS}/log-analytics-out.log`,
      log_date_format:    'YYYY-MM-DD HH:mm:ss',
    },

    // ------------------------------------------------------------------
    // 9. CEO Briefing — Sunday 6 PM UTC (11 PM PKT)
    // ------------------------------------------------------------------
    {
      name:               'ceo-briefing',
      script:             'ceo_briefing_generator.py',
      interpreter:        'python',
      cwd:                `${BASE}/CEO_Briefings`,
      instances:          1,
      autorestart:        false,
      watch:              false,
      max_memory_restart: '300M',
      cron_restart:       '0 18 * * 0',
      env: {
        ...commonEnv,
        BASE_DIR:       BASE,
        ODOO_URL:       'http://localhost:8069',
        ODOO_DB:        'ai_employee_accounting',
        ODOO_USERNAME:  'syedowaisshahshah@gmail.com',
        ODOO_PASSWORD:  'SilverAdmin2024',
      },
      error_file:         `${LOGS}/ceo-briefing-error.log`,
      out_file:           `${LOGS}/ceo-briefing-out.log`,
      log_date_format:    'YYYY-MM-DD HH:mm:ss',
    },

    // ------------------------------------------------------------------
    // 10. LinkedIn Poster — every 2 hours (LOCAL executes posts)
    // ------------------------------------------------------------------
    {
      name:               'linkedin-poster',
      script:             'linkedin_poster.py',
      interpreter:        'python',
      cwd:                BASE,
      instances:          1,
      autorestart:        false,
      watch:              false,
      max_memory_restart: '400M',
      cron_restart:       '0 */2 * * *',
      env: {
        VAULT_PATH:            VAULT,
        LINKEDIN_SESSION_PATH: `${BASE}/.linkedin_session`,
        LINKEDIN_EMAIL:        'leddawood6@gmail.com',
        LINKEDIN_PASSWORD:     'AIagentsowais8',
        LINKEDIN_DRY_RUN:      'false',
      },
      error_file:         `${LOGS}/linkedin-poster-error.log`,
      out_file:           `${LOGS}/linkedin-poster-out.log`,
      log_date_format:    'YYYY-MM-DD HH:mm:ss',
    },

  ],
};
