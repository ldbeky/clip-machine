# CAMPAIGN BRIEF: Frida / Chelsea Hirschhorn (Clipping Culture)

**Rate:** $2.50 per 1,000 views · **Pool:** ~$2,428 left of $7,000 · **Platform:** TikTok only

These rules override every general best practice in `clips/CAPTIONS.md`. A rejected clip
earns nothing no matter how well optimised it is. Compliance first, optimisation inside it.

---

## HARD GATES (violate one and the clip is rejected or the account is banned)

| Gate | Rule |
|---|---|
| **Source** | ONLY the three approved links below. Anything else is rejected immediately. |
| **Caption** | Must identify Chelsea Hirschhorn as **CEO and Founder of Frida** AND tag **@fridamom**. |
| **Platform** | TikTok. |
| **Length** | Minimum 10 seconds. |
| **Language** | English only. |
| **Audience** | The posting page must be **50%+ USA and/or UK**. |
| **Engagement** | Minimum **0.20%** engagement rate (1,000 views needs at least 2 likes). |
| **Likes** | Must be **visible**. Hidden likes = automatic rejection. |
| **Live time** | Post stays up **30 days minimum**. Early deletion can mean a ban. |
| **FTC** | Post must be FTC compliant (this is paid promotion). |

### Approved sources (the only footage allowed)
1. CNBC Podcast: `https://www.youtube.com/watch?v=pUL3VKiyVm4`
2. Goop Podcast: `https://www.youtube.com/watch?v=6PBPIEKvofQ`
3. Today Show: `https://www.youtube.com/watch?v=HrX9O6QdXVE`

### Instant bans
- Paid boosting or TikTok Promote of any kind = **permanent ban from Clipping Culture**
- Posting the same video across multiple accounts (spam posting). **Fresh content per page.**
- Story boosting (story views do not count and get you banned)
- Bait posting (random viral content farmed for views)
- Hidden likes · deleting before 30 days

---

## WHAT THEY WANT CUT

> "Focus on high-tension moments, thought-provoking statements, and conversation-driving
> topics. Prioritize clips that will spark comments and engagement, not general brand
> storytelling."

This is the gate we already have. Map it directly:
- **high-tension / thought-provoking** = the `viral02` S and H levers
- **conversation-driving** = the question CTA (+26.19% comments, measured)
- **not brand storytelling** = kill any candidate that is a product explainer

Reject any moment that is Frida marketing copy in her mouth. They want the CEO saying
something people argue about.

---

## CAPTION SPEC FOR THIS CAMPAIGN

Their own examples are short, punchy, emoji-forward:

> "Chelsea Hirschhorn, CEO and Founder of Frida, said what she said 👀 @fridamom"
> "The CEO and Founder of Frida, Chelsea Hirschhorn, is not holding back 🚨 @fridamom"
> "This is why Chelsea Hirschhorn built Frida 👏 @fridamom"

**What changes from our house spec:**

| Our default | This campaign | Why |
|---|---|---|
| 150 to 300 characters | **Short and punchy**, roughly 60 to 140 | Client instruction |
| No emoji | **Emoji allowed and expected** | Their audience is parenting/consumer, not VC. Our no-emoji rule was written for the business vertical |
| VC hashtags (#venturecapital etc.) | **Parenting / founder / women-in-business tags** | Frida is postpartum and baby care. The old set would seed entirely the wrong audience |
| Guest + show attribution | **Chelsea Hirschhorn, CEO and Founder of Frida, + @fridamom** | Required, not optional |

**What carries over (still true and still measured):**
- Exactly one CTA and it is a **question** (+26.19% comments, and the client explicitly wants comments)
- **Never** ask for likes (reduces interactions 60%)
- Claim complete inside the first ~90 characters
- 3 hashtags maximum, niche over broad
- No line breaks (TikTok strips them)

**Template**
```
[Punchy claim or reaction line] Chelsea Hirschhorn, CEO and Founder of Frida, [verb]. @fridamom [question]?
#tag #tag #tag
```

**FTC:** treat this as paid promotion. Add a disclosure (`#ad` is the standard short form)
unless Clipping Culture instructs otherwise. Ask them, do not ask the client.

---

## ON-SCREEN TEXT

Optional, but if used it **must be relevant to the clip**. Our hook headline layer already
qualifies and is auto-fitted inside the safe box. Their examples:

> "She said what no one else would say..." · "Would you agree with this?"

No logos required or wanted. Legible fonts, aesthetic is fine.

---

## EDITING

Background music **is allowed**, on one condition: Chelsea's voice must stay clearly audible
and must not be drowned out.

Our mix already satisfies this by measurement: the bed is calibrated to sit **19 dB under
the speech**, ducked under her voice, and the whole clip masters to -14 LUFS. No change needed.

Other pipeline settings that already comply: 1080x1920, minimum length far above the 10s
floor (our clips run 30 to 45s), burned captions, verified face coverage, no watermark.

---

## THE ONE BLOCKER TO CHECK BEFORE ANY WORK

> **"Your page must have 50%+ USA and/or UK audiences."**

This is the single requirement most likely to disqualify the account, and it is checked
against the page's real analytics, not the content's language. An account based in Egypt
will usually skew MENA.

**Check first:** TikTok → Profile → Analytics → Viewers → Territories. If USA + UK is under
50%, clips can be perfect and still be rejected. Options if it fails:
1. Post from a page that already has a US/UK majority
2. Ask Clipping Culture directly whether a new page with no history qualifies (they manage
   the campaign; do not contact Frida)
3. Take the campaign with the biggest headroom and no territory gate instead

Confirm this before cutting fifteen clips.

---

## PIPELINE CHANGES TO MAKE WHEN WE RUN IT

1. Download the three approved sources with `yt-dlp` into `input/frida/`, keep them separate
   so no other footage can leak into a render.
2. Run the normal chain: transcribe → detect → **gate** → face-aware segments → captions →
   music bed → render → verify.
3. Tune the detection prompt toward tension, opinion and disagreement, away from product talk.
4. Swap the caption generator to this campaign's template and hashtag set.
5. One clip per page. No reposting the same file to a second account.
