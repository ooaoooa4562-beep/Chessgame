import './register.mjs';
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {sent,queued,api,sqlite} from './sdk.mjs';
const {default:call}=await import('../tgcloud/endpoints/chess.js');
const {default:message}=await import('../tgcloud/handlers/message.js');
const {default:dispatch}=await import('../tgcloud/tasks/broadcast.js');
const owner=8261666607;
const endpoint=(id,path,data={},query={})=>call({path,data,query},{initData:{user:{id,first_name:'User '+id}}});
const send=(id,text)=>message({message_id:77,chat:{id,type:'private'},from:{id,first_name:'User '+id},text});
test('owner checks, filtered reports, moderation and audit',async()=>{
 assert.equal((await endpoint(owner,'auth')).admin,true);
 await endpoint(123,'auth');
 await assert.rejects(endpoint(123,'admin/export/users',{id:owner}));
 await assert.rejects(endpoint(owner,'admin/report/__proto__'));
 const data={target:'tg:123',reason:'test action',confirm:'block'};
 await assert.rejects(endpoint(123,'admin/action/block',data));
 await endpoint(owner,'admin/action/block',data);
 await assert.rejects(endpoint(123,'auth'));
 await endpoint(owner,'admin/action/unblock',{...data,confirm:'unblock'});
 assert.equal((await endpoint(owner,'admin/report/audit')).total,2);
 assert.equal((await endpoint(owner,'admin/export/users',{}, {q:'123'})).total,1);
});
test('only owner can start demo and coaching requires live consent',async()=>{
 await assert.rejects(endpoint(123,'admin/auto/start'));
 const demo=await endpoint(owner,'admin/auto/start',{difficulty:10});
 const next=await endpoint(owner,'admin/auto/'+demo.id+'/step',{ply:0,difficulty:10});
 assert.equal(next.moves.length,1);assert.equal(next.can_move,false);
 const r=await endpoint(owner,'new',{mode:'friend'});
 const joined=await endpoint(123,'join',{id:r.id});assert.ok(joined.coach_invite);
 const hint=()=>endpoint(owner,'admin/room/'+r.id+'/hint',{ply:0});
 await assert.rejects(hint());
 await endpoint(123,'room/'+r.id+'/coach/consent',{allowed:true});
 assert.ok((await hint()).move);
 await endpoint(123,'room/'+r.id+'/coach/consent',{allowed:false});
 await assert.rejects(hint());
 assert.equal((await endpoint(123,'room/'+r.id)).assisted,true);
});
test('broadcast confirmation, opt-out after enqueue, distinct failure and block, no duplicates',async()=>{
 for(const id of [201,202,203,204])await send(id,'/start');
 await send(201,'/broadcast hello');assert.equal(queued.length,0);
 await send(owner,'/broadcast hello');assert.equal(queued.length,0);
 await send(owner,'/broadcast_confirm 77');await send(owner,'/broadcast_confirm 77');
 assert.equal(queued.length,1);await send(202,'/unsubscribe');
 const original=api.sendMessage;
 api.sendMessage=async x=>{
   if(x.chat_id===203)throw {code:403,description:'Forbidden: bot was blocked by the user'};
   if(x.chat_id===204)throw {code:500,description:'temporary error'};
   return original(x);
 };
 try{await dispatch(queued[0].input);await dispatch(queued[0].input)}finally{api.sendMessage=original}
 assert.deepEqual(sent.filter(x=>x.text==='hello').map(x=>x.chat_id),[201]);
 const stats=(await endpoint(owner,'admin/report/broadcasts')).items[0];
 assert.equal(stats.blocked,1);assert.equal(stats.failed,1);assert.equal(stats.skipped,1);
 assert.equal(sqlite.prepare('SELECT blocked FROM chess_subscribers WHERE chat_id=204').get().blocked,0);
 assert.equal((await endpoint(owner,'admin/report/notifications')).total,4);
});
test('429 delays delivery and cancellation prevents remaining work',async()=>{
 const send2=(text)=>message({message_id:88,chat:{id:owner,type:'private'},from:{id:owner},text});
 await send2('/broadcast test-limit');await send2('/broadcast_confirm 88');
 const original=api.sendMessage;
 api.sendMessage=async()=>{throw {code:429,parameters:{retry_after:17}}};
 try{await dispatch({id:88})}finally{api.sendMessage=original}
 assert.equal(queued.at(-1).options.delay,17);
 await send2('/cancelbroadcast 88');
 await dispatch({id:88});
 assert.equal(sent.filter(x=>x.text==='test-limit').length,0);
});
