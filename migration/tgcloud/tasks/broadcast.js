import {api,db,tasks} from 'sdk';
import {sql} from 'sdk/db';
export default async function dispatch({id}){
 const job=await db.get(sql`SELECT * FROM chess_broadcasts WHERE id=${id} AND status='running'`);
 if(!job)return;
 for(let i=0;i<10;i++){
   const row=await db.get(sql`SELECT chat FROM chess_deliveries WHERE campaign=${id} AND status='pending' ORDER BY chat LIMIT 1`);
   if(!row){
     await db.run(sql`UPDATE chess_broadcasts SET status='done' WHERE id=${id} AND status='running'
       AND NOT EXISTS(SELECT 1 FROM chess_deliveries WHERE campaign=${id} AND status IN ('pending','sending'))`);
     return;
   }
   const chat=row.chat;
   const claim=await db.run(sql`UPDATE chess_deliveries SET status='sending',updated=${Date.now()} WHERE campaign=${id}
     AND chat=${chat} AND status='pending' AND EXISTS(SELECT 1 FROM chess_broadcasts WHERE id=${id} AND status='running')`);
   if(!claim.rowsAffected)continue;
   let status='skipped',detail='',delay=0;
   if(await db.get(sql`SELECT chat_id FROM chess_subscribers WHERE chat_id=${chat} AND enabled=1 AND blocked=0`)){
     try{await api.sendMessage({chat_id:chat,text:job.body});status='sent'}
     catch(e){
       detail=String(e.description||'Delivery failed').slice(0,160);
       if(e.code===429){status='pending';delay=Math.max(1,Number(e.parameters?.retry_after)||5)}
       else if(e.code===403&&/bot was blocked by the user/i.test(detail)){
         status='blocked';await db.run(sql`UPDATE chess_subscribers SET blocked=1 WHERE chat_id=${chat}`);
       }else status='failed';
     }
   }
   await db.run(sql`UPDATE chess_deliveries SET status=${status},updated=${Date.now()},detail=${detail}
     WHERE campaign=${id} AND chat=${chat}`);
   if(delay){await tasks.enqueue('broadcast',{id},{delay});return}
 }
 await tasks.enqueue('broadcast',{id},{delay:1});
}
