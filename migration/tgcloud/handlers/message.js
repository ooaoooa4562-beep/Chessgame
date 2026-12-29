import {log} from '../lib/admin.js';
import {api,db,tasks} from 'sdk';
import {sql} from 'sdk/db';
import {OWNER} from '../lib/game.js';
import {notificationStats} from '../lib/social.js';
const reply=(id,text,options={})=>api.sendMessage({chat_id:id,text,...options});
export default async function(message){
  const id=message?.chat?.id,user=message?.from;
  if(message?.chat?.type!=='private'||!Number.isSafeInteger(id)||id<=0||user?.id!==id||user.is_bot)return;
  const command=typeof message.text==='string'?message.text.trim().split(/\s+/,1)[0].split('@',1)[0].toLowerCase():'';
  const name=[user.first_name,user.last_name].filter(Boolean).join(' ').slice(0,100),username=String(user.username||'').slice(0,64),now=Date.now();
  if(['/start','/subscribe','/unsubscribe'].includes(command)){
    const enabled=command==='/unsubscribe'?0:1;
    if(command==='/start'){
      await db.run(sql`INSERT INTO chess_subscribers(chat_id,enabled,name,username,blocked,updated)
        VALUES(${id},1,${name},${username},0,${now}) ON CONFLICT(chat_id) DO UPDATE SET name=excluded.name,username=excluded.username,blocked=0`);
      await reply(id,'♟ Chessgame · тестовый перенос\nОткрой Mini App через меню бота. Новости: /subscribe и /unsubscribe.');
    }else{
      await db.run(sql`INSERT INTO chess_subscribers(chat_id,enabled,name,username,blocked,updated)
        VALUES(${id},${enabled},${name},${username},0,${now}) ON CONFLICT(chat_id) DO UPDATE SET enabled=excluded.enabled,name=excluded.name,username=excluded.username,blocked=0,updated=excluded.updated`);
      await log('tg:'+id,command.slice(1),id);
      await reply(id,enabled?'Новости Chessgame включены.':'Новости Chessgame отключены. Включить: /subscribe');
    }
  }else if(command==='/notifications'){
    if('tg:'+id!==OWNER){await reply(id,'Команда доступна только владельцу.');return}
    const n=await notificationStats({player:OWNER});
    await reply(id,'Тестовая база\nВсего: '+n.total+'\nПодписаны и доступны: '+n.subscribed+'\nОтписались: '+n.unsubscribed+'\nЗаблокировали: '+n.blocked+'\nБыли ошибки доставки: '+n.failed);
  }else if(command.startsWith('/broadcast')||command==='/cancelbroadcast'){
    if('tg:'+id!==OWNER){await reply(id,'Команда доступна только владельцу.');return}
    const body=message.text.trim().replace(/^\S+\s*/,'').trim();
    if(command==='/broadcast'&&body&&body.length<=4000&&Number.isSafeInteger(message.message_id)){
      const key=message.message_id;
      await db.run(sql`INSERT INTO chess_broadcasts(id,body,created,status) VALUES(${key},${body},${now},'draft') ON CONFLICT DO NOTHING`);
      await reply(id,'Черновик #'+key+'\n'+body+'\nДля отправки: /broadcast_confirm '+key);return;
    }
    if(!/^\d+$/.test(body)){await reply(id,'/broadcast текст или /cancelbroadcast номер');return}
    const key=Number(body);
    if(command==='/cancelbroadcast'){
      await db.run(sql`UPDATE chess_broadcasts SET status='cancelled' WHERE id=${key} AND status IN ('running','draft')`);
      await reply(id,'Проверь статус в админке.');return;
    }
    if(command==='/broadcast_confirm'){
      const started=await db.run(sql`UPDATE chess_broadcasts SET status='running' WHERE id=${key} AND status='draft'`);
      if(!started.rowsAffected){await reply(id,'Черновик не найден или уже обработан.');return}
      await db.run(sql`INSERT INTO chess_deliveries(campaign,chat,status,updated,detail)
        SELECT ${key},chat_id,'pending',${now},'' FROM chess_subscribers WHERE enabled=1 AND blocked=0`);
      await tasks.enqueue('broadcast',{id:key});
      await reply(id,'Рассылка запущена.');
    }
  }
}
