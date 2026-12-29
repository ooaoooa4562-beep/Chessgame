import {standing,tiers,thisWeek,medals} from './competition.js';
import {db} from 'sdk';
import {sql} from 'sdk/db';
import {fail,validId,ownRooms,active,OWNER} from './game.js';
import {Chess} from './chess.js';
import {puzzles} from './puzzle-data.js';
import {uci} from './rules.js';
import {activeRun,solvedKeys} from './challenges.js';

export async function friends(p){
  const rows=await db.all(sql`SELECT f.id,f.sender,f.accepted,p.name FROM chess_friendships f
    JOIN chess_profiles p ON p.player=CASE WHEN f.a=${p.player} THEN f.b ELSE f.a END
    WHERE f.a=${p.player} OR f.b=${p.player} ORDER BY f.id DESC LIMIT 200`);
  return {items:rows.map(r=>({id:r.id,name:r.name,status:r.accepted?'accepted':r.sender===p.player?'outgoing':'incoming'}))};
}
export async function friendship(p,id,action,input){
  if(action==='request'){
    if(!validId(input.code))fail('Неверный код друга');
    const target=await db.get(sql`SELECT player FROM chess_profiles WHERE code=${input.code} AND blocked=0`);
    if(!target||target.player===p.player)fail('Игрок не найден');
    const [a,b]=[p.player,target.player].sort();
    const result=await db.run(sql`INSERT INTO chess_friendships(a,b,sender,accepted) VALUES(${a},${b},${p.player},0) ON CONFLICT(a,b) DO NOTHING`);
    if(!result.rowsAffected)fail('Заявка или дружба уже существует','CONFLICT');
    return {ok:true};
  }
  if(!/^\d+$/.test(id)||!Number.isSafeInteger(Number(id)))fail('Неверный код');
  const n=Number(id);
  const f=await db.get(sql`SELECT * FROM chess_friendships WHERE id=${n} AND (a=${p.player} OR b=${p.player})`);
  if(!f)fail('Друг не найден','NOT_FOUND');
  if(action==='profile'){
    if(!f.accepted)fail('Нет доступа','FORBIDDEN');
    return publicProfile(await db.get(sql`SELECT * FROM chess_profiles WHERE player=${f.a===p.player?f.b:f.a}`),false);
  }
  if(input.action==='accept'){
    const result=await db.run(sql`UPDATE chess_friendships SET accepted=1 WHERE id=${n} AND accepted=0 AND sender<>${p.player} AND (a=${p.player} OR b=${p.player})`);
    if(!result.rowsAffected)fail('Недопустимое действие','CONFLICT');
  }else if(input.action==='remove')await db.run(sql`DELETE FROM chess_friendships WHERE id=${n} AND (a=${p.player} OR b=${p.player})`);
  else fail('Недопустимое действие');
  return {ok:true};
}
const score=(r,uid)=>r.result==='1/2-1/2'?'draw':r.result===(r.white===uid?'1-0':'0-1')?'win':'loss';
export async function publicProfile(p,own=true){
  if(!p)fail('Игрок не найден','NOT_FOUND');
  const games=await db.all(sql`SELECT id,white,black,mode,result,rated,json_extract(state,'$.ending') AS ending,
    json_extract(state,'$.white_name') AS white_name,json_extract(state,'$.black_name') AS black_name
    FROM chess_rooms WHERE (white=${p.player} OR black=${p.player}) AND mode NOT IN ('local','demo')
    AND result IN ('1-0','0-1','1/2-1/2') AND json_array_length(state,'$.line')>0
    AND coalesce(json_extract(state,'$.assisted'),0)=0 ORDER BY json_extract(state,'$.finished_at') DESC,created DESC`);
  const wins=games.filter(r=>score(r,p.player)==='win').length,draws=games.filter(r=>score(r,p.player)==='draw').length;
  const counts={};for(const r of games)counts[r.mode]=(counts[r.mode]||0)+1;
  let streak=0;for(const r of games){if(score(r,p.player)!=='win')break;streak++}
  const {n:friendCount}=await db.get(sql`SELECT count(*) AS n FROM chess_friendships WHERE accepted=1 AND (a=${p.player} OR b=${p.player})`);
  const solved=(await solvedKeys(p)).size;
  const rank=await standing(p.player),won=games.filter(r=>score(r,p.player)==='win');
  const mates=won.filter(r=>r.ending==='checkmate').length;
  const achievements=await medals(p.player,{games:games.length,wins,draws,friends:friendCount,puzzles:solved,
    rating:rank.peak,mates,black:won.filter(r=>r.black===p.player).length,rated:won.filter(r=>r.rated).length});
  return {name:p.name,avatar:p.avatar,played:games.length,wins,draws,losses:games.length-wins-draws,streak,solved,
    favorite:Object.keys(counts).sort((a,b)=>counts[b]-counts[a])[0]||null,friends:friendCount,
    recent:own?games.slice(0,5).map(r=>({id:r.id,opponent:r.white===p.player?r.black_name:r.white_name,score:score(r,p.player)})):[],
    achievements,ratings:rank.ratings,...(own?{code:p.code,peak:rank.peak,accuracy:null,analyzed:0,mates}:{})};
}
export async function dashboard(p){
  const s=await active(p),stats=await publicProfile(p);
  return {active:s?{id:s.id,fen:s.fen,last:s.last,mode:s.mode,waiting:s.waiting}:null,rating:stats.ratings.blitz,tier:tiers[thisWeek(await standing(p.player),Date.now()).tier],recent:stats.recent.map(x=>x.score),news:[]};
}
const daily=()=>puzzles[(Math.floor(Date.now()/86400000)+719163)%puzzles.length].id;
export async function puzzleList(p){
  const done=await solvedKeys(p);
  return {daily:daily(),items:puzzles.map(x=>{const b=new Chess(x.fen),ms=b.moves({verbose:true});return {
    id:x.id,title:'Мат в один · '+x.id.slice(-2),description:'Найди единственный ход, ставящий мат.',
    task:'Белые начинают и ставят мат.',fen:x.fen,legal:ms.map(uci),captures:ms.filter(m=>m.captured).map(uci),done:done.has(x.id),puzzle:true}})};
}
export async function puzzleAction(p,id,verb,input){
  if(await activeRun(p))fail('Сначала заверши испытание','CONFLICT');
  const x=puzzles.find(r=>r.id===id);if(!x)fail('Задача не найдена','NOT_FOUND');
  if(verb==='hint')return {square:x.solution.slice(0,2)};
  if(verb!=='move')fail('Недоступно');
  const b=new Chess(x.fen), m=b.moves({verbose:true}).find(m=>uci(m)===input.move);
  if(!m)fail('Недопустимый ход');
  b.move(m.lan);
  if(!b.isCheckmate())return {correct:false,message:'Попробуй другой ход.'};
  await db.run(sql`INSERT INTO chess_solved(player,puzzle,created) VALUES(${p.player},${id},${Date.now()}) ON CONFLICT(player,puzzle) DO NOTHING`);
  return {correct:true,fen:b.fen(),message:'Мат! Задача решена.',daily:id===daily()?new Date().toISOString().slice(0,10):null};
}
export async function notificationStats(p){
  if(p.player!==OWNER)fail('Нет доступа','FORBIDDEN');
  const totals=await db.get(sql`SELECT (SELECT count(DISTINCT chat) FROM chess_deliveries WHERE status='failed') AS failed,count(*) AS total,coalesce(sum(enabled=1 AND blocked=0),0) AS subscribed,
    coalesce(sum(enabled=0),0) AS unsubscribed,coalesce(sum(blocked=1),0) AS blocked FROM chess_subscribers`);
  return totals;
}
