# NEX Chess 1.0 beta
Telegram Mini App: Django, python-chess, Stockfish and PostgreSQL.

See [DEPLOY.md](DEPLOY.md) for Render, Neon and BotFather configuration.

Includes local chess, online rooms, automatic matchmaking, computer play, timers and game history. Polling is used for synchronization. Not yet deployed or end-to-end tested.

1.2 beta adds private player profiles, friend requests by code, earned medals, interactive lessons, draw offers and consensual rematches.

## 2.0 alpha (stage 1)
Adds optional rated Telegram matchmaking, four Elo pools (800, K=32), idempotent rating history, increment and custom clocks, persistent medals, 50 generated and validated mate-in-one endgames, daily puzzle, replay/PGN export, themes, drag input, sound and active game restoration. Rematches are unrated. Rating pools use base + 40 increments. No third-party artwork. HTTP polling remains; WebSockets, analysis, tournaments, Chess960, PGN import, premoves and browser/device QA are not yet complete. Synthetic endgames are educational, not games from a puzzle corpus. 

Stage 2 adds Django Channels notifications, reconnect and HTTP fallback, exact capture history and server-validated premoves. Single-process deployment uses an in-memory layer; REDIS_URL enables a shared layer. Docker build runs Django checks and tests before publishing. No Redis service purchased.

Stage 3: bounded Stockfish review of completed participant games. Analysis is per requested move, cached in PostgreSQL, with a single engine slot and 20 new move requests per minute. Evaluation uses 0.25 seconds/depth <=14; accuracy is approximate (100 * exp(-centipawn_loss/180)); Brilliant is a conservative sacrifice heuristic, not a Chess.com score; Missed denotes a mate score lost. Chart shows analyzed moves only, not fabricated values. Analysis is disabled for a player with an active rated match. No automatic whole-game heavy job is scheduled.

Nine bot difficulty presets: levels 7/8/9 are Кошмар, Непредсказуемый, Невозможный; Stockfish skill 19/20/20 with 1.1/1.8/3.0 second maximum search budgets. Level 9 has no explicit depth cap. Actual strength depends on hardware, time control and position. No human player imitation or calibrated Elo claim.

## 2.1 alpha
Puzzle Rush (3 or 5 minutes) and Survival (untimed) use server-owned shuffled unique positions, three mistakes maximum, personal records and durable runs. The current pool has 50 mate-in-one puzzles; clearing the pool ends a run. Retry an analyzed Inaccuracy/Mistake/Missed/Blunder against the cached Stockfish best move without altering the original match. Spectating is read-only, opt-in on both sides, unrated online games only. Eight weekly leagues award 3 points for a rated win, 1 for a draw, zero for a loss, with a published points threshold per tier; advance one tier on the first visit or rated result after a qualifying UTC week. No demotion; this is a threshold-based system, not Chess.com division matchmaking. Existing data retained by migration 0005.

## 2.1.1 audit
Fixes premature draw claims, timeout settlement, zero-move rating farming, strict malformed input handling, queue cancellation, matching serialization on PostgreSQL, theme square colors, promotion in training and premove, timeout recovery, spectator clock finalization and PGN name escaping. Regression tests cover castling/en passant, threefold claim, invalid JSON values, rating settlement and cancellation. A complete browser/Telegram/device test run is still required.

## 2.1.2 responsiveness
Pointer-up handles taps and drag/drop in one event path; keyboard activation remains supported. Visual prediction updates immediately with authoritative server confirmation and rollback/resync on rejection. Animations last 85ms without blocking input; piece nodes and move history are reused. Cached board and replay calculations and a lazy reusable Stockfish reduce repeated work. Strongest three search budgets remain unchanged. Real-device latency still needs verification.

## 2.1.3 Smooth Touch
Tap moves glide over 160ms; actual SVG piece follows pointer with requestAnimationFrame, with 130ms landing and 140ms return for invalid drops. Input remains non-blocking and optimistic server-validated. Drag is canceled on pointer cancellation, blur, board flip, position change or leaving game. Reduced-motion preference disables easing but preserves direct drag.

## 2.1.4 compositor board
Main-board pieces use transform-only positioning and 230ms compositor glides for every move. Pointer samples apply directly with cached board geometry and preserved grab offset. Unchanged polls skip board marker and UI reconstruction. Multiple missed frames animate in sequence; active drags survive an opponent move if the held piece is unchanged. Animation explicitly on/off follows the in-app preference; CSS transition fallback for WebViews. Telegram vertical swipe conflicts disabled when supported. Real-device FPS/latency not measured.

## 2.2.0 localization and quality of life
Russian, English and Latin-script Uzbek locale, stored on device. Interface, standard API messages, lessons, puzzle labels and league labels translated; chess notation and custom player names are preserved. New local preferences: coordinates, legal hints, last move, check, captured material, move list, haptics, animation speed, contrast, focus, low clock warning; connection status; history search, mode/result filters and favorites; PGN download, FEN copy, autoplay and study hints. No schema changes. Favorites/preferences are local only and limited to retrieved history. No hints in timed challenges via UI. Browser performance requires device verification.

## 2.2.1 NEX Strategy
Levels 1–6 evaluate multiple legal Stockfish candidates with distinct shallow depth caps and bounded score-loss tolerance. A deterministic positional layer considers development, center, king safety, pawn structure/passed pawns, piece pressure/defense and activity. Known mating lines and tactical evaluation take precedence. Levels 7–9 retain native Stockfish search and prior budgets. The bot-only UI describes the observed effect of the previous move, not hidden engine reasoning. No new database or paid API. Actual playing strength is not calibrated to Elo; short search budgets can miss tactics.

## 2.3.0 owner control center
Lessons retired (legacy progress retained in database; public routes removed); puzzles and challenges remain. Only signed Telegram initData for the fixed owner ID grants admin, expires after 24h. 32 bounded report views and matching CSV exports plus 25 targeted audited mutations/switches. CSV exports at most 1000 rows per request; list pages 50. No credentials/private friend codes exposed. Blocking is account-based, not device-based; cache invalidated after commit and expires after 30s. Mode switches affect new games/challenges; active games continue. Rated completed results are not editable. Admin controls use CSRF-protected POST with a reason and explicit confirmation. Device/browser and production authorization require verification.
Mode switches also apply to newly created rematches. Blocked accounts are excluded from matchmaking and cannot open new room WebSockets. No device-wide ban or forced alteration of rated results.

## 2.3.1 Arena redesign and private autoplay
Fixes report search by casting searchable foreign-key and scalar columns to text. Owner-only autoplay creates an isolated, unrated demo room with two engines and no human opponent; one legal ply per authenticated request, stale-ply guard, maximum 240 plies and .65s engine search budget. No normal room accepts autoplay. Demo games excluded from player achievements/statistics. Pause/leave/background stops requesting new steps; an in-flight move can finish. Responsive Chess.com-inspired layout with original NEX branding and assets. No pixel-identical copy. Browser verification required.
