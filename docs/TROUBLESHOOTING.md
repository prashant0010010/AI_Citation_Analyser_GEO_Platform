# Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| The app shows "access is locked" | A key or hosted database is set but `APP_PASSWORD` is not. Add `APP_PASSWORD` to secrets and reboot |
| "The database is not available" | `DATABASE_URL` missing, wrong password or blocked. Re-copy the string. For Supabase use the Session pooler string. URL-encode special characters in the password |
| `could not translate host name` or timeout on Supabase | You used the direct (IPv6) connection string. Use the Session pooler string |
| History disappears after a restart | The app is using local SQLite. Set `DATABASE_URL`. Settings shows the backend |
| "No API key is configured for the selected providers" | Add the key in secrets, reboot, check Settings shows Configured |
| Provider test says key rejected (401 or 403) | Wrong or revoked key, no billing, or the model or tool is not enabled for your account |
| Anthropic returns an error about the web search tool | Enable web search in the Anthropic Console, or set `ANTHROPIC_WEB_SEARCH_TOOL` to a tool version your account supports, or turn off web search for the run |
| Model not found (HTTP 400 or 404) | A model was renamed or retired. Set `GEO_<PROVIDER>_MODEL` |
| Rate limit (429) | The app retries with backoff. Reduce prompts or providers per run, or wait |
| No citations returned | Search was off, the model chose not to search, or the provider does not supply them. Turn on web search. Perplexity always supplies them |
| Gemini citations show a Google domain | Redirect links. The domain is taken from the source title. If no title is a domain, the citation keeps the redirect host |
| Mention detected wrongly | Brand name is a common word, or an alias is missing. Add aliases on the Projects page and use Correct classification |
| New Analysis says content could not be read | The site blocks automated access or needs JavaScript. Paste the page content in the box |
| Full analysis marks AI metrics unavailable | No collected answers exist yet. Run a collection first |
| API returns 503 on `/v1` | `GEO_API_KEY` missing or shorter than 16 characters on the API service |
| API returns 401 | Wrong key, or n8n credential value does not start with `Bearer ` |
| API returns 409 on collect | A run is already in progress. Use the returned `run_id` |
| Render service slow on first call | Free service woke from sleep. Retry after a minute |
| n8n node fails with a timeout | Use the polling workflows (they do), or raise the HTTP timeout |
| Report generation says no collected answers | Weekly and monthly reports need a run inside the period |
| Streamlit build fails | Choose Python 3.12 in Advanced settings and check the log. `requirements.txt` must be at the repository root |

Enable `DEBUG=true` (secret) for more detailed server logs. Logs never contain keys.
