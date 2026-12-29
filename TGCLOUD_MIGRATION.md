# Chessgame → Telegram Serverless (staged migration)

**Status:** preparation only; not deployed. This branch deliberately does not modify the Django app, the production database, or the Render configuration.

## Why this is a rewrite

The running backend is Django 5.2 + python-chess + PostgreSQL (Neon), with Channels WebSocket notifications. TGCloud runs plain JavaScript modules in a restricted V8 sandbox: no Python, filesystem, Node.js server, or arbitrary npm packages at runtime. Existing `game/static/nex/chess.js` is a browser asset; its suitability for TGCloud backend imports must be tested. Do not assume direct compatibility.

Chessgame's HTTP API is the authority for moves and clocks; WebSockets only announce changes. A replacement can use verified TGCloud endpoints for gameplay operations and a polling/refresh strategy for notifications if WebSockets are unavailable, but performance must be measured.

## Initial staged modules

- `migration/tgcloud/handlers/message.js`: private-chat `/start`, `/subscribe`, `/unsubscribe` with opt-out preservation; broadcast intentionally not implemented.
- `migration/tgcloud/schema.js`: *new, empty* subscribers table. **Does not import any existing subscribers.** Never run production broadcasts before importing preferences.
- `migration/tgcloud/endpoints/whoAmI.js`: proves trusted TGCloud Mini App user context without a bot token in the client.

These files are staged under `migration/` specifically so they cannot accidentally be deployed by an unrelated app. The actual linked TGCloud scaffold is the user's local `Chess_gameebot` project; it has its own `tgcloud.jsonc` and local access credentials. **Do not commit tokens, `.tgcloud/`, or a production database dump.**

## Next work, in order

1. Take a tested snapshot/restore point of the original Neon PostgreSQL database. Record subscribers' disabled preferences and campaign/delivery audit history.
2. Inventory all Django API routes from `config/urls.py`, all Django models from `game/models.py` and `broadcasts/models.py`, all front-end URL calls in `game/static/nex/app.js`, plus the auth/session model.
3. Design TGCloud tables, room transitions and transactional move handling. Verify engine/legal-move behavior, clocks, simultaneous moves and reconciliation with existing Django logic.
4. Rewire a *copy* of the existing front-end to `Telegram.WebApp.Serverless.call(...)`, rather than shipping the original Django `/api/...` calls unchanged. Preserve styles, assets, language and audio. Configure static hosting and check maximum asset size and browser loading.
5. Implement authenticated admin endpoints separately. Preserve owner checks, notification opt-out, broadcast approval and delivery records; do not mistake temporary delivery failures for blocks.
6. Import production data through a verified repeatable migration, test counts/checksums and privacy, then cut over only after parallel testing and a rollback plan.

## Testing the staged bot safely

After making a backup of the local TGCloud scaffold and verifying that **the bot is not serving production users**, copy the three staged files into the corresponding directories in that scaffold. Then:

```powershell
cd Chess_gameebot
npx.cmd tgcloud status
npx.cmd tgcloud push
npx.cmd tgcloud status
```

Review pending schema changes and only run `npx.cmd tgcloud migrate` if you intend to create the *new empty subscribers table*. Remember that `push` replaces the cloud module set with what is in the current scaffold and may remove other deployed modules. **Do not perform this on the live production bot yet.**

Before serving anyone or enabling broadcasting, import existing opt-outs and finish the rest of the API. The current starter is not a complete Chessgame migration.

Official API: https://core.telegram.org/bots/serverless/

## SDK reference review (29 December 2026)
The supplied SDK reference confirms handler payloads, verified endpoint context, schema types, explicit conflict targets and async query methods. Push does not apply schema changes; migrate does. Foreign keys are unsupported. No database transaction API or WebSocket API is documented; use conditional writes and verify concurrency before porting gameplay. Background tasks run at most once without automatic retries, so persist delivery progress and reconcile interrupted batches. CLI dry-run flag is not established by the supplied reference. Runtime testing remains pending.
