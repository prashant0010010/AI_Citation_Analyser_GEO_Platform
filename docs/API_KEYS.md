# API keys and credentials

Add each value as a Streamlit secret (dashboard) and, if you use n8n, as an environment variable on the API service. Never commit them.

| Secret name | What it is | Needed for | Where to get it |
|---|---|---|---|
| `APP_PASSWORD` | A password you invent | Locking the dashboard | You choose it |
| `DATABASE_URL` | PostgreSQL connection string | Saving history | Supabase or Neon |
| `OPENAI_API_KEY` | OpenAI API key | Collecting ChatGPT-family answers through the Responses API | platform.openai.com, API keys (needs billing) |
| `GEMINI_API_KEY` | Google AI Studio key | Gemini answers with Google Search grounding | aistudio.google.com |
| `ANTHROPIC_API_KEY` | Anthropic API key | Claude answers with web search | console.anthropic.com (web search must be enabled for your organisation) |
| `PERPLEXITY_API_KEY` | Perplexity API key | Sonar answers, always with sources | perplexity.ai, API settings (needs credits) |
| `TAVILY_API_KEY` | Tavily key | Search source discovery | tavily.com |
| `BRAVE_API_KEY` | Brave Search API key | Search source discovery | brave.com/search/api |
| `GOOGLE_CSE_API_KEY` and `GOOGLE_CSE_ID` | Programmable Search | Search source discovery (alternative) | Google Cloud and programmablesearchengine.google.com |
| `GEO_API_KEY` | A random string of 16 or more characters that **you invent** | Protecting the API used by n8n (set on the API service) | Make one up |
| `PUBLIC_API_URL` | URL of your API service | Dashboard connection test | Render or Railway |

You need **at least one provider key** to run monitoring. The original manual analyser needs none. Everything else is optional. Missing keys never break the app: the Settings page shows what is configured and a run reports clearly if you pick a provider without a key.

Models default to `gpt-4o-mini`, `gemini-2.5-flash`, `claude-haiku-4-5` and `sonar`. Override with `GEO_OPENAI_MODEL`, `GEO_GEMINI_MODEL`, `GEO_ANTHROPIC_MODEL` and `GEO_PERPLEXITY_MODEL` if a provider retires or renames a model. Prices and free tiers change, so check each provider before large runs. The monitoring page shows how many requests a run will send.

## What each collection mode means

| Provider | Method recorded | What it is |
|---|---|---|
| OpenAI | `openai_responses_web_search` or `..._no_search` | Responses API, web search tool optional. Citations are `url_citation` annotations |
| Gemini | `gemini_generate_content_grounded` or `..._no_search` | Grounding with Google Search. Links are Google redirects, the domain comes from the source title |
| Anthropic | `anthropic_messages_web_search` or `..._no_search` | Web search tool. Only citations attached to the answer text are stored |
| Perplexity | `perplexity_sonar_search` | Search always on. `search_results` become citations |

These API answers are **not identical** to what the consumer ChatGPT, Gemini, Claude or Perplexity apps show.
