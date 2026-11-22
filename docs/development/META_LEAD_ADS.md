# Meta Lead Ads in CRM

CRM managers can connect one Facebook Page per active company from
**CRM → Configuration → Meta Lead Ads**. Supply the App ID, App Secret, and
a long-lived Page access token issued for the same app. Meta requires Page
and lead permissions. Confirm that the app and token owner can read the
Page’s lead forms in Meta Business Manager.
[Meta’s permissions and lead retrieval guide](https://developers.facebook.com/documentation/ads-commerce/marketing-api/guides/lead-ads/retrieving)

Busiimu detects the Page from the token. On first connection it looks back
one day. The scheduled job checks for new submissions every five minutes,
and **Sync now** requests an earlier run. Busiimu uses Meta’s submission ID
to deduplicate results. Names, email, phone and company go into CRM fields.
Extra form answers appear in the record description. Submissions appear as
leads when the Leads feature is enabled and as opportunities otherwise.

The standard Compose startup creates a random `BUSIIMU_META_KEY` in the
ignored `.env.erp` file. Other deployments must provide a persistent
32-byte hex key in that environment variable. Back up the key securely with
the deployment credentials. The database stores an encrypted Page token
and Meta app proof. The App Secret is used during connection and is never
stored. Disconnecting removes the saved credentials and retains CRM records.
Connection changes log the company and responsible user.

The authenticated API is under `/busiimu/meta-leads`. `GET /status` returns
connection status without credentials. `POST /connect`, `POST /sync`, and
`POST /disconnect` require a valid CSRF token and the active company ID.
The connect form accepts `app_id`, `app_secret`, and `page_token` in the
request body. All operations require CRM manager access to that company.
