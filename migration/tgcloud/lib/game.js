import {db,EndpointError} from 'sdk';
import {sql} from 'sdk/db';
import {replay, snapshot, flag, clocks, side, opposite, win, finish, applyMove, claim} from './rules.js';
export function fail(message,code='INVALID') { throw new EndpointError(message,{code}); }
export const OWNER='tg:8261666607';
const uuidPattern=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
export const validId=id=>typeof id==='string'&&uuidPattern.test(id);
export async function uuid(){
  // SQLite provides randomness; no assumption about Web Crypto in V8.
  const {id}=await db.get(sql`SELECT lower(hex(randomblob(16))) AS id`);
  return id.replace(/^(........)(....)(....)(....)(............)$/,'$1-$2-$3-$4-$5');
}
export async function identity(ctx){
  const user=ctx?.initData?.user;
  if(!Number.isSafeInteger(user?.id)||user.id<=0||user.is_bot)fail('Telegram authentication required','UNAUTHORIZED');
  return {player:'tg:'+user.id,name:String(user.first_name||'Игрок').replace(/\s+/g,' ').trim().slice(0,100)||'Игрок',avatar:''};
}
export async function profileFor(ctx){
  const p=await identity(ctx);
  const existing=await db.get(sql`SELECT * FROM chess_profiles WHERE player=${p.player}`);
  if(existing?.blocked)fail('Account restricted','FORBIDDEN');
  if(!existing)await db.run(sql`INSERT INTO chess_profiles(player,code,name,avatar,created,blocked)
      VALUES(${p.player},${await uuid()},${p.name},'',${Date.now()},0) ON CONFLICT(player) DO NOTHING`);
  else if(existing.name!==p.name)await db.run(sql`UPDATE chess_profiles SET name=${p.name} WHERE player=${p.player}`);
  const row=await db.get(sql`SELECT * FROM chess_profiles WHERE player=${p.player}`);
  if(!row||row.blocked)fail('Account restricted','FORBIDDEN');
  return row;
}
export const participant=(r,uid)=>r.white===uid||r.black===uid;
function decode(row){return row?{...JSON.parse(row.state),version:row.version}:null}
export async function readRoom(id){
  if(!validId(id))fail('Неверный код комнаты');
  return decode(await db.get(sql`SELECT state,version FROM chess_rooms WHERE id=${id}`));
}
async function insertRoom(r){
  const result=await db.run(sql`INSERT INTO chess_rooms(id,white,black,mode,seconds,increment,created,result,version,state)
   VALUES(${r.id},${r.white},${r.black},${r.mode},${r.seconds},${r.increment},${r.created},${r.result},0,${JSON.stringify(r)}) ON CONFLICT DO NOTHING`);
  return result.rowsAffected===1;
}
async function cas(r){
  const prev=r.version; const next={...r,version:prev+1};
  const result=await db.run(sql`UPDATE chess_rooms SET white=${r.white},black=${r.black},result=${r.result},
    state=${JSON.stringify(next)},version=${next.version} WHERE id=${r.id} AND version=${prev}`);
  if(result.rowsAffected!==1)return false;
  r.version=next.version; return true;
}
function makeRoom(id,p,mode,seconds,increment,now,black='',blackName=''){
  return {id,white:p.player,white_name:p.name,black,black_name:blackName,mode,seconds,increment,
    white_ms:seconds*1000,black_ms:seconds*1000,created:now,started:black?now:null,began_at:black?now:null,
    result:'',ending:'',finished_at:null,line:[],draw_by:'',rematch_by:'',rematch_room:'',
    watch_white:false,watch_black:false,version:0};
}
export async function newRoom(p,input){
  const {mode,seconds=300,increment=0}=input;
  if(input.rated===true||mode==='bot')fail('Рейтинг и Stockfish ещё не перенесены в TGCloud','NOT_MIGRATED');
  if(!['friend','local','match'].includes(mode)||input.grandmaster===true||
    !Number.isInteger(seconds)||seconds<0||seconds>10800||!Number.isInteger(increment)||increment<0||increment>60||(!seconds&&increment))fail('Неверные настройки');
  if(mode==='match'){
    // One atomic statement claims a waiting room via its revision. Retry contention.
    for(let i=0;i<5;i++){
      const candidate=decode(await db.get(sql`SELECT state,version FROM chess_rooms WHERE mode='match' AND black='' AND result=''
        AND seconds=${seconds} AND increment=${increment} AND white<>${p.player}
        AND white NOT IN (SELECT player FROM chess_profiles WHERE blocked=1) ORDER BY created LIMIT 1`));
      if(!candidate){
        const own=decode(await db.get(sql`SELECT state,version FROM chess_rooms WHERE mode='match' AND white=${p.player}
          AND black='' AND result='' AND seconds=${seconds} AND increment=${increment} LIMIT 1`));
        if(own)return snapshot(own,p.player);
        const now=Date.now(),r=makeRoom(await uuid(),p,mode,seconds,increment,now);
        if(await insertRoom(r))return snapshot(r,p.player,now);
        continue;
      }
      const now=Date.now();
      Object.assign(candidate,{black:p.player,black_name:p.name,started:now,began_at:now});
      if(await cas(candidate))return snapshot(candidate,p.player,now);
    }
    fail('Повтори поиск','CONFLICT');
  }
  const now=Date.now(),r=makeRoom(await uuid(),p,mode,seconds,increment,now,mode==='local'?p.player:'',mode==='local'?'Чёрные':'');
  if(!await insertRoom(r))fail('Повтори попытку','CONFLICT');
  return snapshot(r,p.player,now);
}
export async function joinRoom(p,id){
  for(let i=0;i<5;i++){
    const r=await readRoom(id);
    if(!r)fail('Комната не найдена','NOT_FOUND');
    if(participant(r,p.player))return snapshot(r,p.player);
    if(r.black||r.result||r.mode!=='friend')fail('Комната уже занята','CONFLICT');
    if((await db.get(sql`SELECT blocked FROM chess_profiles WHERE player=${r.white}`))?.blocked)fail('Account restricted','FORBIDDEN');
    const now=Date.now();Object.assign(r,{black:p.player,black_name:p.name,started:now,began_at:now});
    if(await cas(r))return snapshot(r,p.player,now);
  }
  fail('Позиция изменилась','CONFLICT');
}
async function ensureRematch(r){
  if(!r.rematch_room)return;
  const old=await readRoom(r.rematch_room);
  if(old)return;
  const swap=r.mode!=='local',now=Date.now();
  const next=makeRoom(r.rematch_room,{player:swap?r.black:r.white,name:swap?r.black_name:r.white_name},
    r.mode,r.seconds,r.increment,now,swap?r.white:r.black,swap?r.white_name:r.black_name);
  await insertRoom(next);
}
export async function roomAction(p,id,verb,input={}){
  const uid=p.player;
  for(let i=0;i<6;i++){
    const r=await readRoom(id);
    if(!r||!participant(r,uid))fail('Нет доступа','NOT_FOUND');
    const {b,frames}=replay(r.line),now=Math.max(Date.now(),r.started||0);
    if(flag(r,b,now)){if(!await cas(r))continue; if(!['get','replay','analysis'].includes(verb))fail('Партия завершена','CONFLICT');}
    if(verb==='get'){await ensureRematch(r);return snapshot(r,uid,now)}
    if(verb==='replay'){
      if(!r.result)fail('Сначала завершите партию','CONFLICT');
      const safe=s=>s.replace(/["\\\r\n]/g,' ').slice(0,100);
      b.header('Event','Chess','White',safe(r.white_name),'Black',safe(r.black_name),'Result',['1-0','0-1','1/2-1/2'].includes(r.result)?r.result:'*');
      return {frames,pgn:b.pgn()};
    }
    if(verb==='analysis'){
      if(!r.result)fail('Сначала завершите партию','CONFLICT');
      return {items:[],available:false};
    }
    if(verb==='rematch'){
      if(!r.result||r.result==='aborted')fail('Сначала завершите партию','CONFLICT');
      if(r.rematch_room){await ensureRematch(r);return snapshot(r,uid,now)}
      if((input.action==='offer'&&r.mode==='local')||(input.action==='accept'&&r.rematch_by&&r.rematch_by!==uid)){
        r.rematch_room=await uuid();r.rematch_by='';
      }else if(input.action==='offer'&&!r.rematch_by)r.rematch_by=uid;
      else if((input.action==='decline'&&r.rematch_by&&r.rematch_by!==uid)||(input.action==='cancel'&&r.rematch_by===uid))r.rematch_by='';
      else fail('Предложение изменилось','CONFLICT');
    } else {
      if(r.result)fail('Партия не активна','CONFLICT');
      if(verb==='resign'){
        Object.assign(r,clocks(r,b,now));
        finish(r,r.black?win(opposite(r.mode==='local'?side(b):r.white===uid?'white':'black')):'aborted',r.black?'resign':'cancelled',now);
      }else{
        if(!r.black)fail('Ожидание соперника','CONFLICT');
        if(verb==='move'||verb==='claim-draw'){
          if(r.mode!=='local'&&r[side(b)]!==uid)fail('Не ваш ход','FORBIDDEN');
          if(verb==='move'){
            if(input.ply!==r.line.length)fail('Позиция изменилась','CONFLICT');
            if(typeof input.move!=='string'||!applyMove(r,b,input.move,now))fail('Недопустимый ход');
            if(r.draw_by!==uid)r.draw_by='';
          }else{
            const why=claim(b);if(!why)fail('Нет основания требовать ничью');
            Object.assign(r,clocks(r,b,now));finish(r,'1/2-1/2',why,now);
          }
        }else if(verb==='draw'){
          if(input.action==='offer'&&r.mode==='local'){Object.assign(r,clocks(r,b,now));finish(r,'1/2-1/2','agreement',now)}
          else if(input.action==='offer'&&!r.draw_by)r.draw_by=uid;
          else if(input.action==='accept'&&r.draw_by&&r.draw_by!==uid){Object.assign(r,clocks(r,b,now));finish(r,'1/2-1/2','agreement',now)}
          else if((input.action==='decline'&&r.draw_by&&r.draw_by!==uid)||(input.action==='cancel'&&r.draw_by===uid))r.draw_by='';
          else fail('Предложение изменилось','CONFLICT');
        }else if(verb==='watch'){
          if(r.mode==='local'||typeof input.allow!=='boolean')fail('Недоступно');
          r[r.white===uid?'watch_white':'watch_black']=input.allow;
        }else fail('Функция ещё не перенесена','NOT_MIGRATED');
      }
    }
    if(await cas(r)){await ensureRematch(r);return snapshot(r,uid,now)}
  }
  fail('Позиция изменилась','CONFLICT');
}
export async function ownRooms(uid,limit=200){
  return (await db.all(sql`SELECT state,version FROM chess_rooms WHERE white=${uid} OR black=${uid} ORDER BY created DESC LIMIT ${limit}`)).map(decode);
}
export async function active(p){
  const rows=await db.all(sql`SELECT state,version FROM chess_rooms WHERE (white=${p.player} OR black=${p.player}) AND result='' ORDER BY created DESC LIMIT 10`);
  for(const row of rows){const r=decode(row),s=await roomAction(p,r.id,'get');if(!s.result)return s}
  return null;
}
export async function watch(p,id){
  const r=await readRoom(id);
  if(!r||participant(r,p.player)||!r.watch_white||!r.watch_black||r.result||r.mode==='local')fail('Нет доступа','NOT_FOUND');
  const now=Date.now(),{b}=replay(r.line);
  if(flag(r,b,now)){await cas(r);fail('Партия завершена','NOT_FOUND')}
  return snapshot(r,p.player,now,true);
}
export async function watchList(p){
  const rows=await db.all(sql`SELECT state,version FROM chess_rooms WHERE mode IN ('friend','match') AND result='' AND black<>'' AND white<>${p.player} AND black<>${p.player} ORDER BY created DESC LIMIT 100`);
  return {items:rows.map(decode).filter(r=>r.watch_white&&r.watch_black).map(r=>snapshot(r,p.player,Date.now(),true))};
}
