# n8n Automation Guide

n8n is optional. The Streamlit dashboard works fully without it. Use n8n when you want schedules (daily collection, weekly and monthly PDF reports) that run without anyone opening the dashboard.

## Architecture

```
Streamlit Community Cloud  (dashboard, UI only)
        |                                   
        +----------- shared PostgreSQL (Supabase or Neon) -----------+
                                                                     |
n8n (n8n Cloud or self-hosted)  --HTTPS + Bearer key-->  API service (FastAPI on Render or Railway)
```

* Streamlit Community Cloud cannot host n8n and cannot expose a stable REST API, so the API runs as a separate small web service from this same repository (`api/main.py`, see `render.yaml` and `Dockerfile`).
* The dashboard and the API read and write the same hosted PostgreSQL database. Results collected by n8n appear in the dashboard, and the other way round.
* n8n only calls the API. It never holds your AI provider keys. Those live as environment variables on the API service.

## Prerequisites

1. The API service is deployed and reachable, for example `https://geo-monitor-api.onrender.com`.
2. These environment variables are set on the API service: `DATABASE_URL` (same value as in Streamlit secrets), `GEO_API_KEY` (a random string of at least 16 characters you invent), and the provider keys you use.
3. `GET https://YOUR-API/health` returns `{"status":"ok", ...}` in a browser.
4. The project exists in the dashboard and has at least one active prompt. Note its numeric id (shown on the Projects page and in the list returned by `GET /v1/projects`).

## Getting n8n

* n8n Cloud: sign up at n8n.io and use the hosted editor. Easiest option.
* Self-hosted: run n8n with Docker or npm on a server you control, following the n8n documentation. It must be able to make outbound HTTPS calls to your API URL.

## Create the credential (once)

1. In n8n open Credentials, Create credential, choose **Header Auth**.
2. Name the credential exactly `GEO API Key`.
3. Header **Name**: `Authorization`
4. Header **Value**: `Bearer ` followed by your `GEO_API_KEY` value, for example `Bearer abc...` (a single space after Bearer).
5. Save.

The workflow files never contain a secret. They reference this credential by name. After import, open each HTTP Request node once and confirm the credential `GEO API Key` is selected (n8n may ask you to pick it).

## Import the workflows

For each file in the `n8n/` folder: Workflows, Add workflow, three dots menu, **Import from file**, choose the JSON file. Imported workflows are inactive.

Then in every workflow:

1. Open the node named **Config**.
2. Set `api_base_url` to your API service URL, with no trailing slash.
3. Set `project_id` to your project id.
4. Check that each HTTP Request node uses the `GEO API Key` credential.
5. Click **Execute workflow** (manual trigger) to test.

## Workflows

| File | Purpose | Trigger |
|---|---|---|
| `01_collect_ai_answers.json` | Starts a collection for the project, waits for it, shows the run summary | Manual |
| `02_full_geo_analysis.json` | Collects answers, runs the original 16 metric analysis and CQS, then reads visibility metrics | Manual |
| `03_historical_visibility_monitoring.json` | Reads latest metrics and history, compares with the previous run, flags a drop of `drop_threshold` points or more | Manual |
| `04_scheduled_monitoring.json` | Lists all projects and collects each one in turn | Schedule (daily 06:00) and Manual |
| `05_weekly_report.json` | Collects, builds the weekly PDF, downloads it | Schedule (Monday 07:00) and Manual |
| `06_monthly_report.json` | Collects, builds the monthly PDF, downloads it | Schedule (1st of month 07:00) and Manual |
| `07_generate_pdf_report.json` | Builds an on-demand PDF from existing data and downloads it | Manual |

Extra Config fields: `target_url` and `use_discovery` (workflow 02), `drop_threshold` (workflow 03), `report_email_to` and `report_email_from` (workflows 05 and 06, only used by the optional email node).

The generated PDF is stored in the database, so it also shows on the Reports page of the dashboard. In n8n it is a binary field named `data` on the download node.

## How the polling loop works

Collections and analyses take from seconds to many minutes, longer than a typical HTTP timeout, so the workflows start them in the background (`wait: false`) and poll:

1. `Start Collection` or `Start Analysis` calls the API and receives a `run_id` immediately.
2. `Wait Before Poll` waits `poll_wait_seconds` (default 30).
3. `Check Run` calls `GET /v1/runs/{run_id}`.
4. `Evaluate Run` counts the attempt using `$runIndex` and sets `finished` when the run is done or `max_poll_attempts` is reached (default 40, which is 20 minutes; workflow 02 uses 90).
5. `Finished or Timed Out` sends unfinished runs back to the wait node.
6. `Run Succeeded` continues the workflow when the status is `completed` or `partial`. Otherwise `Fail With Run Status` stops the execution with an error message that includes the status and the run error, so failures are visible in the n8n execution list.

If polling times out the run may still finish on the server. Raise `max_poll_attempts` for large projects.

## Timeouts and 409 responses

* API calls use a 60 second timeout. The PDF download uses 120 seconds.
* The API returns **409** when a run of the same kind is already running for the project. The start nodes are set to not fail on error responses, and the 409 body also contains the `run_id`, so the workflow simply waits for the run that is already in progress instead of starting a duplicate.
* A 409 can also mean that no provider key is configured, no prompt is active, or no data exists for a weekly or monthly report. In that case the body has no run id and the next node fails. Read the error text in the execution data.
* The API marks runs that were interrupted by a restart as failed after 90 minutes so they do not block new runs.

## Activating schedules

Test each workflow manually first. Then open the workflow and switch **Active** on. Edit the Schedule Trigger node to change times. n8n schedules use the timezone of the n8n instance or the workflow setting.

Each scheduled execution calls paid provider APIs. Check your provider usage limits before enabling daily collection for many prompts.

## Optional email delivery

Workflows 05 and 06 contain a node named `Send Report Email (OPTIONAL, disabled, untested)`. It is disabled by default. To try it, create an SMTP credential in n8n, select it on the node, set `report_email_to` and `report_email_from` in Config, and enable the node. It attaches the PDF from the `data` binary field. This node has not been tested. Do not rely on it for delivery until you have confirmed it with your own mail provider.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| 401 Invalid or missing API key | Credential value must be `Bearer <GEO_API_KEY>` exactly, header name `Authorization`. Check the credential is selected on every HTTP node. |
| 503 The API is disabled | `GEO_API_KEY` is not set or is shorter than 16 characters on the API service. |
| 429 Too many failed attempts or rate limit | Wrong key repeated, or more than 120 requests per minute. Wait a few minutes. |
| Connection error or timeout on the first call | Free hosts sleep when idle. Open `/health` once, wait for it to wake, run again. Check `api_base_url` has no trailing slash. |
| 404 Project not found | `project_id` in Config does not exist in the database the API uses. Make sure the API and the dashboard share the same `DATABASE_URL`. |
| 409 No API key is configured for the selected providers | Add provider keys to the API service environment, not only to Streamlit secrets. |
| 409 This project has no active prompts | Add or enable prompts on the Monitoring page. |
| 409 No collected answers in the last 7 days | Weekly report ran before any collection succeeded. Check the collection step. |
| Execution fails at Fail With Run Status | Read the message. `failed` means every provider call failed (see the run on the dashboard). `timed out` means polling stopped early. |
| 422 Invalid request | A field in a request body is wrong. The response lists the field. |
| Workflow import shows credential warnings | Expected. Select your `GEO API Key` credential on the HTTP nodes. |

## Verification status

Be aware of what has and has not been checked:

* Verified: every workflow file is valid JSON and passes the structural tests in `tests/geo/test_n8n_workflows.py` (required keys, unique node names and ids, valid connections, all nodes reachable from a trigger, no embedded secrets, credential references only, all URLs built from the Config node).
* **Not verified:** the workflows have not been imported into a live n8n instance, and they have not been run against a live deployment of the API. Node parameter formats follow the n8n node versions named in the files (HTTP Request 4.2, Set 3.4, IF 2.2, Wait 1.1, Code 2, Split In Batches 3). If your n8n version rejects a node on import, recreate that single node by hand with the same settings.
* The optional Send Email node is disabled and untested.
