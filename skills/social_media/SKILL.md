# Social Media MCP Skill

AI Employee can draft and schedule posts for Facebook, Instagram, and Twitter/X.
**All posts require human approval before publishing.**

---

## MCP Servers

| Server | MCP Name | Tools |
|--------|----------|-------|
| `Social_Media/facebook_instagram_mcp/` | `facebook-instagram` | post_to_facebook, post_to_instagram, get_fb_insights, get_ig_insights |
| `Social_Media/twitter_mcp/` | `twitter-x` | post_tweet, get_mentions, get_analytics |

---

## Tools Reference

### Facebook

#### `post_to_facebook` — REQUIRES APPROVAL
```
post_to_facebook(
  message        = "Exciting news! We just launched our AI Employee..."
  link           = "https://example.com/blog"       # optional
  image_url      = "https://example.com/image.jpg"  # optional
  scheduled_time = "2026-03-10T14:00:00Z"           # optional
  tags           = ["launch", "AI"]                 # internal only
)
```
**Approval file:** `Pending_Approval/social_media/APPROVAL_*_facebook_post_*.json`

---

#### `get_fb_insights` — Read Only
```
get_fb_insights(
  period  = "week"    # day | week | month | days_28
  metrics = []        # leave empty for defaults
)
```
Default metrics: page_views_total, page_fans, page_impressions, page_engaged_users, page_post_engagements

---

### Instagram

#### `post_to_instagram` — REQUIRES APPROVAL
```
post_to_instagram(
  caption        = "Behind the scenes at Gold Tier AI HQ 🚀"
  image_url      = "https://example.com/photo.jpg"
  post_type      = "IMAGE"    # IMAGE | REELS | CAROUSEL
  hashtags       = ["AI", "productivity", "automation"]
  scheduled_time = "2026-03-10T14:00:00Z"
)
```
**Rules:**
- Caption max 2200 characters
- `image_url` required for IMAGE posts
- `video_url` required for REELS
- Hashtags added automatically at end of caption

---

#### `get_ig_insights` — Read Only
```
get_ig_insights(
  period = "week"
)
```
Returns: impressions, reach, profile_views, follower_count, accounts_engaged

---

### Twitter/X

#### `post_tweet` — REQUIRES APPROVAL
```
# Single tweet
post_tweet(
  text = "Just shipped a new feature for our AI Employee system. Thread below 🧵"
  tags = ["product"]
)

# Thread
post_tweet(
  thread = [
    { text: "1/ We just built a full autonomous AI Employee..." },
    { text: "2/ It handles emails, invoices, LinkedIn posts..." },
    { text: "3/ All with human approval at every step. HITL = trust." }
  ]
)

# Reply
post_tweet(
  text              = "Great question! Here's how we handle it..."
  reply_to_tweet_id = "1234567890"
)
```
**Rules:**
- Max 280 chars per tweet
- Threads: each tweet individually max 280 chars
- Scheduled time in ISO 8601 format

---

#### `get_mentions` — Read Only
```
get_mentions(
  max_results = 20
  since_hours = 48   # look back 48 hours
)
```

---

#### `get_analytics` — Read Only
```
get_analytics(max_tweets = 10)
```
Returns: followers, following, engagement rate, top tweet, per-tweet metrics

---

## Approval Workflow

```
AI drafts post
      │
      ▼
/Pending_Approval/social_media/APPROVAL_*.json
      │
      ▼
Human reviews draft JSON
      │
   ┌──┴──┐
  YES    NO
   │      │
   ▼      ▼
/Approved/ /Rejected/
   │
   ▼
approval_handler.py
calls API to publish
```

**Approval file location:** `AI_Employee_Vault/Pending_Approval/social_media/`

---

## Content Guidelines

### Facebook
- Ideal length: 40–80 words for organic reach
- Always include a question or CTA to drive comments
- Use links sparingly — Meta deprioritises link-heavy posts
- Best times: Tue–Thu 9am–3pm PKT

### Instagram
- Caption front-load the hook in first 2 lines (preview cut-off)
- 5–15 hashtags (niche > broad)
- Reels get 3× more reach than static images
- Best times: Mon/Wed/Fri 6am–9am PKT

### Twitter/X
- Threads outperform single tweets — aim for 3–7 tweets
- First tweet must hook in under 60 chars
- Avoid link-only tweets — add context/opinion
- Reply to mentions within 4 hours
- Best times: Mon–Fri 8am–10am PKT

### Universal Rules
1. **No politics, religion, or divisive content**
2. **No unverified claims or statistics**
3. **No competitor bashing**
4. **Always review AI-generated copy for tone** — check it sounds human
5. **Hashtags: 0 on Facebook, 3–5 on Twitter, 5–15 on Instagram**

---

## Scheduling Rules

| Priority | Platform | Frequency |
|----------|----------|-----------|
| Daily | Twitter/X | 1–3 tweets/day |
| 3× week | Instagram | M/W/F |
| 2× week | Facebook | Tue/Thu |

**Never post the same content verbatim across platforms** — rephrase for each audience.

---

## Environment Variables Required

### Facebook/Instagram
```env
META_ACCESS_TOKEN=EAAxxxxx...        # Long-lived Page Access Token
META_PAGE_ID=123456789              # Facebook Page ID (numeric)
META_IG_ACCOUNT_ID=987654321       # Instagram Business Account ID
```

Get from: **Meta for Developers** → https://developers.facebook.com
Path: Apps → Your App → Graph API Explorer → Generate User Token → Exchange for Long-Lived Token

### Twitter/X
```env
TWITTER_BEARER_TOKEN=AAAAAxxxxx...
TWITTER_API_KEY=xxxxxxxx
TWITTER_API_SECRET=xxxxxxxx
TWITTER_ACCESS_TOKEN=xxxxxxxx-xxxxxxxx
TWITTER_ACCESS_SECRET=xxxxxxxx
```

Get from: **Twitter Developer Portal** → https://developer.twitter.com/en/portal/dashboard
Required access level: **Free** (read-only) or **Basic** (write = $100/mo) or **Pro** ($5000/mo)

---

## Audit Trail

Every tool call writes to `Logs/social_media_YYYY-MM-DD.jsonl`:
```jsonl
{"ts":"2026-03-05T14:00:00Z","action":"fb_post_queued","chars":150}
{"ts":"2026-03-05T14:01:00Z","action":"ig_post_queued","type":"IMAGE","hashtags":8}
{"ts":"2026-03-05T14:02:00Z","action":"tweet_queued","is_thread":true,"count":4}
```

---

## Files

| File | Purpose |
|------|---------|
| `Social_Media/facebook_instagram_mcp/index.js` | FB/IG MCP server |
| `Social_Media/twitter_mcp/index.js` | Twitter MCP server |
| `Social_Media/SOCIAL_MEDIA_CALENDAR.md` | Content calendar template |
| `skills/social_media/SKILL.md` | This documentation |
