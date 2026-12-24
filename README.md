# GLEIF Company & LEI Scraper A2A Agent

A self-hostable [Agent-to-Agent (A2A) protocol v1.0](https://a2a-protocol.org/latest/) Agent Card and JSON-RPC 2.0 server for the public [GLEIF Company & LEI Scraper Apify Actor](https://apify.com/benthepythondev/gleif-lei-scraper). AI agents discover the card at `/.well-known/agent-card.json`, read its two skills, and send tasks to `POST /a2a`. The server runs the Apify Actor, maps the response to A2A task artifacts, and returns GLEIF legal-entity rows or a deterministic entity summary.

The Actor searches the public GLEIF LEI-records API (`https://api.gleif.org/api/v1/lei-records`) by company name or 20-character LEI code and returns one structured row per legal entity: legal name, LEI, other names, entity status, jurisdiction, category, legal form, registered-as number, legal and headquarters addresses, registration status, initial registration, last update and next renewal dates, managing LOU, BIC codes, expiration date and the GLEIF record URL. No login or API key is required for GLEIF or for the A2A wrapper.

Everything uses the Python standard library (Python 3.9 or newer). There are no third-party dependencies.

## What is in this repository

| File | Purpose |
| --- | --- |
| `server.py` | A2A v1.0 HTTP server: `GET /.well-known/agent-card.json`, `GET /.well-known/agents.json`, `POST /a2a` (JSON-RPC 2.0), `GET /health`. |
| `agent-card.json` | Committed A2A v1.0 Agent Card for the GLEIF agent. |
| `agents.json` | `agents.json` catalog entry (array format) with the agent's two capabilities and JSON Schemas. |
| `data/gleif-lei-scraper-actor.json` | Snapshot of the live Apify Store metadata used to build the card. |
| `scripts/generate_card.py` | Regenerates the card, catalog and snapshot from the public Apify Store API (`--write`, `--check`). |
| `tests/test_server.py` | Offline test suite: card schema, JSON-RPC methods, task lifecycle, cancellation, auth, text intent parsing, summary math and a local mock of the Apify API. |
| `Dockerfile` | Container entry point for the server. |

## Quick start

```bash
git clone https://github.com/benthepythondev00/apify-gleif-lei-scraper-a2a.git
cd apify-gleif-lei-scraper-a2a
python3 -m unittest discover -s tests -v

export APIFY_TOKEN=<your Apify API token>
export A2A_PUBLIC_URL=https://your-agent-host.example
python3 server.py --host 127.0.0.1 --port 8787
```

`GET /health` returns `{"status": "healthy"}`. The Agent Card is served at
`http://127.0.0.1:8787/.well-known/agent-card.json`.

Environment variables:

| Variable | Required | Purpose |
| --- | --- | --- |
| `APIFY_TOKEN` | yes for searches | Apify API token used to run `benthepythondev/gleif-lei-scraper`. |
| `A2A_PUBLIC_URL` | recommended | Public HTTPS origin baked into the served card and catalog URLs. |
| `A2A_BEARER_TOKEN` | when exposed publicly | When set, `POST /a2a` requires `Authorization: Bearer <token>` and the served card declares the bearer scheme. |
| `APIFY_BASE_URL` | no | Override the Apify API base (default `https://api.apify.com`). |
| `A2A_ACTOR_ID` | no | Override the Actor id (default `benthepythondev~gleif-lei-scraper`). |
| `A2A_RUN_TIMEOUT` | no | Seconds to wait for one Actor run (default `240`). |

The committed `agent-card.json` and `agents.json` use the RFC 2606 reserved host `https://apify-gleif-lei-scraper-a2a.example.com` as the deployment placeholder. The server replaces that origin at request time with `A2A_PUBLIC_URL` (or the request `Host` header), so the card served at `/.well-known/agent-card.json` always advertises the real endpoint. If you deploy at `https://agent.example.org`, set `A2A_PUBLIC_URL=https://agent.example.org` and the served interface URL becomes `https://agent.example.org/a2a`.

## Agent Card

The card at `GET /.well-known/agent-card.json` follows the A2A v1.0 AgentCard shape:

- `supportedInterfaces`: one JSON-RPC interface (`protocolBinding: "JSONRPC"`, `protocolVersion: "1.0"`) at `/a2a`.
- `provider`: `benthepythondev`, `https://apify.com/benthepythondev`.
- `documentationUrl` and skill links: the live product page on apify.com.
- `capabilities`: `streaming`, `pushNotifications` and `extendedAgentCard` are `false`.
- `skills`: `gleif.search_entities` and `gleif.entity_summary`.
- Caching headers: `Cache-Control: public, max-age=3600` and an `ETag` (conditional `If-None-Match` returns 304).
- `iconUrl`: the live Actor icon from the Store snapshot.

The same server serves `GET /.well-known/agents.json`, an array-based multi-agent catalog entry with each capability's `input_schema` and `output_schema` (see [agents.json spec](https://www.a2a-registry.org/resources/agents-json-spec)).

## Skills

### `gleif.search_entities`

Searches GLEIF through the Apify Actor and returns one structured row per matching legal entity. The input maps directly to the Apify Actor input:

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `searchTerms` | array of strings | `["Apple Inc"]` | Up to 50 company names or 20-character LEI codes, each at most 200 characters. A term matching the LEI pattern (20 letters or digits) is sent as an exact LEI lookup; any other term is a full-text company search. Omitted, blank or empty uses `Apple Inc`. Duplicate terms are removed. |
| `maxPerTerm` | integer | `25` | 1 to 200 records per search term. |

Output artifact: JSON with `skill`, `input`, `count`, `items`, `runId`, `datasetId` and `source` (the apify.com product URL), plus a plain-text summary part. Row fields:

| Field | Type | Description |
| --- | --- | --- |
| `lei` | string | 20-character Legal Entity Identifier. |
| `legal_name` | string or null | Official legal name from the GLEIF record. |
| `other_names` | array of strings | Alternative or previous names recorded by GLEIF. |
| `status` | string or null | Entity status such as `ACTIVE` or `INACTIVE`. |
| `jurisdiction` | string or null | Jurisdiction of legal formation, such as `US-CA` or `DE`. |
| `category` | string or null | Entity category such as `GENERAL`, `BRANCH` or `FUND`. |
| `sub_category` | string or null | Entity sub-category when GLEIF reports one. |
| `legal_form_code` | string or null | GLEIF legal form code from the Entity Legal Forms code list. |
| `legal_form_other` | string or null | Free-text legal form when GLEIF provides one. |
| `registered_as` | string or null | Local company registration number. |
| `legal_address` | object | `lines`, `city`, `region`, `country` and `postal_code` for the legal address. |
| `headquarters_address` | object | `lines`, `city`, `region`, `country` and `postal_code` for the headquarters address. |
| `registration_status` | string or null | Registration status such as `ISSUED` or `LAPSED`. |
| `initial_registration_date` | string or null | ISO 8601 date when the LEI was first registered. |
| `last_update_date` | string or null | ISO 8601 date of the last GLEIF record update. |
| `next_renewal_date` | string or null | ISO 8601 date of the next LEI renewal. |
| `managing_lou` | string or null | LEI of the Local Operating Unit that manages the record. |
| `validation_sources` | string or null | Validation source identifier when GLEIF reports one. |
| `bic` | array of strings | BIC codes associated with the entity. |
| `expiration_date` | string or null | Expiration date when the entity record includes one. |
| `url` | string or null | GLEIF record page URL, `https://search.gleif.org/#/record/<LEI>`. |
| `query` | string | The search term that produced the row. |

Notes from the Actor's documented behavior:

- Each term is sent to `https://api.gleif.org/api/v1/lei-records` as either an exact `filter[lei]` lookup (20-character LEI term) or a `filter[fulltext]` name search, paginated up to `maxPerTerm` records per term. Rows are de-duplicated by term and LEI.
- Up to 50 terms are allowed. The Actor truncates longer term lists and clamps `maxPerTerm` to 1 through 200; this server rejects those inputs with `-32602` instead of silently changing them.
- When a run finds no rows, the Actor ends `SUCCEEDED` with one marker row `{"status": "no_results", "message": "..."}`. The server drops that marker row and completes the task with `count: 0`, `items: []` and the run or marker message in `note`.
- A run that ends `FAILED`, `ABORTED` or `TIMED-OUT` produces a failed task carrying the Apify run status message; no rows are invented.
- GLEIF is public reference data on legal entities, not individuals. Status, addresses and dates reflect the GLEIF record at run time; verify current details in [GLEIF](https://www.gleif.org/en/lei-data/gleif-api) before making compliance decisions.

### `gleif.entity_summary`

Runs the same GLEIF search and computes aggregates from the returned rows only:

- `entity_count`, `unique_lei_count`, `active_count`, `jurisdiction_count`
- `by_status`, `by_jurisdiction`, `by_category`, `by_registration_status`, `by_legal_form_code`, `by_legal_country` and `by_headquarters_country` counts (top 15 each, sorted by count then name)
- `with_legal_name_count`, `with_legal_address_count`, `with_headquarters_address_count`, `with_other_names_count`, `with_bic_count`, `with_managing_lou_count`, `with_registered_as_count`
- `with_initial_registration_date_count`, `with_last_update_date_count`, `with_next_renewal_date_count`
- `earliest_initial_registration_date`, `latest_initial_registration_date`, `earliest_last_update_date`, `latest_last_update_date`, `earliest_next_renewal_date`, `latest_next_renewal_date`
- `note` reminding that counts are returned rows, that values come from the GLEIF record at run time, and that empty-run marker rows are excluded

No score, risk rating or legal conclusion is estimated or invented. Rows without a value for a metric are left out of that metric's counts and date ranges.

## JSON-RPC endpoint

Send JSON-RPC 2.0 requests to `POST /a2a` with the A2A `A2A-Version: 1.0` header. Methods implemented:
`SendMessage`, `GetTask`, `ListTasks`, `CancelTask`. Unsupported capabilities return the A2A error codes:
`-32004` for streaming and extended card requests, `-32003` for push notification configuration, `-32001` for unknown tasks, `-32002` for canceling a finished task, `-32009` for an unsupported `A2A-Version`.

Search example:

```bash
curl -s -X POST http://127.0.0.1:8787/a2a \
  -H 'Content-Type: application/json' \
  -H 'A2A-Version: 1.0' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "SendMessage",
    "params": {
      "message": {
        "messageId": "msg-1",
        "role": "ROLE_USER",
        "parts": [
          {"data": {"searchTerms": ["Apple Inc"], "maxPerTerm": 10}}
        ]
      }
    }
  }'
```

The response is `{"result": {"task": {...}}}` with `status.state` set to `TASK_STATE_COMPLETED` and the rows in `artifacts[0].parts[0].data`. A plain-text part also works: `Search GLEIF for Apple Inc and Volkswagen AG, 10 per term` maps to `searchTerms=["Apple Inc", "Volkswagen AG"]` and `maxPerTerm=10`; `Look up LEI HWUPKR0MPOU8FGXBT394` maps to an exact LEI lookup. Add `configuration.returnImmediately: true` to return the task before the Actor finishes, then poll `GetTask` or call `CancelTask`.

Summary example: include `"skill": "gleif.entity_summary"` in the data part, or write a request such as `Summarize GLEIF entities for Apple Inc` or `LEI stats for Volkswagen AG and Siemens AG, 50 per term`.

A task is kept in process memory (last 500 tasks) and is not persisted across restarts. Use `historyLength` and `includeArtifacts` on `GetTask` and `ListTasks` to control response size.

## Deploying

Run behind an HTTPS reverse proxy and set `A2A_PUBLIC_URL` to the public origin. Set `A2A_BEARER_TOKEN` whenever the endpoint is reachable from the public internet, because every request runs the paid Apify Actor on the server's Apify account.

```bash
docker build -t gleif-lei-a2a .
docker run --rm -p 8787:8787 \
  -e APIFY_TOKEN=<your Apify token> \
  -e A2A_PUBLIC_URL=https://your-agent-host.example \
  -e A2A_BEARER_TOKEN=<random token> \
  gleif-lei-a2a
```

## Registry discovery

- Agent Card: `https://<your-host>/.well-known/agent-card.json`
- Multi-agent catalog: `https://<your-host>/.well-known/agents.json`
- Public A2A registries can index the card URL once the server is reachable; the A2A protocol discovery guide lists well-known URI and registry mechanisms: https://a2a-protocol.org/latest/topics/agent-discovery/

## Keeping the card current

```bash
python3 scripts/generate_card.py --check   # compares live Apify Store metadata with the committed files
python3 scripts/generate_card.py --write   # refreshes data/gleif-lei-scraper-actor.json, agent-card.json and agents.json
```

The generator reads the public Apify Store API and needs no key. `--check` exits non-zero if the Actor title, description, version, icon, categories, pricing model or example input drifts from the committed snapshot.

## Pricing and terms

The GLEIF Company & LEI Scraper Actor is pay-per-event on Apify. In the committed snapshot of the live Store metadata (Actor version 1.0.4, 225 total runs, 1 user all time, 0 users in the last 30 days), the Actor Start event is $0.00005 on the Free plan (one event per GB of memory, minimum one) and each returned row is $0.003 on the Free plan; paid Apify plans receive tiered discounts. Each returned legal-entity row is pushed as one dataset item, so a run with 3 terms at `maxPerTerm` 25 costs at most 75 rows plus the start event. Live prices, plan discounts, limits and terms are on the product page:
https://apify.com/benthepythondev/gleif-lei-scraper

This project is an independent A2A wrapper around the public Apify Actor. It is not endorsed by Apify or by GLEIF. The Actor page on apify.com is the authoritative source for pricing and terms. GLEIF data is public legal-entity reference data; review the current GLEIF record and your own compliance requirements before relying on it.

## FAQ

**What does this A2A agent return?** It returns normalized GLEIF legal-entity rows for company names or LEI codes, or deterministic aggregates over those rows. Search rows include LEI, legal name, status, jurisdiction, legal form, addresses and registration dates.

**Where is the Agent Card?** After self-hosting, at `https://<your-host>/.well-known/agent-card.json`, with the multi-agent catalog at `https://<your-host>/.well-known/agents.json` and the JSON-RPC endpoint at `https://<your-host>/a2a`.

**Do I need a GLEIF API key?** No. The Actor calls the public GLEIF API directly. You only need an `APIFY_TOKEN` on the server so the Actor can run on Apify.

**Can it search by company name and by LEI code?** Yes. Any 20-character alphanumeric term is sent as an exact LEI lookup; other terms are full-text company searches.

**What happens when GLEIF returns no matches?** The task still completes with `count: 0`, an empty `items` array and the Actor's no-results message in `note`. Nothing is invented.

**Can AI agents run it without self-hosting?** Yes. The underlying Actor is callable through the Apify API and Apify MCP server; see the [product page](https://apify.com/benthepythondev/gleif-lei-scraper) and [Apify docs](https://docs.apify.com/). Self-hosting this repository adds the A2A discovery card and JSON-RPC binding.

## License

MIT. See `LICENSE`.
