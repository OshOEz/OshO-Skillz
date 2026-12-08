<!-- Modified for osho-geo: table taken from ayrank-skills/skills/ayrank-ai-crawler-check/SKILL.md (MIT, see NOTICE); "Checked by" column (AY Rank API) dropped, ChatGPT-User row added. -->
# AI bots

Blocking a training bot does not remove a site from that company's search answers. They are separate tokens.

| Token | Company | Used for |
|---|---|---|
| GPTBot | OpenAI | model training |
| OAI-SearchBot | OpenAI | ChatGPT search results |
| ChatGPT-User | OpenAI | page fetched when a ChatGPT user asks for it |
| ClaudeBot | Anthropic | model training |
| Claude-SearchBot | Anthropic | Claude search results |
| PerplexityBot | Perplexity | Perplexity search index |
| Google-Extended | Google | Gemini training and grounding. Not Google Search, not AI Overviews |

Google AI Overviews and AI Mode use Googlebot, so blocking Google-Extended does not take a site out of them.

`python3 scripts/aaron/robots.py <site> --check-ai-bots` checks every token above (list `AI_BOTS` in `robots.py`).
