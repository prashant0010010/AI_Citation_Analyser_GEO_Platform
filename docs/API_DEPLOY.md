# Deploy the API service (Render or Railway)

Streamlit Community Cloud hosts only the dashboard. n8n needs a real HTTP API, so the same repository also contains a small FastAPI service (`api/main.py`). It uses the same database and the same provider keys. Skip this whole page if you do not use n8n.

## Render (Blueprint included)

1. Push the repository to GitHub.
2. In Render choose New, Blueprint, and select the repository. It reads `render.yaml`.
3. Fill the secret variables when asked:
   * `DATABASE_URL` (the same value as the dashboard)
   * `GEO_API_KEY` (invent a random string, at least 16 characters)
   * the provider keys you use
4. Deploy. Open `https://YOUR-SERVICE.onrender.com/health`. You should see `{"status":"ok", ... "api_enabled": true}`.

Without the Blueprint: New Web Service, build command `pip install -r requirements-api.txt`, start command `uvicorn api.main:app --host 0.0.0.0 --port $PORT`, health check path `/health`, Python 3.12.

## Railway

New project, Deploy from GitHub repo. `railway.json` supplies the build and start commands. Add the same variables under Variables and generate a public domain.

## Docker (optional)

`docker build -t geo-api .` then `docker run -p 8000:8000 --env-file .env geo-api`. `docker-compose.yml` starts PostgreSQL, the API and the dashboard together for local use. Docker is never required for Streamlit Community Cloud.

## Test it

```bash
curl https://YOUR-API/health
curl -H "Authorization: Bearer YOUR_GEO_API_KEY" https://YOUR-API/v1/projects
curl -X POST -H "Authorization: Bearer YOUR_GEO_API_KEY" -H "Content-Type: application/json" \
     -d '{"wait": false}' https://YOUR-API/v1/projects/1/collect
curl -H "Authorization: Bearer YOUR_GEO_API_KEY" https://YOUR-API/v1/runs/RUN_ID
```

Interactive documentation is at `/docs`. Add `PUBLIC_API_URL` to the Streamlit secrets so the Automation page can test the connection.

## Behaviour to know

* **Authentication:** `Authorization: Bearer <GEO_API_KEY>` or `X-API-Key`. If `GEO_API_KEY` is missing or shorter than 16 characters every `/v1` endpoint returns 503. Ten failed attempts from one address lock it out for five minutes. 120 requests per minute per address.
* **Validation:** unknown fields and bad values return 422 with a readable message. Errors never include secrets and carry a `request_id`.
* **Long runs:** `collect` and `analyze` return 202 with a `run_id` and run in the background. Poll `GET /v1/runs/{run_id}` until `done` is true. Add `"wait": true` for a blocking call. A second start while one is running returns 409 with the existing `run_id`.
* **Restarts:** runs interrupted by a restart are marked failed after 90 minutes so they do not block new runs.
* **Free tiers:** free web services can sleep when idle, so the first call can take a minute. Background runs only continue while the service is awake, so for long runs use a paid or always-on instance.
* **Logging:** one line per request (method, path, status, time). No headers, bodies or keys are logged.

## Not verified live

The API is covered by automated tests with FastAPI's test client and mocked providers, and it started in a clean environment built only from `requirements-api.txt`. It has not been deployed to Render or Railway from here.
