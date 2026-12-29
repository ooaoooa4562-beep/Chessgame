import {db,EndpointError} from 'sdk';
import {sql} from 'sdk/db';
import {replay,uci,applyMove,side,flag} from './rules.js';

const values={p:100,n:320,b:330,r:500,q:900,k:0};
function evaluate(m){
  if(m.san.endsWith('#'))return 30000;
  const center=s=>7-Math.abs(2*s.charCodeAt(0)-201)-Math.abs(2*Number(s[1])-9);
  return (values[m.captured]||0)+(m.promotion?values[m.promotion]-100:0)
    +(m.san.endsWith('+')?18:0)+(m.san.startsWith('O-O')?45:0)
    +(m.piece==='k'?-1:2)*(center(m.to)-center(m.from))
    +(m.piece==='p'?5:0);
}
// Bounded tactical search. Use verbose legal moves to preserve SAN and promotions.
export function search(b,deep){
  const choices=b.moves({verbose:true}).map(m=>({move:uci(m),san:m.san,score:evaluate(m),pv:[m.san]}));
  if(deep)for(const c of choices){
    if(c.score===30000)continue;
    b.move(c.move);
    const replies=b.moves({verbose:true});
    let best=null;
    for(const reply of replies)if(!best||evaluate(reply)>evaluate(best))best=reply;
    if(best){c.score-=evaluate(best);c.pv.push(best.san)}
    else c.score=0;
    b.undo();
  }
  return choices.sort((a,b)=>b.score-a.score);
}
export function botTurn(r,b){
  if(r.result||r[side(b)]!=='engine')return;
  const options=search(b,r.difficulty>=40);
  const count=Math.max(1,Math.ceil(options.length*Math.max(0,80-r.difficulty)/100));
  const choice=options[0].score===30000?options[0]:options[Math.floor(Math.random()*count)];
  const now=Date.now();
  if(!flag(r,b,now))applyMove(r,b,choice.move,now);
}
export async function review(r,verb,input,uid){
  if(!r.result||r.result==='aborted')throw new EndpointError('Сначала заверши партию',{code:'CONFLICT'});
  if(verb==='analysis'){
    const rows=await db.all(sql`SELECT data FROM chess_analysis WHERE room=${r.id} ORDER BY ply`);
    return {items:rows.map(x=>JSON.parse(x.data)),available:true};
  }
  const ply=input.ply;
  if(!Number.isInteger(ply)||ply<1||ply>r.line.length)throw new EndpointError('Неверный номер хода',{code:'INVALID'});
  if(await db.get(sql`SELECT id FROM chess_rooms WHERE rated=1 AND result='' AND (white=${uid} OR black=${uid}) LIMIT 1`))
    throw new EndpointError('Сначала заверши рейтинговую партию',{code:'CONFLICT'});
  const {b}=replay(r.line.slice(0,ply-1));
  const old=await db.get(sql`SELECT data FROM chess_analysis WHERE room=${r.id} AND ply=${ply}`);
  const cached=old?JSON.parse(old.data):null;
  if(verb==='retry'||verb==='retry/move'){
    if(!cached)throw new EndpointError('Сначала выполни анализ',{code:'CONFLICT'});
    if(verb==='retry')return {fen:b.fen(),legal:b.moves({verbose:true}).map(uci)};
    if(input.move!==cached.best_uci)return {correct:false,message:'Попробуй ещё раз'};
    b.move(input.move);return {correct:true,fen:b.fen(),message:'Верно!'};
  }
  const deep=verb==='analysis/deep';
  if(cached&&(!deep||cached.deep))return cached;
  const list=search(b,deep),best=list[0],played=list.find(x=>x.move===r.line[ply-1]);
  const loss=Math.max(0,best.score-played.score);
  b.move(played.move);
  const material=b.board().flat().reduce((n,p)=>p?n+values[p.type]*(p.color==='w'?1:-1):n,0);
  const item={ply,deep,depth:deep?2:1,best:best.san,best_uci:best.move,pv:best.pv,
    white_cp:b.isCheckmate()?(b.turn()==='b'?30000:-30000):material,loss,
    accuracy:Math.round(100*Math.exp(-loss/350)),classification:loss>=300?'Blunder':loss>=120?'Mistake':loss>=50?'Inaccuracy':loss?'Good':'Best'};
  await db.run(sql`INSERT INTO chess_analysis(room,ply,data) VALUES(${r.id},${ply},${JSON.stringify(item)})
    ON CONFLICT(room,ply) DO UPDATE SET data=excluded.data WHERE json_extract(chess_analysis.data,'$.deep')=0`);
  return item;
}
