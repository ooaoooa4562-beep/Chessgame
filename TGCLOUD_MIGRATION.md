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

## Behavior to verify on an isolated test bot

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
