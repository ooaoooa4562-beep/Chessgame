import {db} from 'sdk';
import {sql} from 'sdk/db';
import {OWNER,fail} from './game.js';
const reports={
 users:['Игроки','SELECT player,name,blocked,created FROM chess_profiles'],
 games:['Партии','SELECT id,white,black,mode,rated,result,created FROM chess_rooms'],
 friends:['Друзья','SELECT id,a,b,accepted FROM chess_friendships'],
 medals:['Медали','SELECT player,key,created FROM chess_medals'],
 solved:['Задачи','SELECT player,puzzle,created FROM chess_solved'],
 analysis:['Анализ',"SELECT room,ply,json_extract(data,'$.accuracy') AS accuracy FROM chess_analysis"],
 'rating-history':['История Elo',"SELECT id,white,black,json_extract(state,'$.ledger.category') AS category,json_extract(state,'$.ledger.white.after') AS white_rating,json_extract(state,'$.ledger.black.after') AS black_rating FROM chess_rooms WHERE elo_seq>0"],
 notifications:['Уведомления',`SELECT chat_id,name,username,enabled,blocked,
  (SELECT max(created) FROM chess_events WHERE target=cast(chat_id AS TEXT) AND kind='unsubscribe') AS unsubscribed,
  (SELECT max(updated) FROM chess_deliveries WHERE chat=chat_id AND status='sent') AS last_delivery,
  (SELECT status FROM chess_deliveries WHERE chat=chat_id ORDER BY updated DESC LIMIT 1) AS delivery FROM chess_subscribers`],
 broadcasts:['Рассылки',`SELECT b.id,b.body,b.created,b.status,count(d.chat) AS total,
   sum(d.status='sent') AS sent,sum(d.status='failed') AS failed,sum(d.status='blocked') AS blocked,
   sum(d.status='skipped') AS skipped FROM chess_broadcasts b LEFT JOIN chess_deliveries d ON d.campaign=b.id GROUP BY b.id`],
 deliveries:['Доставка','SELECT campaign,chat,status,updated,detail FROM chess_deliveries'],
 audit:['Журнал действий','SELECT id,actor,kind,target,detail,created FROM chess_events'],
};
const actions=[{id:'block',title:'Заблокировать игрока',target:'player'},{id:'unblock',title:'Разблокировать игрока',target:'player'}];
export async function log(actor,kind,target,detail=''){
 await db.run(sql`INSERT INTO chess_events(actor,kind,target,detail,created) VALUES(${actor},${kind},${String(target)},${detail},${Date.now()})`);
}
export async function admin(p,path,input,query={}){
 if(p.player!==OWNER)fail('Нет доступа','FORBIDDEN');
 if(path==='admin/catalog'){
   const counts=await db.get(sql`SELECT (SELECT count(*) FROM chess_profiles) AS users,(SELECT count(*) FROM chess_rooms) AS games,
    (SELECT count(*) FROM chess_subscribers) AS subscribers`);
   return {counts,system:{version:'TGCloud',database:'SQLite',channel:'RPC',engine:true},database:'SQLite',
     owner:p.name,switches:{rated:true,bot:true},reports:Object.entries(reports).map(([id,[title]])=>({id,title})),actions};
 }
 const [,op,key]=path.split('/');
 if(op==='action'){
   const {target,confirm,reason}=input;
   if(!actions.some(x=>x.id===key)||confirm!==key||typeof target!=='string'||!/^tg:[1-9]\d*$/.test(target)||target===OWNER||
     typeof reason!=='string'||reason.trim().length<3||reason.length>300)fail('Проверь параметры и причину');
   const n=await db.run(sql`UPDATE chess_profiles SET blocked=${key==='block'?1:0} WHERE player=${target}`);
   if(!n.rowsAffected)fail('Игрок не найден');
   await log(p.player,key,target,reason);return {ok:true};
 }
 if(!['report','export'].includes(op)||!Object.hasOwn(reports,key))fail('Нет отчёта','NOT_FOUND');
 // Only fixed, server-defined SQL and field names are interpolated. Search is bound.
 const source=reports[key][1],limit=op==='export'?1000:50;
 const offset=Math.max(0,Math.min(10000000,Math.floor(Number(query?.offset)||0)));
 const q=String(query?.q||'').slice(0,100).toLowerCase();
 const sample=await db.get('SELECT * FROM ('+source+') LIMIT 1',{});
 if(!sample)return {items:[],fields:[],offset,total:0};
 const fields=Object.keys(sample);
 const where=' FROM ('+source+') WHERE instr(lower('+fields.map(k=>"coalesce(\""+k+"\",'')").join("||' '||")+'),:query)>0';
 const {total}=await db.get('SELECT count(*) AS total'+where,{':query':q});
 const items=await db.all('SELECT *'+where+' ORDER BY 1 DESC LIMIT :limit OFFSET :offset',{':query':q,':limit':limit,':offset':offset});
 return {total,offset,fields,items};
}
