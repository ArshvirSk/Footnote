> **DRAFT, needs legal review (I am not a lawyer).** Review marketing/endorsement disclosure requirements (such as FTC Endorsement Guides / EU DSA / target community rules) with legal counsel.

# AI Content & Third-Party Post Disclosure Policy — Footnote

**Last Updated:** `[YYYY-MM-DD]`

---

## 1. AI Disclosure for Generated Content (Articles, Briefs, Memos & Schemas)

1. **Human-in-the-Loop Gate**: Footnote enforces mandatory claim verification (`POST .../claims/{idx}/verify` with `source_used` or explicit human waiver) and human approval (`approvals`) before any AI-assisted draft can transition to `published`.
2. **Authorship Transparency**: Generated drafts track `author_kind` (`agent` vs `human`) in `content_versions` and display verifiable `source_used` citations alongside every statistical or factual claim.
3. **Recommended Published Disclosure**: Customers publishing AI-assisted guides, FAQs, or research summaries on their own site or hosted Feeds should verify all factual claims, benchmarks, and pricing directly against primary sources and display an editorial accuracy / AI-assistance note where appropriate for their industry (especially YMYL fields: finance, health, legal).

## 2. Mandatory Disclosure Rule for Third-Party Posts (Reddit, Quora, Hacker News & Forums)

Footnote's off-site module (`third_party.py` / **Off-Site** queue) drafts suggested responses and talking points for human operators—it **never** auto-posts to Reddit, Quora, Hacker News, or external forums.

Whenever an operator or customer publishes a response on a third-party platform using Footnote drafts, the following rules are **mandatory**:

1. **Explicit Affiliation Disclosure**: Clearly disclose your relationship with the brand or client in the post body (e.g., *"Full disclosure: I work with `[Client Name]`..."* or *"Disclosure: we advise `[Client Name]`..."*). Never pose as an unaffiliated customer or independent reviewer.
2. **Human Review & Factual Accuracy**: Edit the draft in your own voice, verify every claim or benchmark you include, and remove unverified assertions.
3. **Platform Rules Compliance**: Follow each community's self-promotion, disclosure, and link policies (`r/...` subreddit rules, Quora sponsorship/affiliation guidelines, Hacker News Show HN / commercial guidelines).
4. **No Automated Astroturfing**: Automated bots, sockpuppet accounts, vote manipulation, or bulk unsolicited posting are strictly prohibited under our [Acceptable Use Policy](ACCEPTABLE_USE.md).
