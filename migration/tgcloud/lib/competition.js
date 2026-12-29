import { db, EndpointError } from 'sdk';
import { sql } from 'sdk/db';
import { category } from './rules.js';

export const tiers = ['Деревянная','Каменная','Бронзовая','Серебряная','Кристальная','Элитная','Чемпионская','Легендарная'];
const targets = [12,18,24,30,36,45,60,0];
const categories = ['bullet','blitz','rapid','classical'];
const day = 86400000;
export function monday(now) {
  return (Math.floor(now/day) - (new Date(now).getUTCDay()+6)%7)*day;
}
export function thisWeek(entry, now) {
  const week = monday(now);
  if (entry.week === week) return entry;
  let tier = entry.tier;
  if (tier < 7 && entry.points >= targets[tier]) tier++;
  return {...entry, week, tier, points:0};
}

// A settled room is the ledger entry for BOTH players. The room's version-checked
// terminal UPDATE assigns a sequence and saves both snapshots together.
export async function standing(uid) {
  const row = await db.get(sql`SELECT elo_seq, json_extract(state,
    CASE WHEN white=${uid} THEN '$.ledger.white' ELSE '$.ledger.black' END) AS entry
    FROM chess_rooms WHERE elo_seq>0 AND (white=${uid} OR black=${uid})
    ORDER BY elo_seq DESC LIMIT 1`);
  if (row) return {seq:row.elo_seq,...JSON.parse(row.entry)};
  return {seq:0,ratings:Object.fromEntries(categories.map(k=>[k,800])),games:{},peak:800,week:null,tier:0,points:0};
}

// Django uses Python round (nearest even for exact ties).
export function eloDelta(white,black,score) {
  const raw=32*(score-1/(1+10**((black-white)/400)));
  const floor=Math.floor(raw);
  return raw-floor===0.5 ? floor+Math.abs(floor%2) : Math.round(raw);
}
export async function settle(r, now) {
  if (!r.rated || r.ledger || r.line.length<2 || !['1-0','0-1','1/2-1/2'].includes(r.result)) return false;
  const cat=category(r.seconds,r.increment);
  const w=await standing(r.white), b=await standing(r.black);
  const score=r.result==='1-0'?1:r.result==='0-1'?0:0.5;
  const delta=eloDelta(w.ratings[cat],b.ratings[cat],score);
  function advance(old,d,s) {
    const current=thisWeek(old,now);
    const before=old.ratings[cat],after=Math.max(100,before+d);
    return {before,after,ratings:{...old.ratings,[cat]:after},
      games:{...old.games,[cat]:(old.games[cat]||0)+1},peak:Math.max(old.peak,after),
      week:current.week,tier:current.tier,points:current.points+(s===1?3:s===0.5?1:0)};
  }
  r.ledger={category:cat,at:now,white:advance(w,delta,score),black:advance(b,-delta,1-score)};
  return true;
}

export async function ratings(uid) {
  const {ratings}=await standing(uid);
  const rows=await db.all(sql`SELECT json_extract(state,'$.ledger.category') AS category,
    json_extract(state,'$.ledger.at') AS at,
    json_extract(state,CASE WHEN white=${uid} THEN '$.ledger.white' ELSE '$.ledger.black' END) AS entry
    FROM chess_rooms WHERE elo_seq>0 AND (white=${uid} OR black=${uid}) ORDER BY elo_seq DESC LIMIT 100`);
  return {ratings,history:rows.map(row=>{
    const {before,after}=JSON.parse(row.entry);
    return {category:row.category,before,after,date:new Date(row.at).toISOString()};
  })};
}

// Rank the latest persisted snapshot for each player. Only public fields leave the endpoint.
export async function leaders(uid,query={}) {
  const cat=query?.category??'blitz';
  if(!categories.includes(cat))throw new EndpointError('Неизвестный режим',{code:'INVALID'});
  const items=await db.all(sql`WITH entries AS (
    SELECT white AS player,elo_seq,json_extract(state,'$.ledger.white') AS e FROM chess_rooms WHERE elo_seq>0
    UNION ALL SELECT black,elo_seq,json_extract(state,'$.ledger.black') FROM chess_rooms WHERE elo_seq>0
  ), ranked AS (SELECT *,row_number() OVER(PARTITION BY player ORDER BY elo_seq DESC) AS rn FROM entries)
  SELECT p.name,json_extract(r.e,${'$.ratings.'+cat}) AS rating,json_extract(r.e,${'$.games.'+cat}) AS games
    FROM ranked r JOIN chess_profiles p ON r.player=p.player
    WHERE rn=1 AND games>0 AND (${query?.friends==='1'?1:0}=0 OR r.player=${uid} OR EXISTS(
      SELECT 1 FROM chess_friendships WHERE accepted=1 AND ((a=${uid} AND b=r.player) OR (b=${uid} AND a=r.player))))
    ORDER BY rating DESC,r.player LIMIT 50`);
  return {items};
}
export async function leagues(uid) {
  const current=thisWeek(await standing(uid),Date.now()),{week,tier,points}=current;
  const rows=await db.all(sql`WITH entries AS (
    SELECT white AS player,elo_seq,json_extract(state,'$.ledger.white') AS e FROM chess_rooms WHERE elo_seq>0
    UNION ALL SELECT black,elo_seq,json_extract(state,'$.ledger.black') FROM chess_rooms WHERE elo_seq>0
  ), ranked AS (SELECT *,row_number() OVER(PARTITION BY player ORDER BY elo_seq DESC) AS rn FROM entries
      WHERE json_extract(e,'$.week')=${week} AND json_extract(e,'$.tier')=${tier}),
  scores AS (SELECT player,json_extract(e,'$.points') AS points FROM ranked WHERE rn=1),
  board AS (SELECT *,rank() OVER(ORDER BY points DESC) AS place,
    row_number() OVER(ORDER BY points DESC,player) AS pos FROM scores WHERE points>0)
  SELECT p.name,b.points,b.place,b.pos,b.player=${uid} AS mine FROM board b JOIN chess_profiles p ON b.player=p.player
    WHERE b.pos<=30 OR b.player=${uid} ORDER BY b.pos`);
  return {eligible:true,tier,tiers,points,target:targets[tier],rank:rows.find(x=>x.mine)?.place??null,
    ends:new Date(week+7*day).toISOString().slice(0,10),
    leaders:rows.slice(0,30).map(x=>({name:x.name,points:x.points,mine:!!x.mine}))};
}

export async function earned(uid){
  return (await db.all(sql`SELECT key FROM chess_medals WHERE player=${uid}`)).map(x=>x.key);
}
export async function medals(uid,c){
  const rows=[];
  const add=(id,title,value,target)=>rows.push({id,title,description:title,progress:Math.min(value,target),target});
  for(const [key,label,targets] of [
    ['games','Заверши партий',[1,5,10,20,50,100,250,500]],['wins','Побед',[1,5,10,25,50,100,250,500]],
    ['draws','Ничьих',[1,5,10,25]],['friends','Друзей',[1,3,5,10]],['puzzles','Задач',[1,5,10,20,30,50]],
    ['rating','Рейтинг',[900,1000,1200,1500,1800,2000]]
  ])for(const n of targets)add(key+'_'+n,label+' · '+n,c[key],n);
  add('first_game','Первый ход',c.games,1);add('first_win','Первая победа',c.wins,1);
  add('five_wins','Победитель',c.wins,5);add('ten_wins','Мастер побед',c.wins,10);
  add('marathon','Марафонец',c.games,20);add('friend','Командный игрок',c.friends,1);
  add('first_mate','Шах и мат',c.mates,1);add('dark_horse','Три победы чёрными',c.black,3);
  add('tournament','Пять рейтинговых побед',c.rated,5);add('finisher','Десять побед матом',c.mates,10);
  const existing=new Set(await earned(uid));
  const keys=rows.filter(x=>x.progress>=x.target&&!existing.has(x.id)).map(x=>x.id);
  const added=keys.length?(await db.run(sql`INSERT OR IGNORE INTO chess_medals(player,key,created)
    SELECT ${uid},value,${Date.now()} FROM json_each(${JSON.stringify(keys)}) RETURNING key`)).rows:[];
  for(const x of rows){
    x.unlocked=existing.has(x.id)||x.progress>=x.target;
    x.newly_earned=added.some(k=>k.key===x.id);
    if(x.unlocked)x.progress=x.target;
  }
  return rows;
}
