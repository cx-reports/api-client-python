# cxreports-api-client

Official Python client for the [CxReports](https://cx-reports.com) reporting platform. Generate PDFs, push report data, manage templates and themes, schedule jobs — all from Python, with a small, idiomatic surface.

The client wraps the CxReports v1 REST API. It handles authentication, URL construction, query-string encoding, and async polling so you can focus on report content.

## Features

- **Synchronous PDF generation** via `GET` (parameters in the URL) or `POST` (parameters in the body)
- **Asynchronous export** for large or slow reports — start, poll, download
- **Temporary data** — push a JSON payload once, reference it by ID across multiple report runs
- **Themes & templates** — list and override per request
- **Jobs** — list, start and cancel runs, poll status, list entries, generate review documents, deliver entries
- **Iframe-friendly preview URLs** with single-use nonce tokens
- **Multi-workspace** — every method accepts an optional `workspace_id` to target a specific workspace without re-instantiating the client

## Installation

```bash
pip install cxreports-api-client
```

Requires Python 3.7+ and `requests`. Python 3.11 or later is recommended: older versions no longer get security fixes, and versions before 3.10 can only install `requests` and `urllib3` releases with known vulnerabilities.

## Quick start

```python
from cxreports_api_client import CxReportClientV1

client = CxReportClientV1(
    base_url="https://your-tenant.cx-reports.app",
    default_workspace_id=1,
    token="<your-personal-access-token>",
)

pdf = client.get_pdf(report_id=160)
with open("report.pdf", "wb") as f:
    f.write(pdf)
```

Importing from the top-level `v1` module (`from v1 import CxReportClientV1`) is deprecated and will be removed in 1.0.0.

### Authentication

The client uses Bearer-token authentication. Generate a Personal Access Token from the CxReports UI under **Account → API tokens** and pass it as the `token` constructor argument. Tokens are sent in the `Authorization: Bearer <token>` header on every request.

### Timeout

By default the client waits for a response indefinitely. Pass `timeout` (seconds) to limit how long it waits for the server; rendering a PDF with `get_pdf` or `post_pdf` counts as waiting, so allow enough time for your reports.

```python
client = CxReportClientV1(base_url, 1, token, timeout=120)
```

### Targeting workspaces

The `default_workspace_id` passed to the constructor is used unless you override it per call:

```python
themes_in_default_ws = client.get_themes()
themes_in_other_ws   = client.get_themes(workspace_id=26)
```

This pattern applies to every method that operates inside a workspace.

## Workspaces, report types, themes, templates

```python
workspaces   = client.get_workspaces()       # all workspaces you have access to
report_types = client.get_report_types()     # report types in the default workspace
themes       = client.get_themes()           # themes available for rendering
templates    = client.get_templates()        # report templates available
```

## Reports

```python
# All reports in the workspace
reports = client.get_reports()

# Filtered by report type code
reports = client.get_reports(type="other")

# Pages of a report (their ids are what excludePages takes)
pages = client.get_report_pages(report_id=160)
```

## Generating PDFs

### `GET` — small parameter sets

Use when your parameters fit comfortably in a URL.

```python
# Basic
pdf = client.get_pdf(report_id=160)

# With a parameters dict
pdf = client.get_pdf(160, {
    "tempDataId": temp_data_id,
    "params": {"title": "First page title"},
    "timezone": "UTC",
})

# Override theme or template (by id or code)
pdf = client.get_pdf(160, theme="3", template="Default")

# Another format (docx, xlsx, pptx, html), or an accessible PDF (PDF/UA-1)
docx = client.get_pdf(160, {"format": "docx"})
pdf = client.get_pdf(160, {"accessible": True})
```

### `POST` — large payloads

Use when the report consumes a JSON `data` object that's too large for a query string, or when you prefer not to put data in URLs.

```python
pdf = client.post_pdf(160, {
    "data": {
        "invoiceNumber": "12345",
        "items": [{"description": "Widget", "quantity": 10}],
    },
    "params": {"title": "Q1 invoice"},
    "timezone": "UTC",
    "format": "pdf",
    "theme": "3",
    "template": "2",
})
```

`post_pdf` does not take a `tempDataId`; use `get_pdf` or the asynchronous export for reports that read temporary data.

Only `post_pdf` can protect the file. `password` works for pdf, docx, xlsx and pptx; `allowPrinting` and `allowCopying` are PDF permissions.

```python
pdf = client.post_pdf(160, {
    "password": password,
    "allowPrinting": True,
    "allowCopying": False,
})
```

### Asynchronous export

For reports that take more than a few seconds to render. Start the export, poll until it's ready, then download the bytes.

```python
import time

export = client.start_report_export(160, {
    "data": {"title": "Quarterly portfolio report"},
    "format": "pdf",
    "timezone": "UTC",
    "includeAttachments": False,
})
temp_file_id = export["temporaryFileId"]

while True:
    status = client.get_export_status(temp_file_id)
    if status.get("isReady"):
        break
    if status.get("status") == "Failed":
        raise RuntimeError(status.get("errorMessage"))
    time.sleep(2)

content = client.get_export_content(temp_file_id)
with open("report.pdf", "wb") as f:
    f.write(content)
```

## Temporary data

Upload a JSON payload once; reference it from any number of subsequent report requests via `tempDataId`. Useful for large datasets you don't want to re-send on every render.

```python
temp = client.push_temporary_data({
    "invoice": {"invoiceNumber": "12345", "items": [...]},
})
temp_data_id = temp["tempDataId"]

pdf = client.get_pdf(160, {"tempDataId": temp_data_id})
```

Pass `expiry_date` to set when the data expires:

```python
from datetime import datetime, timedelta, timezone

temp = client.push_temporary_data(data, expiry_date=datetime.now(timezone.utc) + timedelta(hours=1))
```

## Preview URLs (iframe embedding)

Returns a nonce-signed URL suitable for embedding in an `<iframe>` — the nonce is single-use and converts to a session cookie on first navigation, so the API token never leaves the server.

```python
url = client.get_preview_url(160)
url_with_data = client.get_preview_url(160, {"tempDataId": temp_data_id})
url_without_pages = client.get_preview_url(160, {"excludePages": [12, 15]})   # page ids
```

## Auth tokens

If you need a raw nonce token for a custom auth flow:

```python
token = client.create_auth_token()   # {'nonce': '...'}
```

## Jobs

Jobs are pre-configured, repeatable report-generation tasks defined in the CxReports UI. They support optional review steps before delivery.

```python
jobs = client.get_jobs()

# Start a new run. With an idempotencyKey the request is safe to retry:
# repeating the key returns the existing run instead of starting another one.
run = client.start_job_run(job_id=42, request_body={
    "params": {},
    "data": {},
    "idempotencyKey": "invoices-2026-12",
})
run_id = run["jobRunId"]

# Poll until the run finishes or only entries awaiting review are left.
# Entries are created in the background after the start: a run with "entries" == 0
# reports finished, but may still be preparing.
while True:
    time.sleep(3)
    status = client.get_job_run_status(job_id=42, run_id=run_id)
    awaiting_review = not status["finished"] and status["status"]["queued"] == 0
    if status["finished"] or awaiting_review:
        break

if awaiting_review:
    # Generate a consolidated review document. The returned temporaryFileId can be
    # polled via get_export_status / downloaded via get_export_content.
    review = client.get_run_review_document(job_id=42, run_id=run_id)

    # After approval, deliver all entries.
    result = client.deliver_job_run_entries(job_id=42, run_id=run_id)
    print(result)
```

List the entries of a run, filtered by `status` (`queued`, `review`, `completed`, `failed`, `cancelled`, `expired`) or `failure` (`generation`, `delivery`, `partial-delivery`). Delivering again only sends what was not delivered:

```python
failed = client.get_job_run_entries(42, run_id, failure=["delivery", "partial-delivery"], limit=1000)
if failed["entries"]:
    client.deliver_job_run_entries(42, run_id, entry_ids=[e["id"] for e in failed["entries"]])
```

Cancel a run. Entries that have not started are skipped; one already being generated finishes:

```python
client.cancel_job_run(job_id=42, run_id=run_id)
```

## Naming conventions

Python identifiers use snake_case per [PEP 8](https://peps.python.org/pep-0008/) — `report_id`, `workspace_id`, `temp_data_id`. JSON body and query-parameter keys are forwarded as-is, in the camelCase form the server expects (`tempDataId`, `includeAttachments`, `excludePages`). This matches the public CxReports API documentation, so payloads can be copied between the docs and your Python code without translation.

## Error handling

Failed requests raise `CxReportsError`, a `RuntimeError` with the HTTP status in `status_code` and the server's message in the text. `status_code` is `None` when there was no usable response, for example on a timeout.

```python
from cxreports_api_client import CxReportsError

try:
    pdf = client.get_pdf(999999)
except CxReportsError as e:
    # e.g. 404, "HTTP error occurred: 404 Client Error: Not Found for url: ..."
    print(e.status_code, e)
```

An invalid or expired token raises `CxReportsError("Unauthenticated.")` with `status_code` 401. A missing permission is also a 401, with the server's message instead.

## TLS verification

TLS certificate validation is **on by default** in this version. If you need to talk to a CxReports instance with a self-signed certificate, configure your environment's trust store rather than disabling verification.

## License

MIT
