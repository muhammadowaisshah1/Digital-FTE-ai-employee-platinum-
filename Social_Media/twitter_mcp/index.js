/**
 * twitter_mcp/index.js
 * =====================
 * MCP server for Twitter/X integration via Twitter API v2.
 *
 * Tools:
 *   - post_tweet     : Draft a tweet / thread → /Pending_Approval/social_media
 *   - get_mentions   : Get recent @mentions summary (read-only)
 *   - get_analytics  : Get tweet analytics & account summary (read-only)
 *
 * IMPORTANT: post_tweet NEVER publishes directly.
 * It writes a structured draft to /Pending_Approval/social_media/ for human review.
 *
 * Environment variables:
 *   TWITTER_BEARER_TOKEN     Bearer Token (for read-only endpoints)
 *   TWITTER_API_KEY          API Key (Consumer Key)
 *   TWITTER_API_SECRET       API Key Secret
 *   TWITTER_ACCESS_TOKEN     Access Token (your account)
 *   TWITTER_ACCESS_SECRET    Access Token Secret
 *   VAULT_PATH               D:/Digital_FTEs/Silver Tier/AI_Employee_Vault
 *
 * Transport: stdio
 */

import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import fetch from "node-fetch";
import fs from "fs";
import path from "path";
import crypto from "crypto";

// ---------------------------------------------------------------------------
// Logging
// ---------------------------------------------------------------------------
const log  = (...a) => process.stderr.write(`[twitter-mcp] ${a.join(" ")}\n`);
const warn = (...a) => process.stderr.write(`[twitter-mcp WARN] ${a.join(" ")}\n`);
const err  = (...a) => process.stderr.write(`[twitter-mcp ERROR] ${a.join(" ")}\n`);

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------
const BEARER_TOKEN    = process.env.TWITTER_BEARER_TOKEN   || "";
const API_KEY         = process.env.TWITTER_API_KEY        || "";
const API_SECRET      = process.env.TWITTER_API_SECRET     || "";
const ACCESS_TOKEN    = process.env.TWITTER_ACCESS_TOKEN   || "";
const ACCESS_SECRET   = process.env.TWITTER_ACCESS_SECRET  || "";
const VAULT_PATH      = process.env.VAULT_PATH             || "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault";

const APPROVAL_DIR    = path.join(VAULT_PATH, "Pending_Approval", "social_media");
const LOGS_DIR        = path.join(VAULT_PATH, "Logs");
const TWITTER_API_V2  = "https://api.twitter.com/2";

// ---------------------------------------------------------------------------
// Vault helpers
// ---------------------------------------------------------------------------
function ensureDir(dir) {
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
}

function writeApprovalDraft(action, payload) {
  ensureDir(APPROVAL_DIR);
  const ts   = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  const slug = (payload.text || payload.tweets?.[0]?.text || "tweet")
    .slice(0, 30)
    .replace(/[^a-zA-Z0-9]/g, "_");
  const name = `APPROVAL_${ts}_twitter_${action}_${slug}.json`;
  const file = path.join(APPROVAL_DIR, name);
  const entry = {
    created_at:     new Date().toISOString(),
    source:         "twitter-mcp",
    platform:       "twitter",
    action_type:    action,
    status:         "pending_approval",
    requires_human: true,
    payload,
    instructions: [
      `Review the tweet draft below.`,
      `To PUBLISH: move this file to ${VAULT_PATH}/Approved/social_media/`,
      `To CANCEL:  move this file to ${VAULT_PATH}/Rejected/`,
      `The approval_handler will then call Twitter API v2 to post the tweet.`,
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
// OAuth 1.0a signature helper (required for v2 write endpoints)
// ---------------------------------------------------------------------------
function buildOAuth1Header(method, url, params = {}) {
  const oauthParams = {
    oauth_consumer_key:     API_KEY,
    oauth_nonce:            crypto.randomBytes(16).toString("hex"),
    oauth_signature_method: "HMAC-SHA1",
    oauth_timestamp:        String(Math.floor(Date.now() / 1000)),
    oauth_token:            ACCESS_TOKEN,
    oauth_version:          "1.0",
  };

  const allParams = { ...params, ...oauthParams };
  const paramStr = Object.keys(allParams)
    .sort()
    .map(k => `${encodeURIComponent(k)}=${encodeURIComponent(allParams[k])}`)
    .join("&");

  const sigBase = [
    method.toUpperCase(),
    encodeURIComponent(url),
    encodeURIComponent(paramStr),
  ].join("&");

  const sigKey = `${encodeURIComponent(API_SECRET)}&${encodeURIComponent(ACCESS_SECRET)}`;
  const signature = crypto.createHmac("sha1", sigKey).update(sigBase).digest("base64");

  const headerParts = { ...oauthParams, oauth_signature: signature };
  const header = "OAuth " + Object.keys(headerParts)
    .sort()
    .map(k => `${encodeURIComponent(k)}="${encodeURIComponent(headerParts[k])}"`)
    .join(", ");

  return header;
}

// ---------------------------------------------------------------------------
// Twitter API helpers
// ---------------------------------------------------------------------------
async function twitterGet(endpoint, params = {}) {
  if (!BEARER_TOKEN) {
    throw new Error("TWITTER_BEARER_TOKEN env var not set");
  }
  const url = new URL(`${TWITTER_API_V2}/${endpoint}`);
  for (const [k, v] of Object.entries(params)) {
    url.searchParams.set(k, String(v));
  }
  const res = await fetch(url.toString(), {
    headers: { Authorization: `Bearer ${BEARER_TOKEN}` },
  });
  const data = await res.json();
  if (data.errors) throw new Error(`Twitter API error: ${data.errors[0]?.message}`);
  return data;
}

// ---------------------------------------------------------------------------
// Tool implementations
// ---------------------------------------------------------------------------

/**
 * TOOL 1: post_tweet
 * Writes tweet draft to /Pending_Approval — NEVER posts directly.
 */
async function toolPostTweet({ text, thread, reply_to_tweet_id, scheduled_time, tags }) {
  // Validate tweet length
  const tweets = thread && thread.length > 0 ? thread : [{ text }];
  for (const t of tweets) {
    if (!t.text || t.text.trim().length === 0) throw new Error("Tweet text cannot be empty");
    if (t.text.length > 280) throw new Error(`Tweet too long: ${t.text.length} chars (max 280)`);
  }

  const payload = {
    platform:        "twitter",
    is_thread:       tweets.length > 1,
    tweet_count:     tweets.length,
    tweets:          tweets.map((t, i) => ({
      position:     i + 1,
      text:         t.text.trim(),
      char_count:   t.text.trim().length,
    })),
    reply_to_tweet_id: reply_to_tweet_id || null,
    scheduled_time:    scheduled_time || null,
    tags:              tags || [],
    // What approval_handler should POST to v2/tweets
    api_payload: tweets.length === 1
      ? {
          text: tweets[0].text.trim(),
          ...(reply_to_tweet_id ? { reply: { in_reply_to_tweet_id: reply_to_tweet_id } } : {}),
        }
      : tweets.map(t => ({ text: t.text.trim() })), // thread: post sequentially
  };

  const file = writeApprovalDraft("tweet", payload);
  auditLog({
    action:    "tweet_queued",
    is_thread: tweets.length > 1,
    count:     tweets.length,
    chars:     tweets[0].text.length,
  });

  return {
    status:        "pending_approval",
    message:       `Tweet draft saved (${tweets.length} tweet${tweets.length > 1 ? " thread" : ""}). Awaiting approval.`,
    approval_file: file,
    preview: tweets.map((t, i) => ({
      tweet: i + 1,
      text:  t.text.slice(0, 80) + (t.text.length > 80 ? "..." : ""),
      chars: t.text.length,
    })),
    next_step: "Move the approval file to /Approved/social_media/ to publish.",
  };
}

/**
 * TOOL 2: get_mentions
 * Read recent @mentions — read-only, no approval needed.
 */
async function toolGetMentions({ max_results, since_hours }) {
  if (!BEARER_TOKEN) {
    return {
      status: "no_credentials",
      message: "TWITTER_BEARER_TOKEN not configured.",
      instructions: "Get tokens at https://developer.twitter.com/en/portal/dashboard",
    };
  }

  // Get own user id first
  const meData = await twitterGet("users/me", {
    "user.fields": "id,username,public_metrics",
  });
  const userId   = meData.data.id;
  const username = meData.data.username;
  const metrics  = meData.data.public_metrics || {};

  // Build start_time for since_hours
  const sinceHours = since_hours || 48;
  const startTime  = new Date(Date.now() - sinceHours * 60 * 60 * 1000).toISOString();

  const mentionsData = await twitterGet(`users/${userId}/mentions`, {
    max_results:        Math.min(max_results || 20, 100),
    start_time:         startTime,
    "tweet.fields":     "created_at,author_id,public_metrics,text",
    "expansions":       "author_id",
    "user.fields":      "username,name",
  });

  const userMap = {};
  for (const u of mentionsData.includes?.users || []) {
    userMap[u.id] = u;
  }

  const mentions = (mentionsData.data || []).map(t => ({
    id:         t.id,
    text:       t.text,
    created_at: t.created_at,
    from:       userMap[t.author_id]?.username || t.author_id,
    likes:      t.public_metrics?.like_count    || 0,
    replies:    t.public_metrics?.reply_count   || 0,
    retweets:   t.public_metrics?.retweet_count || 0,
  }));

  auditLog({ action: "get_mentions", count: mentions.length, since_hours: sinceHours });

  return {
    account:       `@${username}`,
    followers:     metrics.followers_count || 0,
    following:     metrics.following_count || 0,
    tweet_count:   metrics.tweet_count     || 0,
    period_hours:  sinceHours,
    mention_count: mentions.length,
    mentions,
  };
}

/**
 * TOOL 3: get_analytics
 * Read Twitter account analytics — read-only, no approval needed.
 */
async function toolGetAnalytics({ max_tweets }) {
  if (!BEARER_TOKEN) {
    return {
      status: "no_credentials",
      message: "TWITTER_BEARER_TOKEN not configured.",
      instructions: "Get tokens at https://developer.twitter.com/en/portal/dashboard",
    };
  }

  // Get own user + metrics
  const meData = await twitterGet("users/me", {
    "user.fields": "id,username,name,description,public_metrics,created_at",
  });
  const userId  = meData.data.id;
  const metrics = meData.data.public_metrics || {};

  // Recent tweets with engagement metrics
  const tweetsData = await twitterGet(`users/${userId}/tweets`, {
    max_results:    Math.min(max_tweets || 10, 100),
    "tweet.fields": "created_at,public_metrics,text",
  });

  const tweets = (tweetsData.data || []).map(t => ({
    id:         t.id,
    text:       t.text.slice(0, 80) + (t.text.length > 80 ? "..." : ""),
    created_at: t.created_at,
    likes:      t.public_metrics?.like_count      || 0,
    retweets:   t.public_metrics?.retweet_count   || 0,
    replies:    t.public_metrics?.reply_count     || 0,
    impressions: t.public_metrics?.impression_count || 0,
    bookmarks:  t.public_metrics?.bookmark_count  || 0,
  }));

  // Aggregate stats
  const totalImpressions = tweets.reduce((s, t) => s + t.impressions, 0);
  const totalEngagements = tweets.reduce((s, t) => s + t.likes + t.retweets + t.replies, 0);
  const avgEngRate = totalImpressions > 0
    ? Number(((totalEngagements / totalImpressions) * 100).toFixed(2))
    : 0;

  const topTweet = tweets.reduce(
    (best, t) => (t.impressions > (best?.impressions || 0) ? t : best),
    null
  );

  auditLog({ action: "get_twitter_analytics", tweets_analysed: tweets.length });

  return {
    account: {
      username:   meData.data.username,
      name:       meData.data.name,
      followers:  metrics.followers_count || 0,
      following:  metrics.following_count || 0,
      total_tweets: metrics.tweet_count   || 0,
    },
    recent_tweets_analysed: tweets.length,
    aggregate: {
      total_impressions:  totalImpressions,
      total_engagements:  totalEngagements,
      avg_engagement_rate_pct: avgEngRate,
    },
    top_tweet:  topTweet,
    tweets,
    as_of: new Date().toISOString(),
  };
}

// ---------------------------------------------------------------------------
// MCP Server
// ---------------------------------------------------------------------------
const server = new McpServer({
  name:    "twitter-x",
  version: "1.0.0",
});

// ── TOOL 1 ──────────────────────────────────────────────────────────────────
server.tool(
  "post_tweet",
  "Draft a tweet or tweet thread. REQUIRES HUMAN APPROVAL — saves to /Pending_Approval/social_media/. Never posts directly.",
  {
    text: z.string().min(1).max(280).describe("Tweet text (max 280 chars). For threads, use the 'thread' field instead."),
    thread: z.array(z.object({
      text: z.string().min(1).max(280).describe("Individual tweet in thread (max 280 chars each)."),
    })).optional().describe("For threads: array of tweet objects. Overrides 'text' if provided."),
    reply_to_tweet_id: z.string().optional().describe("Tweet ID to reply to."),
    scheduled_time: z.string().optional().describe("ISO 8601 schedule time. Leave empty for immediate publish on approval."),
    tags: z.array(z.string()).optional().describe("Internal content tags (not posted)."),
  },
  async (args) => {
    try {
      log(`post_tweet: ${args.text?.slice(0, 50) || "(thread)"}...`);
      const result = await toolPostTweet(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`post_tweet: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ── TOOL 2 ──────────────────────────────────────────────────────────────────
server.tool(
  "get_mentions",
  "Get recent Twitter @mentions summary. Read-only, no approval needed.",
  {
    max_results:  z.number().min(1).max(100).optional().default(20).describe("Max mentions to return (default 20)."),
    since_hours:  z.number().min(1).max(168).optional().default(48).describe("Look back N hours (default 48, max 168 = 7 days)."),
  },
  async (args) => {
    try {
      log(`get_mentions: last ${args.since_hours}h`);
      const result = await toolGetMentions(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`get_mentions: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ── TOOL 3 ──────────────────────────────────────────────────────────────────
server.tool(
  "get_analytics",
  "Get Twitter/X account analytics — followers, engagement rate, top tweets. Read-only, no approval needed.",
  {
    max_tweets: z.number().min(1).max(100).optional().default(10).describe("Number of recent tweets to analyse (default 10)."),
  },
  async (args) => {
    try {
      log(`get_analytics: max_tweets=${args.max_tweets}`);
      const result = await toolGetAnalytics(args);
      return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
    } catch (e) {
      err(`get_analytics: ${e.message}`);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }
);

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------
log("Starting Twitter/X MCP server...");
log(`Bearer token: ${BEARER_TOKEN ? "configured" : "NOT SET"}`);
log(`OAuth 1.0a:   ${API_KEY && ACCESS_TOKEN ? "configured" : "NOT SET"}`);
log(`Approval dir: ${APPROVAL_DIR}`);

const transport = new StdioServerTransport();
await server.connect(transport);
log("Twitter/X MCP server ready.");
