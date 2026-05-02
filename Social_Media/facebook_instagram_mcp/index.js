/**
 * facebook_instagram_mcp/index.js
 * =================================
 * MCP server for Facebook & Instagram integration via Meta Graph API.
 *
 * Tools:
 *   - post_to_facebook   : Draft a Facebook page post  → /Pending_Approval/social_media
 *   - post_to_instagram  : Draft an Instagram post     → /Pending_Approval/social_media
 *   - get_fb_insights    : Read Facebook page insights (read-only)
 *   - get_ig_insights    : Read Instagram account insights (read-only)
 *
 * IMPORTANT: post_to_facebook and post_to_instagram NEVER publish directly.
 * They write a structured draft to /Pending_Approval/social_media/ for human review.
 * The approval_handler picks up approved files and calls the Graph API to publish.
 *
 * Environment variables:
 *   META_ACCESS_TOKEN       Long-lived Page Access Token
 *   META_PAGE_ID            Facebook Page ID
 *   META_IG_ACCOUNT_ID      Instagram Business Account ID (linked to the Page)
 *   VAULT_PATH              D:/Digital_FTEs/Silver Tier/AI_Employee_Vault
 *
 * Transport: stdio
 */

import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import fetch from "node-fetch";
import fs from "fs";
import path from "path";

// ---------------------------------------------------------------------------
// Logging
// ---------------------------------------------------------------------------
const log  = (...a) => process.stderr.write(`[fb-ig-mcp] ${a.join(" ")}\n`);
const warn = (...a) => process.stderr.write(`[fb-ig-mcp WARN] ${a.join(" ")}\n`);
const err  = (...a) => process.stderr.write(`[fb-ig-mcp ERROR] ${a.join(" ")}\n`);

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------
const ACCESS_TOKEN    = process.env.META_ACCESS_TOKEN    || "";
const PAGE_ID         = process.env.META_PAGE_ID         || "";
const IG_ACCOUNT_ID   = process.env.META_IG_ACCOUNT_ID   || "";
const VAULT_PATH      = process.env.VAULT_PATH           || "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault";

const APPROVAL_DIR    = path.join(VAULT_PATH, "Pending_Approval", "social_media");
const LOGS_DIR        = path.join(VAULT_PATH, "Logs");
const GRAPH_API       = "https://graph.facebook.com/v19.0";

// ---------------------------------------------------------------------------
// Vault helpers
// ---------------------------------------------------------------------------
function ensureDir(dir) {
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
}

function writeApprovalDraft(platform, action, payload) {
  ensureDir(APPROVAL_DIR);
  const ts   = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  const slug = payload.message
    ? payload.message.slice(0, 30).replace(/[^a-zA-Z0-9]/g, "_")
    : action;
  const name = `APPROVAL_${ts}_${platform}_${action}_${slug}.json`;
  const file = path.join(APPROVAL_DIR, name);
  const entry = {
    created_at:     new Date().toISOString(),
    source:         "fb-ig-mcp",
    platform,
    action_type:    action,
    status:         "pending_approval",
    requires_human: true,
    payload,
    instructions:   [
      `Review the post draft below.`,
      `To PUBLISH: move this file to ${VAULT_PATH}/Approved/social_media/`,
      `To CANCEL:  move this file to ${VAULT_PATH}/Rejected/`,
      `The approval_handler will then call the Meta Graph API to publish.`,
    ].join("\n"),
  };
  fs.writeFileSync(file, JSON.stringify(entry, null, 2), "utf8");
  log(`Draft written: ${name}`);
  return file;
}

function auditLog(entry) {
  ensureDir(LOGS_DIR);
  const today = new Date().toISOString().slice(0, 10);
  const logFile = path.join(LOGS_DIR, `social_media_${today}.jsonl`);
  fs.appendFileSync(logFile, JSON.stringify({ ...entry, ts: new Date().toISOString() }) + "\n", "utf8");
}

// ---------------------------------------------------------------------------
// Meta Graph API helper
// ---------------------------------------------------------------------------
async function graphGet(endpoint, params = {}) {
  if (!ACCESS_TOKEN) throw new Error("META_ACCESS_TOKEN env var not set");
  const url = new URL(`${GRAPH_API}/${endpoint}`);
  url.searchParams.set("access_token", ACCESS_TOKEN);
  for (const [k, v] of Object.entries(params)) {
    url.searchParams.set(k, String(v));
  }
  const res = await fetch(url.toString());
  const data = await res.json();
  if (data.error) throw new Error(`Graph API error: ${data.error.message} (code ${data.error.code})`);
  return data;
}

// ---------------------------------------------------------------------------
// Tool implementations
// ---------------------------------------------------------------------------

/**
 * TOOL 1: post_to_facebook
 * Drafts a Facebook Page post — writes to /Pending_Approval/social_media
 */
async function toolPostToFacebook({ message, link, image_url, scheduled_time, tags }) {
  if (!message || message.trim().length === 0) {
    throw new Error("message is required");
  }

  const payload = {
    platform:       "facebook",
    page_id:        PAGE_ID,
    message:        message.trim(),
    link:           link || null,
    image_url:      image_url || null,
    scheduled_time: scheduled_time || null,
    tags:           tags || [],
    graph_endpoint: `${PAGE_ID}/feed`,
    graph_params: {
      message,
      ...(link       ? { link }       : {}),
      ...(scheduled_time ? {
        published:          false,
        scheduled_publish_time: Math.floor(new Date(scheduled_time).getTime() / 1000),
      } : {}),
    },
    char_count: message.length,
  };

  const file = writeApprovalDraft("facebook", "post", payload);
  auditLog({ action: "fb_post_queued", chars: message.length, scheduled: scheduled_time || null });

  return {
    status:        "pending_approval",
    message:       "Facebook post draft saved. Awaiting human approval.",
    approval_file: file,
    preview: {
      platform: "Facebook",
      message:  message.slice(0, 100) + (message.length > 100 ? "..." : ""),
      has_link:  Boolean(link),
      has_image: Boolean(image_url),
      scheduled: scheduled_time || "publish immediately on approval",
    },
    next_step: "Move the approval file to /Approved/social_media/ to publish.",
  };
}

/**
 * TOOL 2: post_to_instagram
 * Drafts an Instagram post — writes to /Pending_Approval/social_media
 */
async function toolPostToInstagram({ caption, image_url, video_url, post_type, hashtags, scheduled_time }) {
  if (!caption || caption.trim().length === 0) {
    throw new Error("caption is required");
  }
  if (!image_url && !video_url) {
    throw new Error("Either image_url or video_url is required for Instagram posts");
  }
  if (caption.length > 2200) {
    throw new Error(`Caption too long: ${caption.length} chars (max 2200)`);
  }

  // Build full caption with hashtags
  const hashtagStr = hashtags && hashtags.length > 0
    ? "\n\n" + hashtags.map(h => h.startsWith("#") ? h : `#${h}`).join(" ")
    : "";
  const fullCaption = caption.trim() + hashtagStr;

  const pType = post_type || (video_url ? "REELS" : "IMAGE");

  const payload = {
    platform:       "instagram",
    ig_account_id:  IG_ACCOUNT_ID,
    caption:        fullCaption,
    image_url:      image_url || null,
    video_url:      video_url || null,
    post_type:      pType,        // IMAGE | REELS | CAROUSEL
    hashtags:       hashtags || [],
    scheduled_time: scheduled_time || null,
    char_count:     fullCaption.length,
    hashtag_count:  (hashtags || []).length,
    graph_endpoint: `${IG_ACCOUNT_ID}/media`,
    graph_params: {
      caption: fullCaption,
      ...(image_url ? { image_url }  : {}),
      ...(video_url ? { video_url, media_type: "REELS" } : {}),
    },
  };

  const file = writeApprovalDraft("instagram", "post", payload);
  auditLog({ action: "ig_post_queued", type: pType, chars: fullCaption.length, hashtags: (hashtags || []).length });

  return {
    status:        "pending_approval",
    message:       "Instagram post draft saved. Awaiting human approval.",
    approval_file: file,
    preview: {
      platform:   "Instagram",
      type:       pType,
      caption:    fullCaption.slice(0, 100) + (fullCaption.length > 100 ? "..." : ""),
      has_image:  Boolean(image_url),
      has_video:  Boolean(video_url),
      hashtags:   (hashtags || []).length,
      scheduled:  scheduled_time || "publish immediately on approval",
    },
    next_step: "Move the approval file to /Approved/social_media/ to publish.",
  };
}

/**
 * TOOL 3: get_fb_insights
 * Returns Facebook page insights — read-only, no approval needed.
 */
async function toolGetFbInsights({ period, metrics }) {
  if (!ACCESS_TOKEN) {
    return {
      status: "no_credentials",
      message: "META_ACCESS_TOKEN not configured. Set it in environment variables.",
      instructions: "Get a Page Access Token from Meta Developer Console → https://developers.facebook.com",
    };
  }

  const defaultMetrics = ["page_views_total", "page_fans", "page_impressions", "page_engaged_users", "page_post_engagements"];
  const requestedMetrics = metrics && metrics.length > 0 ? metrics : defaultMetrics;
  const p = period || "week";

  const data = await graphGet(`${PAGE_ID}/insights`, {
    metric: requestedMetrics.join(","),
    period: p,
  });

  const insights = (data.data || []).map(m => ({
    name:   m.name,
    period: m.period,
    value:  m.values?.[m.values.length - 1]?.value ?? null,
    end_time: m.values?.[m.values.length - 1]?.end_time ?? null,
  }));

  auditLog({ action: "get_fb_insights", period: p, metrics_count: insights.length });

  return {
    page_id:  PAGE_ID,
    period:   p,
    as_of:    new Date().toISOString(),
    insights,
  };
}

/**
 * TOOL 4: get_ig_insights
 * Returns Instagram account insights — read-only, no approval needed.
 */
async function toolGetIgInsights({ period, metrics }) {
  if (!ACCESS_TOKEN) {
    return {
      status: "no_credentials",
      message: "META_ACCESS_TOKEN not configured. Set it in environment variables.",
      instructions: "Get a Page Access Token from Meta Developer Console → https://developers.facebook.com",
    };
  }

  const defaultMetrics = ["impressions", "reach", "profile_views", "follower_count", "accounts_engaged"];
  const requestedMetrics = metrics && metrics.length > 0 ? metrics : defaultMetrics;
  const p = period || "week";

  const data = await graphGet(`${IG_ACCOUNT_ID}/insights`, {
    metric: requestedMetrics.join(","),
    period: p,
  });

  const insights = (data.data || []).map(m => ({
    name:   m.name,
    period: m.period,
    value:  m.values?.[m.values.length - 1]?.value ?? null,
    end_time: m.values?.[m.values.length - 1]?.end_time ?? null,
  }));

  // Also get basic account info
  let accountInfo = {};
  try {
    accountInfo = await graphGet(IG_ACCOUNT_ID, {
      fields: "username,followers_count,media_count,biography",
    });
  } catch (_) {}

  auditLog({ action: "get_ig_insights", period: p, metrics_count: insights.length });

  return {
    ig_account_id: IG_ACCOUNT_ID,
    username:      accountInfo.username || null,
    followers:     accountInfo.followers_count || null,
    media_count:   accountInfo.media_count || null,
    period:        p,
    as_of:         new Date().toISOString(),
    insights,
  };
}

// ---------------------------------------------------------------------------
// MCP Server
// ---------------------------------------------------------------------------
const server = new McpServer({
  name:    "facebook-instagram",
  version: "1.0.0",
});

// ── TOOL 1 ──────────────────────────────────────────────────────────────────
server.tool(
  "post_to_facebook",
  "Create a Facebook Page post draft. REQUIRES HUMAN APPROVAL — saves to /Pending_Approval/social_media/. Never publishes directly.",
  {
    message: z.string().min(1).max(63206).describe("Post text content."),
    link: z.string().url().optional().describe("URL to share with the post."),
    image_url: z.string().url().optional().describe("Public image URL to attach."),
    scheduled_time: z.string().optional().describe("Schedule time as ISO 8601 string, e.g. '2026-03-10T14:00:00Z'. Leave empty for immediate publish on approval."),
    tags: z.array(z.string()).optional().describe("Content tags for internal organisation (not posted to Facebook)."),
  },
  async (args) => {
    try {
      log(`post_to_facebook: ${args.message.slice(0, 50)}...`);
      const result = await toolPostToFacebook(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`post_to_facebook: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ── TOOL 2 ──────────────────────────────────────────────────────────────────
server.tool(
  "post_to_instagram",
  "Create an Instagram post draft (image or Reel). REQUIRES HUMAN APPROVAL — saves to /Pending_Approval/social_media/. Never publishes directly.",
  {
    caption: z.string().min(1).max(2200).describe("Post caption (max 2200 chars)."),
    image_url: z.string().url().optional().describe("Public image URL (required for IMAGE posts)."),
    video_url: z.string().url().optional().describe("Public video URL (required for REELS)."),
    post_type: z.enum(["IMAGE", "REELS", "CAROUSEL"]).optional().default("IMAGE").describe("Post type."),
    hashtags: z.array(z.string()).optional().describe("Hashtags without # prefix, e.g. ['AI', 'productivity']."),
    scheduled_time: z.string().optional().describe("ISO 8601 schedule time, or leave empty for immediate publish on approval."),
  },
  async (args) => {
    try {
      log(`post_to_instagram: ${args.caption.slice(0, 50)}...`);
      const result = await toolPostToInstagram(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`post_to_instagram: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ── TOOL 3 ──────────────────────────────────────────────────────────────────
server.tool(
  "get_fb_insights",
  "Get Facebook Page performance insights. Read-only, no approval needed.",
  {
    period: z.enum(["day", "week", "month", "days_28"]).optional().default("week").describe("Reporting period."),
    metrics: z.array(z.string()).optional().describe(
      "Specific metrics to fetch. Default: page_views_total, page_fans, page_impressions, page_engaged_users, page_post_engagements."
    ),
  },
  async (args) => {
    try {
      log(`get_fb_insights: period=${args.period}`);
      const result = await toolGetFbInsights(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`get_fb_insights: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ── TOOL 4 ──────────────────────────────────────────────────────────────────
server.tool(
  "get_ig_insights",
  "Get Instagram account insights (reach, impressions, followers). Read-only, no approval needed.",
  {
    period: z.enum(["day", "week", "month", "days_28"]).optional().default("week").describe("Reporting period."),
    metrics: z.array(z.string()).optional().describe(
      "Specific metrics. Default: impressions, reach, profile_views, follower_count, accounts_engaged."
    ),
  },
  async (args) => {
    try {
      log(`get_ig_insights: period=${args.period}`);
      const result = await toolGetIgInsights(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`get_ig_insights: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------
log("Starting Facebook/Instagram MCP server...");
log(`Page ID: ${PAGE_ID || "(not configured)"} | IG Account: ${IG_ACCOUNT_ID || "(not configured)"}`);
log(`Approval dir: ${APPROVAL_DIR}`);

const transport = new StdioServerTransport();
await server.connect(transport);
log("Facebook/Instagram MCP server ready.");
