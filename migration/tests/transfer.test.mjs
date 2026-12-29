import './register.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {sqlite,api} from './sdk.mjs';
import {convert} from '../transfer/convert.mjs';
import {restore,batches} from '../transfer/importer.js';
import {mkdtempSync,rmSync,cpSync,existsSync,writeFileSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {pathToFileURL} from 'node:url';

const mock={get:(s,a)=>sqlite.prepare(s).get(a),run:(s,a)=>({rowsAffected:sqlite.prepare(s).run(a).changes})};
const date='2026-01-12T03:45:00Z',id='01234567-89ab-cdef-9876-0123456789ab';
function fixture(){
  return {format:'chess-neon-v1',captured:date,game_moderation:[],game_profile:[
    {player:'tg:1',name:'A',created:date,code:id,lessons:[]},
    {player:'tg:2',name:'B',created:date,code:'11234567-89ab-cdef-9876-0123456789ab',lessons:[]}],
    game_room:[{id,white:'tg:1',black:'tg:2',white_name:'A',black_name:'B',rated:false,mode:'friend',
      created:date,started:date,began_at:date,finished_at:date,moves:['e2e4','e7e5'],seconds:300,increment:0,
      result:'1/2-1/2',ending:'agreement',white_ms:300000,black_ms:300000,level:3,assisted:false}],
    game_friendship:[],game_leagueweek:[],game_rating:[],game_ratingchange:[],game_puzzleresult:[],
    game_puzzlerun:[],game_moveanalysis:[],game_medal:[],broadcasts_campaign:[{id,kind:'post',created:date,status:'done'}],
    broadcasts_subscriber:[{chat_id:1,enabled:false,created:date},{chat_id:2,enabled:true,created:date}],
    broadcasts_delivery:[{id:1,subscriber_id:2,status:'failed',failure:'blocked',campaign_id:id,updated:date}]};
}
test('only legal moves migrate, unfinished searches stay archived, no invented Elo',()=>{
  const x=fixture(); x.game_room[0].moves=['a1a7'];assert.throws(()=>convert(x));
  const y=fixture();y.game_room[0].result='';y.game_room[0].black='';y.game_room[0].moves=[];
  const data=convert(y);assert.equal(data.tables.rooms.length,0);assert.equal(data.checks.waiting,1);
  const z=fixture();z.game_rating.push({});assert.throws(()=>convert(z),/Elo/);
});
test('staging restore rejects occupied destination, enforces batch order, opt-outs, block and seal',async()=>{
  const d=convert(fixture()),chunks=batches(d);
  const manifest={counts:Object.fromEntries(Object.entries(d.tables).map(([k,v])=>[k,v.length])),batch:'a'.repeat(64)};
  const request=(action,extra={})=>restore(mock,{manifest,action,...extra});
  sqlite.exec("INSERT INTO chess_events(actor,kind,target,detail,created) VALUES('test','test','test','test',1)");
  await assert.rejects(request('open'),/not empty/);
  sqlite.exec('DELETE FROM chess_events');
  assert.equal((await request('open')).cursor,0);
  await assert.rejects(request('seal'));
  await assert.rejects(request('append',{...chunks[0],cursor:0,table:'untrusted'}));
  for(const [cursor,chunk] of chunks.entries())await request('append',{cursor,...chunk});
  assert.equal((await request('seal')).complete,true);
  await assert.rejects(request('append',{...chunks[0],cursor:0}));
  assert.equal(sqlite.prepare('SELECT count(*) n FROM chess_subscribers WHERE enabled=1 AND blocked=0').get().n,0);
  assert.equal(sqlite.prepare('SELECT status FROM chess_broadcasts').get().status,'archived');
  assert.equal(sqlite.prepare('SELECT count(*) n FROM chess_rooms').get().n,1);
});
test('isolated restore project rejects live bot, wrong bot and non-owner, has no messaging handlers',async t=>{
  const dir=mkdtempSync(path.join(tmpdir(),'chess-stage-'));
  t.after(()=>rmSync(dir,{recursive:true,force:true}));
  cpSync(new URL('../transfer/',import.meta.url),path.join(dir,'transfer'),{recursive:true});
  cpSync(new URL('../tgcloud/schema.js',import.meta.url),path.join(dir,'tgcloud/schema.js'));
  writeFileSync(path.join(dir,'package.json'),'{"type":"module"}');
  const stage=id=>execFileSync(process.execPath,['transfer/stage.mjs',id],{cwd:dir,stdio:'pipe'});
  assert.throws(()=>stage('8895800324'));
  stage('123456');assert.throws(()=>stage('123456'));
  assert.equal(existsSync(path.join(dir,'restore-stage/tgcloud/handlers')),false);
  const {default:endpoint}=await import(pathToFileURL(path.join(dir,'restore-stage/tgcloud/endpoints/restore.js')).href);
  const ctx=id=>({initData:{user:{id}}}),input={action:'identify'};
  await assert.rejects(endpoint(input,ctx(2)),e=>e.parameters.code==='FORBIDDEN');
  await assert.rejects(endpoint(input,ctx(8261666607)),e=>e.parameters.code==='WRONG_BOT');
  const old=api.getMe;
  try{api.getMe=async()=>({id:123456,username:'fixture'});assert.equal((await endpoint(input,ctx(8261666607))).id,123456)}
  finally{api.getMe=old}
});
