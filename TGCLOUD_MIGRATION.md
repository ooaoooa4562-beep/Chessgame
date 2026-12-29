# Chessgame → Telegram Serverless (draft)

This branch is a functional migration preview, **not a production replacement**. Render, Django, the existing database, and the main branch remain untouched.

## Local checks (Windows PowerShell / VS Code)

Clone or fetch the migration branch, then at its repository root:

```powershell
git fetch origin
git switch migration/telegram-serverless
cd migration
node --version
npm.cmd run build
npm.cmd test
```

Node.js 22.13+ is required. The build copies the existing Mini App assets, renders the former Django template, creates a 50-puzzle catalog, and generates the server-side chess.js dependency from the repository's licensed copy. Do not commit generated files. The project is based on the supplied TGCloud SDK, AGENTS.md and static configuration; it contains no bot tokens.

## Implemented in the preview

- Platform-verified Telegram identity via endpoint context (not client-supplied identity).
- SQLite schema and server-authoritative legal moves; optimistic version checks, casual matching and friend rooms, clocks, rematches, PGN and consent-gated spectators.
- Profiles, friendships, daily puzzles, Rush and Survival challenge sessions.
- Bot commands /start, /subscribe, /unsubscribe, /notifications and known-user block/unblock updates.
- Existing Mini App layout/assets with the Serverless RPC adapter and HTTP-style polling rather than WebSocket; offline local play retained.

Local tests use Node SQLite and an SDK contract double, not the actual hosted runtime. The build and frontend JS syntax were checked with source fixtures; full asset/device/browser and live Telegram tests remain pending.

## Remaining before production

- Stockfish execution/analysis needs a runtime-compatible engine; native subprocesses cannot be assumed on TGCloud. Rated games, rating ledger, leagues, medals and complete admin features are not migrated.
- Broadcast and notification history, scheduled delivery, complete subscriber status tracking, guest online sessions, live presence, payment/archive integration and full historical import are not migrated.
- Existing Neon records, opt-outs, historical games and ratings must be exported read-only, backed up, mapped and reconciled on a separate test bot before any cutover. Do not silently replace the production database. Verify puzzle identity and progress parity.
- Validate every Mini App navigation, static resource, audio, clocks and concurrency on a dedicated test bot. The preview intentionally disables some unsupported controls; other unmigrated routes return explicit errors.
- Verify the actual CLI and SDK against an isolated test bot, including SQLite schema setup and static asset limits. No production push, webhook change, Render shutdown or merge is authorized by this preview.

Keep PR #3 in draft until the above is completed and reviewed.
