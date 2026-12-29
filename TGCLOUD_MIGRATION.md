# Chessgame on Telegram Serverless

Draft implementation in migration/. The production Django and Render configuration stays in place.

## Local verification in a clone of the migration branch

Run from the repository root in PowerShell with Node 24 or newer.

```powershell
git pull --ff-only
Set-Location migration
npm.cmd run build
npm.cmd test
```

Build first. The build uses the original templates, static assets, licensed chess.js and the deterministic 50-puzzle generator. Generated files and local CLI state are ignored. The tests use Node SQLite and doubles for the TGCloud SDK, Bot API and task queue. The build test exercises CRLF input and the generated Mini App RPC adapter. It does not simulate an entire Telegram WebView or validate a real cloud schema migration.

## Single-bot verification before cutover

Use the existing linked scaffold. From the migration directory in PowerShell:

```powershell
npm.cmd run check-main
```

By default the command uses the linked project at D:\Chess_gameebot. For a different location use `npm.cmd run check-main -- "D:\path\to\linked-project"`. It accepts the pinned 0.3.0 CLI from the migration checkout or the linked scaffold. If missing, install the pinned CLI with `npm.cmd ci --ignore-scripts` in migration. The CLI uses its saved login. No tokens are needed in the command or in chat.

The checker reads status, inspects the webhook without printing the URL and runs a temporary task through TGCloud. It confirms the bot ID via getMe, checks a forced mate, Elo and SQLite JSON/window functions on synthetic data. The task performs no database writes or messaging. The CLI sends the linked project's local JS modules for the run. Temporary code in tgcloud/tasks and tgcloud/lib is removed on normal completion or command failure. Do not run a concurrent push. If forcibly interrupted, inspect the linked folder for chessProbe files before any later deployment.

A CHESS_CHECK_OK result covers only those checks. The command never pushes, syncs a webhook, applies schema changes or imports a private archive. Reconcile the latest Neon state and prepare rollback before switching traffic. The isolated importer and test-bot setup below are optional separate tools and are excluded from this single-bot path.

### Prepare the database on the same linked bot

From migration run `npm.cmd run prepare-main`. This repeats the probe, requires the expected app and an in-sync webhook with no pending updates, and previews the local schema with the pinned CLI. It temporarily installs the repository schema in the linked scaffold and restores the original before the prompt. Run on a volume supporting hard links. Do not edit the scaffold, run another migration or push concurrently. If interrupted, check tgcloud/schema.js.chess-original in the linked scaffold. Preserve both files and restore the original before retrying.

Press Enter for preview only. If the plan shows 13 new tables and only expected new indexes, entering `CREATE 8895800324` authorizes a database write on the linked bot. The wrapper repeats the checks, compares the previews and invokes `migrate --local --safe`. The CLI computes its own final diff, so prevent concurrent changes. SCHEMA_READY means a final preview found no difference. It does not prove that the tables are empty. On a partial migration, stop and review the schema before continuing. No push, webhook synchronization, private data import or messaging is included.

## Behavior to verify before and during the approved cutover

- Open the Mini App on two Telegram accounts. Check authentication, friend requests, invitations, casual and rated queues, moves, clocks, draws, checkmate, spectator consent, rematch, PGN and local play. Confirm that the board, audio and offline assets load on mobile.
- Ratings start at 800 per category. A rated pair must be within 200 points. The version-checked terminal room write persists both players' rating and league snapshots. Verify no second settlement on repeated requests. Rematches are unrated. Check weekly rollover, leaderboards, medals, puzzles, Rush and Survival.
- Chess JS is a small one/two-ply tactical evaluator. It supports computer play, review, retries, consent-based coaching and demo play. It cannot reproduce native Stockfish depth, level strength or analysis accuracy. The visual design uses the existing templates with an updated engine label.
- Admin routes require the verified owner. Review reports, CSV, moderation and audit entries. The Telegram diagnostic checks API connectivity only. It does not change webhooks.
- Use test accounts only. /broadcast TEXT creates a draft and /broadcast_confirm ID starts queued text delivery. /cancelbroadcast ID stops subsequent batches. Check opt-outs, blocks, errors, retries and reports. A worker interruption can leave a delivery in sending. Inspect uncertain deliveries before any manual retry.
- The supplied TGCloud CLI treats deployment and schema migration as separate operations. Deployment may refresh the webhook. Do not point a test deployment at the live bot. Check schema differences, especially the old waiting queue index, JSON functions, SQLite window functions, task limits and static file limits.

## Open production work

- Live cloud runtime, real device and full asset checks are pending. There is no production cutover in this PR.
- The app polls instead of WebSocket presence. Guest online sessions, complete legacy admin actions, bulletin scheduling, historical payment/archive integration and exact engine parity are outstanding. Medal persistence is refreshed on profile reads. Larger databases need query and quota checks.
- Inventory the actual Neon schema read-only, take a consistent backup, and reconcile users, friend codes, games, rating history, weekly points, medals, subscriber opt-outs and delivery history on staging. Do not enable sends against imported data until opt-outs and blocks match. The database transfer is pending.
- Before cutover, record the current webhook and rollback plan, stop conflicting writes in a coordinated window, reconcile the final delta and test the new webhook. Keep Render and main unchanged until separately authorized.

## Private data rehearsal

Keep private JSON, ZIPs, database files and CLI credentials outside Git and static assets. Never paste the private files into a PR or an issue. The exported source is a selective, point-in-time dataset. It excludes Django sessions, tokens, message bodies, admin audit and avatar URLs.

From migration/ after the build, replay a private source file into an in-memory SQLite database. Choose paths outside this repository and a fresh output folder. This command performs no network writes.

```powershell
node transfer/rehearse.mjs "D:\Private\source.chess-private.json" "D:\Private\verified"
```

The verifier checks legal UCI sequences, mate/stalemate, room links, player references, puzzles and opt-outs. Unfinished rooms are archived so clocks and queues cannot start on their own. Archived campaigns get negative internal IDs, with the UUID mapping in chess_legacy. Delivery failure and explicit blocking are different statuses. The source does not provide exact opt-out timestamps. Old guest records remain unlinked because session secrets are excluded. The converter stops if rating records, nonzero league state or pending mail require additional reconciliation.

### Isolated restore project

The regular build has no restore endpoint. To prepare a separate test app, run the following inside migration/ with the numeric bot ID of a **new test bot**. Use only its ID, never its token. The script refuses the original linked bot and an existing output folder.

```powershell
$testBotId = Read-Host "Numeric ID of a separate test bot"
node transfer/stage.mjs $testBotId
```

This only builds restore-stage/ locally. It does not copy the private archive, credentials or game handlers. The endpoint requires Telegram-verified owner identity and checks the actual bot ID via getMe. Use an empty database on an isolated bot. The offline tests cover SQLite and mock SDK calls. Live TGCloud validation of schema, payload size, endpoint context and browser file selection is pending.

For a separately authorized test deployment, link the generated folder only to that test bot and inspect CLI status before deployment. The platform may change the webhook on push. Apply the schema separately on the test bot. Open its Mini App as the owner and choose restore.chess-private.json from private storage. Do not use a production bot or a public file host. A retry must supply the identical file. Each chunk is checked against the destination. The importer requires an empty target on first use, refuses conflicting data, and seals a completed transfer. Keep the test bot private and remove the isolated restore endpoint after verification.

No source snapshot is current indefinitely. Before a production cutover, close the write gap and compare current subscription, blocking, room, profile and game totals. Do not use a stale snapshot to resume deliveries.

## Optional Windows assistant for an empty test bot

Use a fresh Telegram test bot in BotFather. Run in the migration folder of a clean checkout of this branch. The setup uses the pinned official TGCloud CLI and a new folder under restore-stage/. A project linked in a containing directory will cause the assistant to stop.

```powershell
npm.cmd ci --ignore-scripts
npm.cmd run test-bot
```

The assistant builds and runs tests before prompting. Only paste the **test bot CLI access token** into the official CLI hidden prompt. Do not supply the bot API token. Do not paste credentials into chat, arguments or the repository.

The assistant verifies the linked app against the known production ID, requires zero modules and revision zero, runs the local restore endpoint's identify action in TGCloud and asks for a local schema dry run. It requires an exact @username confirmation before publishing. Enter alone cancels. It rechecks the link and revision before push. It applies only safe database changes and prints another dry run for review. If the CLI cannot establish identity or a check fails, stop and inspect the output. Never force-push or bypass a failed check.

Only the isolated, owner-only restore app is staged. No game handlers, source database or private archive are sent by the assistant. After a successful test deployment, check the migration results and open the Mini App under the verified owner account. Private data upload requires a separate file selection and confirmation. Keep the local folder path for that bot. If interrupted after push, inspect that same project and its pending migration rather than repeating setup on a used bot.
