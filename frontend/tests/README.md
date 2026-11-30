# Web contact regression

## Run

From the repository root, with Python Playwright and Chromium installed:

```sh
python3 -m unittest discover -s frontend/tests -v
```

Optional screenshot of the actual HTML contact modal:

```sh
CONTACT_SCREENSHOT=/absolute/path/companion_web_implemented.png \
  python3 -m unittest discover -s frontend/tests -v
```

The suite serves the **actual frontend** from an ephemeral localhost HTTP port and
runs Chromium. All `/api/*` requests are intercepted by Playwright route mocks;
external requests are blocked. It neither starts nor tests the real backend and
never opens the production database. Quota changes in the harness simulate server
accounting, not frontend logic.

The first 8 tests were run against the unchanged page and failed due to missing
contact controls, membership UI and consent payload. After implementation all 12
browser tests pass. Tests also assert no deprecated social or purchase requests and
no uncaught browser JavaScript errors.

## Scope and contract

- The existing web page had no chat, comments, exchange-application, team controls,
  or view/like/share API calls. No new social system was added and none of the
  search/matching/guide logic was replaced.
- List/search/match cards expose a contact button, not a WeChat field. GET and POST
  `/api/companions/{id}/contact` require the stored Authorization token. Only
  `unlocked: true` plus `wechat_id` may render the WeChat ID.
- Contact counters are copied from server responses. Only an explicit click posts
  an unlock; opening/reopening the modal performs GET. No local counter decrement.
- `/api/membership` supplies tier names and quotas; the modal is read-only and has
  no purchase, payment or upgrade action. No price or quota defaults are hardcoded.
- Publishing remains on the existing route pipeline. An optional WeChat value
  requires an initially unchecked explicit `contact_consent`. Editing the value
  resets consent. With no WeChat the field is omitted and consent is false.
- Publishing and restored login now send the existing backend's Authorization
  header. No backend, mini-program, production configuration or database changes
  are included in this frontend work.

Real-backend integration is intentionally separate from this route-mocked browser
regression and must be tested with the matching backend changes and an isolated
fixture database, never the production database.
