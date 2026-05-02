/**
 * facebook_instagram_mcp/index.js
 * ================================
 * MCP server exposing Facebook and Instagram tools to Claude Code:
 *   - post_to_facebook      : post text/image to a Facebook page
 *   - post_to_instagram     : post image with caption to Instagram business account
 *   - get_facebook_summary  : get recent posts summary (likes, comments, shares)
 *   - get_instagram_summary : get recent posts summary (likes, comments)
 *
 * Environment variables (set in Claude Code mcp config):
 *   META_ACCESS_TOKEN              Meta Graph API access token (page token)
 *   META_PAGE_ID                   Facebook Page ID
 *   INSTAGRAM_BUSINESS_ACCOUNT_ID  Instagram Business Account ID
 *   DRY_RUN                        Set to "true" to log actions without calling API
 *
 * Transport: stdio (Claude Code spawns this process)
 */

import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import https from "https";

// ---------------------------------------------------------------------------
// Logging — write to stderr so it doesn't pollute the stdio MCP channel
// ---------------------------------------------------------------------------
const log  = (...args) => process.stderr.write(`[fb-ig-mcp] ${args.join(" ")}\n`);
const warn = (...args) => process.stderr.write(`[fb-ig-mcp WARN] ${args.join(" ")}\n`);
const err  = (...args) => process.stderr.write(`[fb-ig-mcp ERROR] ${args.join(" ")}\n`);

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------
const GRAPH_API_VERSION = "v19.0";
const GRAPH_API_BASE = "graph.facebook.com";

function getConfig() {
  const accessToken = process.env.META_ACCESS_TOKEN;
  const pageId = process.env.META_PAGE_ID;
  const igAccountId = process.env.INSTAGRAM_BUSINESS_ACCOUNT_ID;
  const dryRun = (process.env.DRY_RUN || "").toLowerCase() === "true";

  if (!accessToken) throw new Error("META_ACCESS_TOKEN env var is not set.");
  if (!pageId) throw new Error("META_PAGE_ID env var is not set.");

  return { accessToken, pageId, igAccountId, dryRun };
}

// ---------------------------------------------------------------------------
// HTTP helper for Meta Graph API
// ---------------------------------------------------------------------------
function graphRequest(method, path, params = {}, body = null) {
  return new Promise((resolve, reject) => {
    const url = new URL(`https://${GRAPH_API_BASE}/${GRAPH_API_VERSION}/${path}`);

    // Append query params
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null) {
        url.searchParams.set(key, String(value));
      }
    }

    const options = {
      hostname: url.hostname,
      path: url.pathname + url.search,
      method: method.toUpperCase(),
      headers: {},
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
          if (parsed.error) {
            reject(new Error(`Graph API error: ${parsed.error.message} (code ${parsed.error.code})`));
          } else {
            resolve(parsed);
          }
        } catch (e) {
          reject(new Error(`Failed to parse Graph API response: ${data.substring(0, 200)}`));
        }
      });
    });

    req.on("error", (e) => reject(new Error(`Network error: ${e.message}`)));
    if (postData) req.write(postData);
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
  name: "facebook-instagram-mcp-server",
  version: "1.0.0",
});

// ---------------------------------------------------------------------------
// Tool: post_to_facebook
// ---------------------------------------------------------------------------
server.registerTool(
  "post_to_facebook",
  {
    title: "Post to Facebook",
    description:
      "Post text and/or an image to a Facebook Page. " +
      "Provide a message, an image URL, or both. Returns the post ID.",
    inputSchema: z.object({
      message: z
        .string()
        .optional()
        .describe("Text content of the post"),
      image_url: z
        .string()
        .optional()
        .describe("Public URL of an image to attach to the post"),
    }),
  },
  async ({ message, image_url }) => {
    log(`post_to_facebook -> message="${(message || "").substring(0, 50)}..." image=${!!image_url}`);
    try {
      if (!message && !image_url) {
        return errorResult("At least one of 'message' or 'image_url' must be provided.");
      }

      const { accessToken, pageId, dryRun } = getConfig();

      if (dryRun) {
        const dryResult = {
          dry_run: true,
          action: "post_to_facebook",
          page_id: pageId,
          message: message || null,
          image_url: image_url || null,
        };
        log("DRY_RUN: Skipping actual API call.");
        return jsonResult(dryResult);
      }

      let result;
      if (image_url) {
        // Post as a photo with optional message
        result = await graphRequest("POST", `${pageId}/photos`, {
          access_token: accessToken,
          url: image_url,
          ...(message ? { message } : {}),
        });
      } else {
        // Text-only post
        result = await graphRequest("POST", `${pageId}/feed`, {
          access_token: accessToken,
          message,
        });
      }

      const response = {
        success: true,
        post_id: result.id || result.post_id,
        page_id: pageId,
      };
      log(`post_to_facebook OK — post_id=${response.post_id}`);
      return jsonResult(response);
    } catch (e) {
      err(`post_to_facebook failed: ${e.message}`);
      return errorResult(`Failed to post to Facebook: ${e.message}`);
    }
  }
);

// ---------------------------------------------------------------------------
// Tool: post_to_instagram
// ---------------------------------------------------------------------------
server.registerTool(
  "post_to_instagram",
  {
    title: "Post to Instagram",
    description:
      "Post an image with a caption to an Instagram Business account. " +
      "The image_url must be a publicly accessible URL. " +
      "Uses the two-step container creation flow (create media -> publish).",
    inputSchema: z.object({
      image_url: z
        .string()
        .describe("Public URL of the image to post"),
      caption: z
        .string()
        .optional()
        .describe("Caption text for the Instagram post"),
    }),
  },
  async ({ image_url, caption }) => {
    log(`post_to_instagram -> caption="${(caption || "").substring(0, 50)}..." image=${image_url.substring(0, 60)}`);
    try {
      const { accessToken, igAccountId, dryRun } = getConfig();

      if (!igAccountId) {
        return errorResult("INSTAGRAM_BUSINESS_ACCOUNT_ID env var is not set.");
      }

      if (dryRun) {
        const dryResult = {
          dry_run: true,
          action: "post_to_instagram",
          ig_account_id: igAccountId,
          image_url,
          caption: caption || null,
        };
        log("DRY_RUN: Skipping actual API call.");
        return jsonResult(dryResult);
      }

      // Step 1: Create media container
      const containerParams = {
        access_token: accessToken,
        image_url,
      };
      if (caption) containerParams.caption = caption;

      const container = await graphRequest(
        "POST",
        `${igAccountId}/media`,
        containerParams
      );

      if (!container.id) {
        return errorResult("Failed to create Instagram media container — no ID returned.");
      }

      log(`Instagram container created: ${container.id}`);

      // Step 2: Publish the container
      const publishResult = await graphRequest(
        "POST",
        `${igAccountId}/media_publish`,
        {
          access_token: accessToken,
          creation_id: container.id,
        }
      );

      const response = {
        success: true,
        media_id: publishResult.id,
        container_id: container.id,
        ig_account_id: igAccountId,
      };
      log(`post_to_instagram OK — media_id=${response.media_id}`);
      return jsonResult(response);
    } catch (e) {
      err(`post_to_instagram failed: ${e.message}`);
      return errorResult(`Failed to post to Instagram: ${e.message}`);
    }
  }
);

// ---------------------------------------------------------------------------
// Tool: get_facebook_summary
// ---------------------------------------------------------------------------
server.registerTool(
  "get_facebook_summary",
  {
    title: "Get Facebook Summary",
    description:
      "Get a summary of recent Facebook Page posts including engagement metrics " +
      "(likes/reactions, comments, shares). Returns the most recent posts with their stats.",
    inputSchema: z.object({
      limit: z
        .number()
        .int()
        .min(1)
        .max(100)
        .optional()
        .default(10)
        .describe("Number of recent posts to retrieve (1-100, default 10)"),
    }),
  },
  async ({ limit = 10 }) => {
    log(`get_facebook_summary -> limit=${limit}`);
    try {
      const { accessToken, pageId, dryRun } = getConfig();

      if (dryRun) {
        const dryResult = {
          dry_run: true,
          action: "get_facebook_summary",
          page_id: pageId,
          limit,
          note: "Would fetch recent posts with engagement metrics.",
        };
        log("DRY_RUN: Skipping actual API call.");
        return jsonResult(dryResult);
      }

      // Fetch posts with engagement sub-fields
      const data = await graphRequest("GET", `${pageId}/posts`, {
        access_token: accessToken,
        limit,
        fields: "id,message,created_time,likes.summary(true),comments.summary(true),shares",
      });

      const posts = (data.data || []).map((post) => ({
        id: post.id,
        message: (post.message || "").substring(0, 200),
        created_time: post.created_time,
        likes: post.likes?.summary?.total_count ?? 0,
        comments: post.comments?.summary?.total_count ?? 0,
        shares: post.shares?.count ?? 0,
      }));

      const totalLikes = posts.reduce((s, p) => s + p.likes, 0);
      const totalComments = posts.reduce((s, p) => s + p.comments, 0);
      const totalShares = posts.reduce((s, p) => s + p.shares, 0);

      const result = {
        page_id: pageId,
        posts_retrieved: posts.length,
        totals: {
          likes: totalLikes,
          comments: totalComments,
          shares: totalShares,
        },
        posts,
      };

      log(`get_facebook_summary OK — ${posts.length} posts retrieved`);
      return jsonResult(result);
    } catch (e) {
      err(`get_facebook_summary failed: ${e.message}`);
      return errorResult(`Failed to get Facebook summary: ${e.message}`);
    }
  }
);

// ---------------------------------------------------------------------------
// Tool: get_instagram_summary
// ---------------------------------------------------------------------------
server.registerTool(
  "get_instagram_summary",
  {
    title: "Get Instagram Summary",
    description:
      "Get a summary of recent Instagram posts including engagement metrics " +
      "(likes, comments). Returns the most recent media with their stats.",
    inputSchema: z.object({
      limit: z
        .number()
        .int()
        .min(1)
        .max(100)
        .optional()
        .default(10)
        .describe("Number of recent posts to retrieve (1-100, default 10)"),
    }),
  },
  async ({ limit = 10 }) => {
    log(`get_instagram_summary -> limit=${limit}`);
    try {
      const { accessToken, igAccountId, dryRun } = getConfig();

      if (!igAccountId) {
        return errorResult("INSTAGRAM_BUSINESS_ACCOUNT_ID env var is not set.");
      }

      if (dryRun) {
        const dryResult = {
          dry_run: true,
          action: "get_instagram_summary",
          ig_account_id: igAccountId,
          limit,
          note: "Would fetch recent media with engagement metrics.",
        };
        log("DRY_RUN: Skipping actual API call.");
        return jsonResult(dryResult);
      }

      // Fetch recent media with insights
      const data = await graphRequest("GET", `${igAccountId}/media`, {
        access_token: accessToken,
        limit,
        fields: "id,caption,timestamp,like_count,comments_count,media_type,permalink",
      });

      const posts = (data.data || []).map((media) => ({
        id: media.id,
        caption: (media.caption || "").substring(0, 200),
        timestamp: media.timestamp,
        media_type: media.media_type,
        permalink: media.permalink,
        likes: media.like_count ?? 0,
        comments: media.comments_count ?? 0,
      }));

      const totalLikes = posts.reduce((s, p) => s + p.likes, 0);
      const totalComments = posts.reduce((s, p) => s + p.comments, 0);

      const result = {
        ig_account_id: igAccountId,
        posts_retrieved: posts.length,
        totals: {
          likes: totalLikes,
          comments: totalComments,
        },
        posts,
      };

      log(`get_instagram_summary OK — ${posts.length} posts retrieved`);
      return jsonResult(result);
    } catch (e) {
      err(`get_instagram_summary failed: ${e.message}`);
      return errorResult(`Failed to get Instagram summary: ${e.message}`);
    }
  }
);

// ---------------------------------------------------------------------------
// Start server
// ---------------------------------------------------------------------------
async function main() {
  log("Starting Facebook/Instagram MCP server...");

  const transport = new StdioServerTransport();
  await server.connect(transport);

  log("Facebook/Instagram MCP server connected via stdio. Waiting for requests.");
}

main().catch((e) => {
  err(`Fatal startup error: ${e.message}`);
  process.exit(1);
});
