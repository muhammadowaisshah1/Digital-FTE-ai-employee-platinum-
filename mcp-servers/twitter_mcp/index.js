/**
 * twitter_mcp/index.js
 * ====================
 * MCP server exposing Twitter/X tools to Claude Code:
 *   - post_tweet          : post a tweet
 *   - get_twitter_summary : get recent tweets summary (likes, retweets, impressions)
 *
 * Environment variables (set in Claude Code mcp config):
 *   TWITTER_API_KEY              Twitter API key (consumer key)
 *   TWITTER_API_SECRET           Twitter API secret (consumer secret)
 *   TWITTER_ACCESS_TOKEN         OAuth 1.0a access token
 *   TWITTER_ACCESS_TOKEN_SECRET  OAuth 1.0a access token secret
 *   TWITTER_BEARER_TOKEN         Bearer token for v2 read endpoints
 *   DRY_RUN                      Set to "true" to log actions without calling API
 *
 * Auth: OAuth 1.0a HMAC-SHA1 signing implemented from scratch (no twitter library).
 * Transport: stdio (Claude Code spawns this process)
 */

import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import crypto from "crypto";
import https from "https";

// ---------------------------------------------------------------------------
// Logging — write to stderr so it doesn't pollute the stdio MCP channel
// ---------------------------------------------------------------------------
const log  = (...args) => process.stderr.write(`[twitter-mcp] ${args.join(" ")}\n`);
const warn = (...args) => process.stderr.write(`[twitter-mcp WARN] ${args.join(" ")}\n`);
const err  = (...args) => process.stderr.write(`[twitter-mcp ERROR] ${args.join(" ")}\n`);

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------
function getConfig() {
  const apiKey = process.env.TWITTER_API_KEY;
  const apiSecret = process.env.TWITTER_API_SECRET;
  const accessToken = process.env.TWITTER_ACCESS_TOKEN;
  const accessTokenSecret = process.env.TWITTER_ACCESS_TOKEN_SECRET;
  const bearerToken = process.env.TWITTER_BEARER_TOKEN;
  const dryRun = (process.env.DRY_RUN || "").toLowerCase() === "true";

  if (!apiKey) throw new Error("TWITTER_API_KEY env var is not set.");
  if (!apiSecret) throw new Error("TWITTER_API_SECRET env var is not set.");
  if (!accessToken) throw new Error("TWITTER_ACCESS_TOKEN env var is not set.");
  if (!accessTokenSecret) throw new Error("TWITTER_ACCESS_TOKEN_SECRET env var is not set.");

  return { apiKey, apiSecret, accessToken, accessTokenSecret, bearerToken, dryRun };
}

// ---------------------------------------------------------------------------
// OAuth 1.0a HMAC-SHA1 signing (from scratch)
// ---------------------------------------------------------------------------

/**
 * Percent-encode a string per RFC 3986 (required by OAuth 1.0a).
 */
function percentEncode(str) {
  return encodeURIComponent(str)
    .replace(/!/g, "%21")
    .replace(/\*/g, "%2A")
    .replace(/'/g, "%27")
    .replace(/\(/g, "%28")
    .replace(/\)/g, "%29");
}

/**
 * Generate a random nonce string.
 */
function generateNonce() {
  return crypto.randomBytes(16).toString("hex");
}

/**
 * Build the OAuth 1.0a Authorization header value.
 *
 * @param {string} method   - HTTP method (GET, POST, etc.)
 * @param {string} url      - Full request URL (without query params that are OAuth-specific)
 * @param {object} params   - All query/body params to include in the signature base
 * @param {object} config   - { apiKey, apiSecret, accessToken, accessTokenSecret }
 * @returns {string} The Authorization header value
 */
function buildOAuthHeader(method, url, params, config) {
  const { apiKey, apiSecret, accessToken, accessTokenSecret } = config;

  const oauthParams = {
    oauth_consumer_key: apiKey,
    oauth_nonce: generateNonce(),
    oauth_signature_method: "HMAC-SHA1",
    oauth_timestamp: Math.floor(Date.now() / 1000).toString(),
    oauth_token: accessToken,
    oauth_version: "1.0",
  };

  // Combine all params (OAuth + request params) for signature base string
  const allParams = { ...oauthParams, ...params };

  // Sort parameters alphabetically by key, then by value
  const sortedKeys = Object.keys(allParams).sort();
  const paramString = sortedKeys
    .map((key) => `${percentEncode(key)}=${percentEncode(allParams[key])}`)
    .join("&");

  // Build signature base string
  const signatureBase = [
    method.toUpperCase(),
    percentEncode(url),
    percentEncode(paramString),
  ].join("&");

  // Build signing key
  const signingKey = `${percentEncode(apiSecret)}&${percentEncode(accessTokenSecret)}`;

  // Generate HMAC-SHA1 signature
  const signature = crypto
    .createHmac("sha1", signingKey)
    .update(signatureBase)
    .digest("base64");

  oauthParams.oauth_signature = signature;

  // Build Authorization header
  const authHeader =
    "OAuth " +
    Object.keys(oauthParams)
      .sort()
      .map((key) => `${percentEncode(key)}="${percentEncode(oauthParams[key])}"`)
      .join(", ");

  return authHeader;
}

// ---------------------------------------------------------------------------
// HTTP helpers
// ---------------------------------------------------------------------------

/**
 * Make an OAuth 1.0a signed request to the Twitter API v2.
 * Used for write endpoints (POST tweets, etc.).
 */
function twitterOAuthRequest(method, urlStr, body = null) {
  return new Promise((resolve, reject) => {
    const config = getConfig();
    const url = new URL(urlStr);

    // For POST with JSON body, params for signature base is empty
    // (Twitter v2 JSON body params are NOT included in OAuth signature)
    const signatureParams = {};

    // If there are query params, include them in the signature
    for (const [key, value] of url.searchParams.entries()) {
      signatureParams[key] = value;
    }

    const baseUrl = `${url.protocol}//${url.host}${url.pathname}`;
    const authHeader = buildOAuthHeader(method, baseUrl, signatureParams, config);

    const options = {
      hostname: url.hostname,
      path: url.pathname + url.search,
      method: method.toUpperCase(),
      headers: {
        Authorization: authHeader,
        "User-Agent": "twitter-mcp-server/1.0",
      },
    };

    let postData = null;
    if (body) {
      postData = JSON.stringify(body);
      options.headers["Content-Type"] = "application/json";
      options.headers["Content-Length"] = Buffer.byteLength(postData);
    }

    const req = https.request(options, (res) => {
      let data = "";
      res.on("data", (chunk) => { data += chunk; });
      res.on("end", () => {
        try {
          const parsed = JSON.parse(data);
          if (res.statusCode >= 400) {
            const errMsg = parsed.detail || parsed.title || JSON.stringify(parsed.errors || parsed);
            reject(new Error(`Twitter API error (${res.statusCode}): ${errMsg}`));
          } else {
            resolve(parsed);
          }
        } catch (e) {
          reject(new Error(`Failed to parse Twitter API response (${res.statusCode}): ${data.substring(0, 200)}`));
        }
      });
    });

    req.on("error", (e) => reject(new Error(`Network error: ${e.message}`)));
    if (postData) req.write(postData);
    req.end();
  });
}

/**
 * Make a Bearer token authenticated request (for read endpoints).
 */
function twitterBearerRequest(method, urlStr) {
  return new Promise((resolve, reject) => {
    const config = getConfig();

    if (!config.bearerToken) {
      reject(new Error("TWITTER_BEARER_TOKEN env var is not set (required for read endpoints)."));
      return;
    }

    const url = new URL(urlStr);

    const options = {
      hostname: url.hostname,
      path: url.pathname + url.search,
      method: method.toUpperCase(),
      headers: {
        Authorization: `Bearer ${config.bearerToken}`,
        "User-Agent": "twitter-mcp-server/1.0",
      },
    };

    const req = https.request(options, (res) => {
      let data = "";
      res.on("data", (chunk) => { data += chunk; });
      res.on("end", () => {
        try {
          const parsed = JSON.parse(data);
          if (res.statusCode >= 400) {
            const errMsg = parsed.detail || parsed.title || JSON.stringify(parsed.errors || parsed);
            reject(new Error(`Twitter API error (${res.statusCode}): ${errMsg}`));
          } else {
            resolve(parsed);
          }
        } catch (e) {
          reject(new Error(`Failed to parse Twitter API response (${res.statusCode}): ${data.substring(0, 200)}`));
        }
      });
    });

    req.on("error", (e) => reject(new Error(`Network error: ${e.message}`)));
    req.end();
  });
}

// ---------------------------------------------------------------------------
// Tool result helpers
// ---------------------------------------------------------------------------
function textResult(text) {
  return { content: [{ type: "text", text }] };
}
function jsonResult(obj) {
  return textResult(JSON.stringify(obj, null, 2));
}
function errorResult(message) {
  return {
    content: [{ type: "text", text: `Error: ${message}` }],
    isError: true,
  };
}

// ---------------------------------------------------------------------------
// MCP server setup
// ---------------------------------------------------------------------------

const server = new McpServer({
  name: "twitter-mcp-server",
  version: "1.0.0",
});

// ---------------------------------------------------------------------------
// Tool: post_tweet
// ---------------------------------------------------------------------------
server.registerTool(
  "post_tweet",
  {
    title: "Post Tweet",
    description:
      "Post a tweet to Twitter/X. Returns the tweet ID and text. " +
      "Tweets are limited to 280 characters.",
    inputSchema: z.object({
      text: z
        .string()
        .max(280)
        .describe("The text content of the tweet (max 280 characters)"),
      reply_to_tweet_id: z
        .string()
        .optional()
        .describe("Optional tweet ID to reply to"),
    }),
  },
  async ({ text, reply_to_tweet_id }) => {
    log(`post_tweet -> text="${text.substring(0, 50)}..." reply_to=${reply_to_tweet_id || "none"}`);
    try {
      const config = getConfig();

      if (config.dryRun) {
        const dryResult = {
          dry_run: true,
          action: "post_tweet",
          text,
          reply_to_tweet_id: reply_to_tweet_id || null,
          char_count: text.length,
        };
        log("DRY_RUN: Skipping actual API call.");
        return jsonResult(dryResult);
      }

      const body = { text };
      if (reply_to_tweet_id) {
        body.reply = { in_reply_to_tweet_id: reply_to_tweet_id };
      }

      const result = await twitterOAuthRequest(
        "POST",
        "https://api.twitter.com/2/tweets",
        body
      );

      const response = {
        success: true,
        tweet_id: result.data?.id,
        text: result.data?.text,
      };
      log(`post_tweet OK — tweet_id=${response.tweet_id}`);
      return jsonResult(response);
    } catch (e) {
      err(`post_tweet failed: ${e.message}`);
      return errorResult(`Failed to post tweet: ${e.message}`);
    }
  }
);

// ---------------------------------------------------------------------------
// Tool: get_twitter_summary
// ---------------------------------------------------------------------------
server.registerTool(
  "get_twitter_summary",
  {
    title: "Get Twitter Summary",
    description:
      "Get a summary of recent tweets from the authenticated user including " +
      "engagement metrics (likes, retweets, reply count, impression count). " +
      "Uses the Bearer token for read access.",
    inputSchema: z.object({
      max_results: z
        .number()
        .int()
        .min(5)
        .max(100)
        .optional()
        .default(10)
        .describe("Number of recent tweets to retrieve (5-100, default 10)"),
    }),
  },
  async ({ max_results = 10 }) => {
    log(`get_twitter_summary -> max_results=${max_results}`);
    try {
      const config = getConfig();

      if (config.dryRun) {
        const dryResult = {
          dry_run: true,
          action: "get_twitter_summary",
          max_results,
          note: "Would fetch recent tweets with engagement metrics.",
        };
        log("DRY_RUN: Skipping actual API call.");
        return jsonResult(dryResult);
      }

      // Step 1: Get authenticated user ID using OAuth 1.0a
      const me = await twitterOAuthRequest("GET", "https://api.twitter.com/2/users/me");
      const userId = me.data?.id;

      if (!userId) {
        return errorResult("Could not retrieve authenticated user ID.");
      }

      log(`Authenticated as user: ${me.data.username} (${userId})`);

      // Step 2: Fetch recent tweets with metrics
      const tweetsUrl = new URL(`https://api.twitter.com/2/users/${userId}/tweets`);
      tweetsUrl.searchParams.set("max_results", String(max_results));
      tweetsUrl.searchParams.set("tweet.fields", "created_at,public_metrics,text");

      const tweetsData = await twitterBearerRequest("GET", tweetsUrl.toString());

      const tweets = (tweetsData.data || []).map((tweet) => ({
        id: tweet.id,
        text: (tweet.text || "").substring(0, 200),
        created_at: tweet.created_at,
        likes: tweet.public_metrics?.like_count ?? 0,
        retweets: tweet.public_metrics?.retweet_count ?? 0,
        replies: tweet.public_metrics?.reply_count ?? 0,
        impressions: tweet.public_metrics?.impression_count ?? 0,
        quotes: tweet.public_metrics?.quote_count ?? 0,
      }));

      const totalLikes = tweets.reduce((s, t) => s + t.likes, 0);
      const totalRetweets = tweets.reduce((s, t) => s + t.retweets, 0);
      const totalImpressions = tweets.reduce((s, t) => s + t.impressions, 0);
      const totalReplies = tweets.reduce((s, t) => s + t.replies, 0);

      const result = {
        user: me.data.username,
        tweets_retrieved: tweets.length,
        totals: {
          likes: totalLikes,
          retweets: totalRetweets,
          replies: totalReplies,
          impressions: totalImpressions,
        },
        tweets,
      };

      log(`get_twitter_summary OK — ${tweets.length} tweets retrieved`);
      return jsonResult(result);
    } catch (e) {
      err(`get_twitter_summary failed: ${e.message}`);
      return errorResult(`Failed to get Twitter summary: ${e.message}`);
    }
  }
);

// ---------------------------------------------------------------------------
// Start server
// ---------------------------------------------------------------------------
async function main() {
  log("Starting Twitter MCP server...");

  const transport = new StdioServerTransport();
  await server.connect(transport);

  log("Twitter MCP server connected via stdio. Waiting for requests.");
}

main().catch((e) => {
  err(`Fatal startup error: ${e.message}`);
  process.exit(1);
});
