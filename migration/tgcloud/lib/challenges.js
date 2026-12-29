import {db} from 'sdk';
import {sql} from 'sdk/db';
import {Chess} from './chess.js';
import {puzzles} from './puzzle-data.js';
import {uci} from './rules.js';
import {fail,uuid,validId} from './game.js';
const decode=row=>row?{...JSON.parse(row.state),version:row.version}:null;
const lookup=new Map(puzzles.map(p=>[p.id,p]));
const modes=[['rush',180],['rush',300],['survival',0]];
async function save(r){
  const prev=r.version,next={...r,version:prev+1};
  const n=await db.run(sql`UPDATE chess_runs SET finished=${r.finished?1:0},score=${r.score},state=${JSON.stringify(next)},version=${next.version} WHERE id=${r.id} AND version=${prev}`);
  return n.rowsAffected===1;
}
function expired(r,now){return r.mistakes>=3||r.cursor>=r.order.length||r.deadline!==null&&now>=r.deadline}
function payload(r){
  const x=!r.finished?lookup.get(r.order[r.cursor]):null;
  const b=x?new Chess(x.fen):null,ms=b?b.moves({verbose:true}):[];
  return {id:r.id,mode:r.mode,duration:r.duration,score:r.score,mistakes:r.mistakes,cursor:r.cursor,finished:r.finished,
    remaining:r.deadline===null?null:Math.max(0,(r.deadline-Date.now())/1000),
    item:x?{id:x.id,title:'Задача '+(r.cursor+1),description:'Найди мат в один ход.',task:'Белые начинают и ставят мат.',fen:x.fen,legal:ms.map(uci),captures:ms.filter(m=>m.captured).map(uci)}:null};
}
export async function runAction(p,id,verb,input={}){
  if(!validId(id))fail('Попытка не найдена','NOT_FOUND');
  for(let i=0;i<6;i++){
    const r=decode(await db.get(sql`SELECT state,version FROM chess_runs WHERE id=${id} AND player=${p.player}`));
    if(!r)fail('Попытка не найдена','NOT_FOUND');
    if(r.finished)return payload(r);
    if(expired(r,Date.now())||verb==='stop'){r.finished=true;if(await save(r))return payload(r);continue}
    if(verb==='get')return payload(r);
    if(verb!=='move')fail('Недоступно');
    if(input.cursor!==r.cursor)fail('Задача уже изменилась','CONFLICT');
    const x=lookup.get(r.order[r.cursor]),b=new Chess(x.fen),m=b.moves({verbose:true}).find(m=>uci(m)===input.move);
    if(!m)fail('Недопустимый ход');
    const correct=uci(m)===x.solution;
    const record=correct&&!await db.get(sql`SELECT id FROM chess_runs WHERE player=${p.player} AND mode=${r.mode} AND duration=${r.duration} AND score>${r.score} LIMIT 1`);
    if(correct){r.score++;r.solved.push(x.id)}else r.mistakes++;
    r.cursor++;r.finished=expired(r,Date.now());
    if(await save(r))return {...payload(r),correct,record};
  }
  fail('Задача уже изменилась','CONFLICT');
}
export async function activeRun(p){
  const r=decode(await db.get(sql`SELECT state,version FROM chess_runs WHERE player=${p.player} AND finished=0 LIMIT 1`));
  if(!r)return null;
  const s=await runAction(p,r.id,'get');return s.finished?null:s;
}
export async function startRun(p,input){
  const mode=input.mode,duration=mode==='survival'?0:input.duration;
  if(!modes.some(([m,d])=>m===mode&&d===duration))fail('Неизвестный режим');
  for(let i=0;i<5;i++){
    const existing=await activeRun(p);if(existing)return existing;
    // Use SQLite random ordering of a fixed JSON array, generated on the server.
    const rows=await db.all(sql`SELECT value FROM json_each(${JSON.stringify(puzzles.map(x=>x.id))}) ORDER BY random()`);
    const now=Date.now(),id=await uuid(),r={id,mode,duration,deadline:duration?now+duration*1000:null,
      order:rows.map(x=>x.value),cursor:0,score:0,mistakes:0,solved:[],finished:false,version:0};
    const result=await db.run(sql`INSERT INTO chess_runs(id,player,mode,duration,created,finished,score,version,state)
      VALUES(${id},${p.player},${mode},${duration},${now},0,0,0,${JSON.stringify(r)}) ON CONFLICT DO NOTHING`);
    if(result.rowsAffected)return payload(r);
  }
  fail('Повтори попытку','CONFLICT');
}
export async function records(p){
  const running=await activeRun(p),result=[];
  for(const [mode,duration] of modes){
    const {best}=await db.get(sql`SELECT coalesce(max(score),0) AS best FROM chess_runs WHERE player=${p.player} AND mode=${mode} AND duration=${duration}`);
    result.push({mode,duration,best});
  }
  return {records:result,active:running};
}
export async function solvedKeys(p){
  const rows=await db.all(sql`SELECT puzzle AS id FROM chess_solved WHERE player=${p.player}
   UNION SELECT value AS id FROM chess_runs,json_each(chess_runs.state,'$.solved') WHERE player=${p.player}`);
  return new Set(rows.map(r=>r.id));
}
