import { table, integer, text, index, unique, uniqueIndex, sql } from 'sdk/db';

export const subscribers = table('chess_subscribers', {
  chatId: integer('chat_id').primaryKey(),
  enabled: integer('enabled', { mode: 'boolean' }).notNull().default(true),
  name: text('name').notNull().default(''),
  username: text('username').notNull().default(''),
  blocked: integer('blocked').notNull().default(0),
  updated: integer('updated').notNull().default(0),
});
export const profiles = table('chess_profiles', {
  player: text('player').primaryKey(),
  code: text('code').notNull().unique(),
  name: text('name').notNull(),
  avatar: text('avatar').notNull().default(''),
  created: integer('created').notNull(),
  blocked: integer('blocked').notNull().default(0),
});
export const rooms = table('chess_rooms', {
  id: text('id').primaryKey(),
  white: text('white').notNull(),
  black: text('black').notNull().default(''),
  mode: text('mode').notNull(),
  rated: integer('rated').notNull().default(0),
  eloSeq: integer('elo_seq').notNull().default(0),
  seconds: integer('seconds').notNull(),
  increment: integer('increment').notNull(),
  created: integer('created').notNull(),
  result: text('result').notNull().default(''),
  version: integer('version').notNull().default(0),
  state: text('state').notNull(),
}, t => ({
  whiteIdx: index('chess_white_recent').on(t.white,t.created),
  blackIdx: index('chess_black_recent').on(t.black,t.created),
  ledger: uniqueIndex('chess_elo_seq').on(t.eloSeq).where(sql`elo_seq>0`),
  whiteElo: index('chess_white_elo').on(t.white,t.eloSeq),
  blackElo: index('chess_black_elo').on(t.black,t.eloSeq),
  oldWaiting: uniqueIndex('chess_waiting_pool').on(t.seconds,t.increment).where(sql`mode='match' AND black='' AND result=''`).deprecated('Rated and casual searches use separate queues'),
  waiting: uniqueIndex('chess_waiting_casual').on(t.seconds,t.increment).where(sql`mode='match' AND rated=0 AND black='' AND result=''`),
}));
export const friendships = table('chess_friendships', {
  id: integer('id').primaryKey({autoIncrement:true}),
  a: text('a').notNull(), b: text('b').notNull(),
  sender: text('sender').notNull(), accepted: integer('accepted').notNull().default(0),
}, t => ({pair: unique('chess_friend_pair').on(t.a,t.b)}));
export const solved = table('chess_solved', {
  player: text('player').notNull(), puzzle: text('puzzle').notNull(),
  created: integer('created').notNull(),
}, t => ({pair: unique('chess_solved_pair').on(t.player,t.puzzle)}));
export const runs = table('chess_runs', {
  id:text('id').primaryKey(),player:text('player').notNull(),mode:text('mode').notNull(),
  duration:integer('duration').notNull(),created:integer('created').notNull(),
  finished:integer('finished').notNull().default(0),score:integer('score').notNull().default(0),
  version:integer('version').notNull().default(0),state:text('state').notNull(),
},t=>({active:uniqueIndex('chess_one_active_run').on(t.player).where(sql`finished=0`)}));
export const medals=table('chess_medals',{
  player:text('player').notNull(),key:text('key').notNull(),created:integer('created').notNull(),
},t=>({pair:unique('chess_medal_pair').on(t.player,t.key)}));
export const analysis=table('chess_analysis',{
  room:text('room').notNull(),ply:integer('ply').notNull(),data:text('data').notNull(),
},t=>({pair:unique('chess_analysis_pair').on(t.room,t.ply)}));
export const events=table('chess_events',{
 id:integer('id').primaryKey({autoIncrement:true}),actor:text('actor').notNull(),kind:text('kind').notNull(),
 target:text('target').notNull(),detail:text('detail').notNull(),created:integer('created').notNull(),
});
export const broadcasts=table('chess_broadcasts',{
 id:integer('id').primaryKey(),body:text('body').notNull(),created:integer('created').notNull(),
 status:text('status').notNull(),
});
export const deliveries=table('chess_deliveries',{
 campaign:integer('campaign').notNull(),chat:integer('chat').notNull(),status:text('status').notNull(),
 updated:integer('updated').notNull(),detail:text('detail').notNull(),
},t=>({pair:unique('chess_delivery_pair').on(t.campaign,t.chat)}));

// Read-only legacy records, never consulted by matchmaking or delivery workers.
export const legacy = table('chess_legacy', {
  key:text('key').primaryKey(), data:text('data').notNull(),
});
export const transfer = table('chess_transfer', {
  id:integer('id').primaryKey(), manifest:text('manifest').notNull(),
  cursor:integer('cursor').notNull(), complete:integer('complete').notNull(),
});
