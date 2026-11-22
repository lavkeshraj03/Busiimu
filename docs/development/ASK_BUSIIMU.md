# Nila AI

Open **Nila AI** from the app launcher or go to `/busiimu/nila`. Type a
command, choose an example, or use **Dictate** with an on-device English
speech pack and microphone access. Review dictated text before running it.

| Command | Result |
| --- | --- |
| `Show sales this month` | Confirmed sales orders |
| `Show quotations last month` | Draft or sent quotations |
| `Show CRM leads` | Leads and opportunities |
| `Show posted invoices and vendor bills last 14 days` | Separate reports for posted customer invoices and vendor bills |
| `Show shipments last week` | Completed outgoing deliveries |
| `Show purchases today` | Confirmed purchase orders |
| `Show business overview` | Sales, CRM, shipments and invoices that the user can read |
| `Create a CRM lead named Website inquiry` | Preview a new lead |
| `Draft a quotation for Exact Customer Name` | Preview a draft quotation for one matching customer. Add products and quantities in Sales. |

The default reporting window is 30 days in the user's timezone. Reports show
counts, up to six recent records and, where applicable, tax-inclusive totals
grouped by currency. Native ERP fields and database aggregations supply figures.
Nila interprets these commands locally and keeps live records in the ERP.

Both endpoints accept URL-encoded form data and return private JSON responses.
They require an authenticated internal user and a CSRF token. The selected
company must belong to the user. The user must pass native model permissions
and record rules for reports and writes.

| Endpoint | Contract |
| --- | --- |
| `POST /busiimu/nila/command` | Accepts `command` and `csrf_token`. Returns `kind: report` or a `kind: approval` preview with an opaque token. |
| `POST /busiimu/nila/confirm` | Accepts the preview `token` and `csrf_token`. Returns `kind: created` and a record reference. |

Invalid commands return HTTP 400. Insufficient permissions return HTTP 403.
Each preview is valid for ten minutes in its original session and company.
Confirming the same token again returns the original record, subject to current
read access. The internal approval record links the operator, company and
created record. Expired unused previews are cleaned up by ERP autovacuum.

## Ask Busiimu synthetic demo

Ask Busiimu is an administrator-only, read-only demo in the active ERP. The source
report always contains synthetic daily shipment and posted-invoice counts computed
by Busiimu. The Gemini payload contains the predefined question and that report.
It omits company data, customer records, credentials, and personal information.
The qualifier on the source table applies to the entire report.

## Enable the local demo

Set `BUSIIMU_AI_DEMO_DB=busiimu` in the private, ignored `.env.erp` used by the
default Compose setup. The setting must match the database name exactly. Run
`sh scripts/start-busiimu-erp.sh` to apply the add-on upgrade and environment.
Open `/busiimu/ask-busiimu` as the ERP administrator.

Set `GEMINI_API_KEY` in the same private environment to enable Gemini explanations.
The adapter uses Gemini 3.5 Flash-Lite. With no key, **View report** displays the source
table alone. Leave the database setting unset in customer deployments. The demo
and its synthetic reports require explicit opt-in per environment.
[Gemini pricing and free-tier terms](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)
[Unpaid service data terms](https://aistudio.google.com/docs/terms#data-use-unpaid)

## HTTP contract

Both routes require an authenticated ERP administrator session. Responses use
`Cache-Control: no-store`.

| Route | Contract |
| --- | --- |
| GET `/busiimu/analyst/status` | Returns `enabled`, `gemini_available`, and the default seven-day UTC window. Availability here indicates configuration. |
| POST `/busiimu/analyst/report` | Accepts form fields `csrf_token`, `question` (`overview`, `shipments`, or `invoices`), `from_date` and `to_date`. The range is inclusive, ISO formatted, ends no later than today in UTC, and spans at most 90 days. |
| Successful report | Returns the source identifier, date range, UTC timezone, daily counts, and totals in `report`. When Gemini returns a validated text response, it also returns `mode: gemini`, `answer`, `model`, and `run_id`. Without a key it returns `mode: source_only` and a null `answer`. |
| Errors | Returns 400 for invalid fields or missing CSRF, 403 for insufficient permission, and 404 on report requests when the demo is disabled. A 429 or 503 provider-related response includes the synthetic source report. |

The quota is three Gemini calls per administrator per minute, five per database
per minute, and 25 per UTC day per database. The database reserves each attempt
before calling Gemini and records the outcome in `busiimu.analyst.run`. The audit
stores the actor, question ID, date range, timestamps, and outcome. It omits the
key, prompt, and answer. A fresh permission and session check protects
provider responses before delivery.

Run `python3 scripts/check-busiimu-erp.py` and the existing Chromium smoke check
against a disposable workspace. An enabled demo with no key exercises the
source-only path without contacting Gemini.
