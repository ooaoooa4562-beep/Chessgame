'use strict';
const tg=window.Telegram?.WebApp;
const el=id=>document.getElementById(id);
const request=input=>new Promise((resolve,reject)=>{
  if(!tg?.Serverless?.call)return reject(Error('Открой Mini App через Telegram'));
  const timeout=setTimeout(()=>reject(Error('Нет ответа. Повтори с тем же файлом.')),30000);
  tg.Serverless.call('restore',input,(err,result)=>{
    clearTimeout(timeout);
    if(err)reject(Error(err.message||'Ошибка доступа'));else resolve(result);
  });
});
let batch;
tg?.ready();
request({action:'identify'}).then(me=>{
  el('bot').textContent='Тестовый бот @'+me.username+' · '+me.id;
  el('file').disabled=false;
}).catch(e=>{el('bot').textContent=e.message});
el('file').onchange=async()=>{
  batch=null;el('start').disabled=true;
  try{
    const file=el('file').files[0];
    if(!file||file.size>10000000)throw Error();
    const data=JSON.parse(await file.text());
    const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(data.chunks)));
    const hash=Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('');
    if(hash!==data.manifest.batch)throw Error();
    const c=data.manifest.counts;
    el('status').textContent='Профилей '+c.profiles+' · партий в истории '+c.rooms+' · подписчиков '+c.subscribers;
    el('progress').max=data.chunks.length;el('progress').value=0;
    batch=data;el('start').disabled=false;
  }catch{el('status').textContent='Не удалось проверить файл. Выбери исходный файл восстановления.'}
};
el('start').onclick=async()=>{
  el('start').disabled=true;el('file').disabled=true;
  const {manifest,chunks}=batch;
  try{
    let {cursor,complete}=await request({action:'open',manifest});
    el('progress').value=cursor;
    while(!complete&&cursor<chunks.length){
      el('status').textContent='Проверяем пакет '+(cursor+1)+' из '+chunks.length;
      const next=await request({action:'append',manifest,cursor,table:chunks[cursor].table,rows:chunks[cursor].rows});
      if(next.cursor!==cursor+1)throw Error('Неожиданный номер пакета');
      el('progress').value=++cursor;
    }
    if(!complete)complete=(await request({action:'seal',manifest})).complete;
    if(!complete)throw Error('Сверка не завершена');
    el('status').textContent='Тестовая база заполнена и проверена. Повторный импорт закрыт.';
  }catch(e){el('status').textContent=e.message;el('start').disabled=false;el('file').disabled=false}
};
