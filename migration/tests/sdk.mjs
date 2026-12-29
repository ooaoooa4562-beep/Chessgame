// Local test double: SQLite executes the exact parameterized SQL used by TGCloud.
// Not a V8 isolate or network test.
import {DatabaseSync} from 'node:sqlite';
export const sqlite=new DatabaseSync(':memory:');
sqlite.exec(`
CREATE TABLE chess_profiles(player TEXT PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL, avatar TEXT NOT NULL, created INTEGER NOT NULL, blocked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE chess_rooms(id TEXT PRIMARY KEY,white TEXT NOT NULL,black TEXT NOT NULL,mode TEXT NOT NULL,rated INTEGER NOT NULL DEFAULT 0,elo_seq INTEGER NOT NULL DEFAULT 0,seconds INTEGER NOT NULL,increment INTEGER NOT NULL,created INTEGER NOT NULL,result TEXT NOT NULL,version INTEGER NOT NULL,state TEXT NOT NULL);
CREATE UNIQUE INDEX chess_elo_seq ON chess_rooms(elo_seq) WHERE elo_seq>0;
CREATE UNIQUE INDEX chess_waiting_casual ON chess_rooms(seconds,increment) WHERE mode='match' AND rated=0 AND black='' AND result='';
CREATE TABLE chess_friendships(id INTEGER PRIMARY KEY AUTOINCREMENT,a TEXT NOT NULL,b TEXT NOT NULL,sender TEXT NOT NULL,accepted INTEGER DEFAULT 0,UNIQUE(a,b));
CREATE TABLE chess_solved(player TEXT,puzzle TEXT,created INTEGER,UNIQUE(player,puzzle));
CREATE TABLE chess_runs(id TEXT PRIMARY KEY,player TEXT NOT NULL,mode TEXT NOT NULL,duration INTEGER NOT NULL,created INTEGER NOT NULL,finished INTEGER NOT NULL,score INTEGER NOT NULL,version INTEGER NOT NULL,state TEXT NOT NULL);
CREATE UNIQUE INDEX chess_one_active_run ON chess_runs(player) WHERE finished=0;
CREATE TABLE chess_subscribers(chat_id INTEGER PRIMARY KEY,enabled INTEGER,name TEXT,username TEXT,blocked INTEGER,updated INTEGER);
`);
export function sql(parts,...values){return {query:parts.join('?'),values};}
const statement=q=>sqlite.prepare(q.query);
export const db={
 async get(q,args){if(typeof q==='string')return sqlite.prepare(q).get(args);return statement(q).get(...q.values)||null},
 async all(q,args){if(typeof q==='string')return sqlite.prepare(q).all(args);return statement(q).all(...q.values)},
 async run(q,args){if(typeof q==='string')return {rowsAffected:Number(sqlite.prepare(q).run(args).changes)};if(/ RETURNING /i.test(q.query)){const rows=statement(q).all(...q.values);return {rows,rowsAffected:rows.length}}const r=statement(q).run(...q.values);return {rowsAffected:Number(r.changes)}},
};
export class EndpointError extends Error{constructor(message,parameters){super(message);this.parameters=parameters}}
export const sent=[];
export const api={async getMe(){return {username:'test_chess_bot'}},async sendMessage(input){sent.push(input);return {message_id:sent.length}}};
sqlite.exec('CREATE TABLE chess_medals(player TEXT,key TEXT,created INTEGER,UNIQUE(player,key))');
sqlite.exec('CREATE TABLE chess_analysis(room TEXT,ply INTEGER,data TEXT,UNIQUE(room,ply))');
sqlite.exec(`
 CREATE TABLE chess_events(id INTEGER PRIMARY KEY AUTOINCREMENT,actor TEXT,kind TEXT,target TEXT,detail TEXT,created INTEGER);
 CREATE TABLE chess_broadcasts(id INTEGER PRIMARY KEY,body TEXT,created INTEGER,status TEXT);
 CREATE TABLE chess_deliveries(campaign INTEGER,chat INTEGER,status TEXT,updated INTEGER,detail TEXT,UNIQUE(campaign,chat));
`);
export const queued=[];
export const tasks={async enqueue(name,input,options){queued.push({name,input,options})}};
sqlite.exec(`
 CREATE TABLE chess_legacy(key TEXT PRIMARY KEY,data TEXT NOT NULL);
 CREATE TABLE chess_transfer(id INTEGER PRIMARY KEY,manifest TEXT NOT NULL,cursor INTEGER NOT NULL,complete INTEGER NOT NULL);
`);
