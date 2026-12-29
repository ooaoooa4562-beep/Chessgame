import { Chess } from './chess.js';

export const side = b => b.turn() === 'w' ? 'white' : 'black';
export const opposite = s => s === 'white' ? 'black' : 'white';
export const win = s => s === 'white' ? '1-0' : '0-1';
export const uci = m => m.from + m.to + (m.promotion || '');
export const category = (seconds,increment) => {
  const total = seconds + 40 * increment;
  return total < 180 ? 'bullet' : total < 600 ? 'blitz' : total < 1800 ? 'rapid' : 'classical';
};
export function replay(line) {
  const b = new Chess(), frames = [{fen:b.fen(),san:'Старт'}], captured = {white:[],black:[]};
  for (const move of line) {
    const m = b.move({from:move.slice(0,2),to:move.slice(2,4),promotion:move[4]});
    if (m.captured) captured[m.color==='w'?'white':'black'].push(m.color==='w'?m.captured:m.captured.toUpperCase());
    const paths = [move.slice(0,4)], rank = m.color === 'w' ? '1' : '8';
    if (m.flags.includes('k')) paths.push('h'+rank+'f'+rank);
    if (m.flags.includes('q')) paths.push('a'+rank+'d'+rank);
    // Enumerate actual checking pieces using chess.js attackers (not all checks are direct).
    const king = b.board().flat().find(p=>p?.type==='k'&&p.color===b.turn());
    const checkers = b.inCheck() && king ? b.attackers(king.square,m.color) : [];
    frames.push({fen:b.fen(),san:m.san,uci:move,paths,ply:frames.length,mover:m.piece,
      taken:m.captured||'',en_passant:m.flags.includes('e'),
      check_type:checkers.length>1?'double':checkers.length?(checkers.includes(m.to)||m.flags.includes('k')||m.flags.includes('q')?'direct':'discovered'):''});
  }
  return {b,frames,captured};
}
export function finish(r,result,ending,now) {
  if (!r.result) Object.assign(r,{result,ending,finished_at:now,draw_by:''});
}
export function clocks(r,b,now) {
  const values={white_ms:r.white_ms,black_ms:r.black_ms};
  if (r.started!==null && r.seconds && !r.result && r.black) {
    const k=side(b)+'_ms';
    values[k]=Math.max(0,values[k]-Math.max(0,now-r.started));
  }
  return values;
}
// For flag fall, distinguish a demonstrably bare king or dead position.
// More subtle FIDE possible-mate cases are not certified; see migration notes.
export function flag(r,b,now) {
  if (r.result||!r.black||!r.seconds||r.started===null) return false;
  const c=clocks(r,b,now), loser=side(b), winner=opposite(loser);
  if (c[loser+'_ms']>0) return false;
  const when=r.started+r[loser+'_ms'];
  const bare=b.board().flat().every(p=>!p||p.color!==winner[0]||p.type==='k');
  Object.assign(r,c); finish(r,bare||b.isInsufficientMaterial()?'1/2-1/2':win(winner),'timeout',when);
  return true;
}
export function claim(b) {
  if(b.isThreefoldRepetition()||b.isDrawByFiftyMoves()) return b.isThreefoldRepetition()?'threefold_repetition':'fifty_moves';
  for(const m of b.moves({verbose:true})){
    b.move(m.lan);
    const why=b.isThreefoldRepetition()?'threefold_repetition':b.isDrawByFiftyMoves()?'fifty_moves':'';
    b.undo();
    if(why)return why;
  }
  return '';
}
export function applyMove(r,b,move,now) {
  const selected=b.moves({verbose:true}).find(m=>uci(m)===move);
  if(!selected)return false;
  Object.assign(r,clocks(r,b,now));
  if(r.seconds)r[side(b)+'_ms']+=r.increment*1000;
  b.move(selected.lan); r.line.push(move); r.started=now;
  if(b.isCheckmate())finish(r,win(opposite(side(b))),'checkmate',now);
  else if(b.isStalemate())finish(r,'1/2-1/2','stalemate',now);
  else if(b.isInsufficientMaterial())finish(r,'1/2-1/2','insufficient_material',now);
  else if(Number(b.fen().split(' ')[4])>=150)finish(r,'1/2-1/2','seventyfive_moves',now);
  else if(b.isThreefoldRepetition()){
    const {frames}=replay(r.line);
    const key=b.fen().split(' ').slice(0,4).join(' ');
    if(frames.filter(f=>f.fen.split(' ').slice(0,4).join(' ')===key).length>=5)finish(r,'1/2-1/2','fivefold_repetition',now);
  }
  return true;
}
export function snapshot(r,uid,now=Date.now(),spectator=false){
  const {b,frames,captured}=replay(r.line),color=r.white===uid?'white':r.black===uid?'black':'';
  const can_move=r.mode!=='demo'&&!spectator&&!r.result&&!!r.black&&(r.mode==='local'||color===side(b));
  const legal=can_move?b.moves({verbose:true}):[];
  return {id:r.id,fen:b.fen(),turn:side(b),color:spectator?'':color,
    white:r.white_name,black:r.black_name,waiting:!r.black,mode:r.mode,
    level:r.difficulty||3,difficulty:r.difficulty??null,unreal:r.difficulty===200,bot_goal:'',legal:legal.map(uci),
    captures:legal.filter(m=>m.captured).map(uci),frames:frames.slice(1).slice(-2),
    can_move,claim_draw:can_move&&!!claim(b),moves:frames.slice(1).map(f=>f.san),captured,
    last:r.line.at(-1)||'',check:b.inCheck(),result:r.result,ending:r.ending,
    coach_allowed:!!r.coach_allowed,assisted:!!r.assisted,grandmaster:false,
    coach_invite:!spectator&&r.mode==='friend'&&!!r.black&&r[opposite(color)]==='tg:8261666607',
    watch_allowed:!spectator&&!!r['watch_'+color],watch_public:!!(r.watch_white&&r.watch_black),
    ...clocks(r,b,now),seconds:r.seconds,increment:r.increment,rated:!!r.rated,
    category:category(r.seconds,r.increment),people:Object.fromEntries(['white','black'].filter(k=>r[k]&&r.rated).map(k=>{
      const change=r.ledger?.[k];
      return [k,{avatar:'',rating:change?.after??r.initial[k],delta:change?change.after-change.before:null}];
    })),duration_ms:r.finished_at!==null&&r.began_at!==null?r.finished_at-r.began_at:null,
    draw_offer:!spectator&&r.draw_by&&!r.result?(r.draw_by===uid?'mine':'incoming'):'',
    rematch_offer:!spectator&&r.rematch_by&&!r.rematch_room?(r.rematch_by===uid?'mine':'incoming'):'',
    rematch_room:spectator?'':r.rematch_room};
}
