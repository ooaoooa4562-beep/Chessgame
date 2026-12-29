import {Chess} from '../tgcloud/lib/chess.js';
import {puzzles} from '../tgcloud/lib/puzzle-data.js';
import {keys,layout} from './layout.js';
const known=new Set(puzzles.map(p=>p.id));
const uuid=x=>typeof x==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(x);
function check(ok,context){if(!ok)throw Error('Invalid snapshot: '+context)}
function time(x){
  if(x===null)return null;
  const t=Date.parse(x);check(Number.isSafeInteger(t),'timestamp');return t;
}
function int(x){check(Number.isSafeInteger(x),'integer');return x}
function bit(x){check(typeof x==='boolean','boolean');return Number(x)}
export function convert(s){
  check(s.format==='chess-neon-v1'&&time(s.captured),'format');
  const tables=Object.fromEntries(keys.map(k=>[k,[]]));
  const archive=(key,v)=>tables.legacy.push([key,JSON.stringify(v)]);
  const profiles=new Map(s.game_profile.map(p=>[p.player,p]));
  const player=id=>{check(profiles.has(id),'missing player');return id};
  const blocked=new Set(s.game_moderation.filter(m=>m.blocked).map(m=>player(m.profile_id)));
  check(!s.game_rating.length&&!s.game_ratingchange.length,'Elo data requires separate reconciliation');
  for(const p of s.game_profile){
    check(uuid(p.code)&&/^(tg:[1-9]\d*|guest:.+)$/.test(p.player),'profile');
    tables.profiles.push([p.player,p.code,p.name,'',time(p.created),Number(blocked.has(p.player))]);
    if(p.lessons?.length)archive('lessons/'+p.player,p.lessons);
  }
  for(const w of s.game_leagueweek){
    check(w.tier===0&&w.points===0,'nonzero league');
    archive('week/'+player(w.profile_id)+'/'+w.week,w);
  }
  const rooms=new Map(s.game_room.map(r=>[r.id,r]));
  let plies=0,waiting=0,unfinished=0;
  for(const r of s.game_room){
    check(uuid(r.id)&&['local','friend','match','bot','demo'].includes(r.mode),'room');
    for(const id of [r.white,r.black])if(id&&id!=='engine')player(id);
    check(!r.rematch_room||rooms.has(r.rematch_room),'rematch');
    const b=new Chess();
    for(const move of r.moves){
      check(typeof move==='string'&&/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(move),'UCI');
      try{b.move({from:move.slice(0,2),to:move.slice(2,4),promotion:move[4]})}
      catch{throw Error('Invalid move in snapshot at ply '+(plies+1))}
      plies++;
    }
    if(r.ending==='checkmate')check(b.isCheckmate()&&r.result===(b.turn()==='b'?'1-0':'0-1'),'mate');
    if(r.ending==='stalemate')check(b.isStalemate()&&r.result==='1/2-1/2','stalemate');
    if(!r.result){
      // No clocks, old invitations, searches, or spectator permissions restart on import.
      archive('unfinished/'+r.id,r);
      if(!r.black)waiting++;else unfinished++;
      continue;
    }
    check(['aborted','1-0','0-1','1/2-1/2'].includes(r.result),'result');
    check(!r.rated||r.result==='aborted','rated settlement');
    const {id,white,black,white_name,black_name,mode,seconds,increment,white_ms,black_ms,result,ending,assisted,rated}=r;
    const created=time(r.created),rematch=rooms.get(r.rematch_room);
    const state={id,white,black,white_name,black_name,mode,seconds,increment,white_ms,black_ms,
      created,started:time(r.started),began_at:time(r.began_at),finished_at:time(r.finished_at),
      result,ending,line:r.moves,draw_by:'',rematch_by:'',rematch_room:rematch?.result?r.rematch_room:'',
      watch_white:false,watch_black:false,coach_allowed:false,assisted,rated,version:0,
      legacy_level:r.level,difficulty:['bot','demo'].includes(mode)?(r.level>1000?r.level-1000:r.level):null};
    if(r.rated)state.initial={white:800,black:800};
    tables.rooms.push([id,white,black,mode,seconds,increment,created,result,0,JSON.stringify(state),bit(r.rated),0]);
  }
  for(const f of s.game_friendship){
    const [a,b]=[player(f.sender_id),player(f.receiver_id)].sort();
    check(a!==b,'self friendship');tables.friendships.push([int(f.id),a,b,f.sender_id,bit(f.accepted)]);
  }
  for(const m of s.game_medal)tables.medals.push([player(m.profile_id),m.key,time(m.earned)]);
  for(const p of s.game_puzzleresult){
    check(known.has(p.puzzle),'puzzle id');
    tables.solved.push([player(p.profile_id),p.puzzle,time(p.solved)]);
  }
  for(const a of s.game_moveanalysis){
    const room=rooms.get(a.room_id);
    check(room?.result&&a.ply>0&&a.ply<=room.moves.length,'analysis link');
    tables.analysis.push([a.room_id,a.ply,JSON.stringify({...a.data,ply:a.ply})]);
  }
  for(const r of s.game_puzzlerun){
    check(uuid(r.id)&&r.order.every(k=>known.has(k))&&r.cursor<=r.order.length&&r.score<=r.cursor,'run');
    const {id,mode,duration,order,cursor,score,mistakes}=r;
    const created=time(r.started),deadline=time(r.deadline),uid=player(r.profile_id);
    const finished=!!r.finished||mistakes>=3||cursor>=order.length||(deadline!==null&&deadline<=time(s.captured));
    const state={id,player:uid,mode,duration,order,cursor,score,mistakes,created,deadline,finished,solved:[],version:0};
    tables.runs.push([id,uid,mode,duration,created,Number(finished),score,0,JSON.stringify(state)]);
  }
  const campaigns=new Map(),latest=new Map();
  for(const c of [...s.broadcasts_campaign].sort((a,b)=>a.id.localeCompare(b.id))){
    check(uuid(c.id)&&['done','cancelled'].includes(c.status),'pending broadcast');
    const id=-1-campaigns.size;campaigns.set(c.id,id);
    tables.broadcasts.push([id,'',time(c.created),'archived']);
    archive('campaign/'+id,{id:c.id,kind:c.kind,status:c.status});
  }
  const subscribers=new Set(s.broadcasts_subscriber.map(x=>int(x.chat_id)));
  for(const d of s.broadcasts_delivery){
    const chat=int(d.subscriber_id),campaign=campaigns.get(d.campaign_id);
    check(subscribers.has(chat)&&campaign&&['sent','failed'].includes(d.status),'delivery');
    const status=d.status==='failed'&&d.failure==='blocked'?'blocked':d.status;
    const updated=time(d.updated),old=latest.get(chat);
    if(!old||updated>old.updated||(updated===old.updated&&d.id>old.id))latest.set(chat,{updated,status,id:d.id});
    tables.deliveries.push([campaign,chat,status,updated,d.failure||'']);
  }
  for(const x of s.broadcasts_subscriber){
    const id=int(x.chat_id);check(id>0,'chat');
    tables.subscribers.push([id,bit(x.enabled),profiles.get('tg:'+id)?.name||'','',
      Number(latest.get(id)?.status==='blocked'),time(x.created)]);
  }
  for(const k of keys)for(const row of tables[k]){
    check(row.length===layout[k].split(' ').length&&row.every(v=>typeof v==='string'||Number.isSafeInteger(v)),k);
  }
  return {format:'chess-transfer-v1',captured:s.captured,tables,checks:{plies,waiting,unfinished}};
}
