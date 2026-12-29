import './register.mjs';
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {sqlite} from './sdk.mjs';
const {default:call}=await import('../tgcloud/endpoints/chess.js');
const {replay,applyMove,flag,claim}=await import('../tgcloud/lib/rules.js');
const {puzzles}=await import('../tgcloud/lib/puzzle-data.js');
const {Chess}=await import('../tgcloud/lib/chess.js');
const ctx=id=>({initData:{user:{id,first_name:'Player '+id}}});
const endpoint=(id,path,data={})=>call({path,data},ctx(id));
const code=(e)=>e.parameters?.code;
test('verified identity only, unauthorized requests and admin rejected',async()=>{
 await assert.rejects(call({path:'auth',data:{id:8261666607}},{}),e=>code(e)==='UNAUTHORIZED');
 await assert.rejects(endpoint(10,'admin/notifications',{id:8261666607}),e=>code(e)==='FORBIDDEN');
 assert.equal((await endpoint(10,'auth')).name,'Player 10');
});
test('friend game, race-safe join and move, spectator consent, history and PGN',async()=>{
 const r=await endpoint(11,'new',{mode:'friend',seconds:60,increment:2});assert.equal(r.waiting,true);
 let joined=await Promise.allSettled([endpoint(12,'join',{id:r.id}),endpoint(13,'join',{id:r.id})]);
 assert.equal(joined.filter(x=>x.status==='fulfilled').length,1);
 const other=joined[0].status==='fulfilled'?12:13, stranger=other===12?13:12;
 await assert.rejects(endpoint(stranger,'room/'+r.id),e=>code(e)==='NOT_FOUND');
 await assert.rejects(endpoint(other,'room/'+r.id+'/move',{ply:0,move:'e7e5'}),e=>code(e)==='FORBIDDEN');
 await assert.rejects(endpoint(11,'room/'+r.id+'/move',{ply:0,move:'e2e5'}));
 const attempts=await Promise.allSettled([endpoint(11,'room/'+r.id+'/move',{ply:0,move:'e2e4'}),endpoint(11,'room/'+r.id+'/move',{ply:0,move:'d2d4'})]);
 assert.equal(attempts.filter(x=>x.status==='fulfilled').length,1);
 const current=await endpoint(other,'room/'+r.id);assert.equal(current.moves.length,1);assert.equal(current.turn,'black');
 await endpoint(11,'room/'+r.id+'/watch',{allow:true});
 await assert.rejects(endpoint(stranger,'watch/'+r.id));
 await endpoint(other,'room/'+r.id+'/watch',{allow:true});
 assert.equal((await endpoint(stranger,'watch/'+r.id)).can_move,false);
 await endpoint(other,'room/'+r.id+'/watch',{allow:false});
 await assert.rejects(endpoint(stranger,'watch/'+r.id));
 await endpoint(other,'room/'+r.id+'/resign');const done=await endpoint(11,'room/'+r.id);
 assert.equal(done.result,'1-0');assert.equal(done.ending,'resign');
 assert.equal((await endpoint(11,'history')).games[0].id,r.id);
 assert.match((await endpoint(11,'room/'+r.id+'/replay')).pgn,/1-0/);
 await endpoint(11,'room/'+r.id+'/rematch',{action:'offer'});
 const rem=await endpoint(other,'room/'+r.id+'/rematch',{action:'accept'});
 assert.ok(rem.rematch_room);assert.equal((await endpoint(other,'room/'+rem.rematch_room)).color,'white');
});
test('simultaneous casual matchmaking converges to one room',async()=>{
 const [a,b]=await Promise.all([endpoint(21,'new',{mode:'match',seconds:123}),endpoint(22,'new',{mode:'match',seconds:123})]);
 assert.equal(a.id,b.id);assert.equal((await endpoint(21,'room/'+a.id)).waiting,false);
 await assert.rejects(endpoint(21,'new',{mode:'match',rated:true,seconds:0}),e=>code(e)==='FORBIDDEN');
 await assert.rejects(endpoint(21,'new',{mode:'bot',difficulty:199}),e=>code(e)==='INVALID');
});
test('checkmate, castling, en passant, promotion and repetition',async()=>{
 const r=await endpoint(31,'new',{mode:'local',seconds:0});
 for(const [ply,move] of ['f2f3','e7e5','g2g4','d8h4'].entries())await endpoint(31,'room/'+r.id+'/move',{ply,move});
 assert.equal((await endpoint(31,'room/'+r.id)).ending,'checkmate');
 assert.deepEqual(replay(['e2e4','e7e5','g1f3','b8c6','f1c4','g8f6','e1g1']).frames.at(-1).paths,['e1g1','h1f1']);
 assert.equal(replay(['e2e4','a7a6','e4e5','d7d5','e5d6']).frames.at(-1).en_passant,true);
 const b=new Chess('7k/P7/8/8/8/8/8/7K w - - 0 1');const rr={line:[],seconds:0,white_ms:0,black_ms:0,started:0,result:'',black:'x'};
 assert.equal(applyMove(rr,b,'a7a8n',10),true);assert.equal(b.get('a8').type,'n');
 assert.equal(claim(replay(['g1f3','g8f6','f3g1','f6g8','g1f3','g8f6','f3g1','f6g8']).b),'threefold_repetition');
});
test('authoritative timeout persisted, no move after flag',async()=>{
 const r=await endpoint(41,'new',{mode:'local',seconds:1});
 const row=sqlite.prepare('SELECT state FROM chess_rooms WHERE id=?').get(r.id);
 const state=JSON.parse(row.state);state.started=Date.now()-2000;
 sqlite.prepare('UPDATE chess_rooms SET state=? WHERE id=?').run(JSON.stringify(state),r.id);
 await assert.rejects(endpoint(41,'room/'+r.id+'/move',{ply:0,move:'e2e4'}),e=>code(e)==='CONFLICT');
 const after=await endpoint(41,'room/'+r.id);assert.equal(after.result,'0-1');assert.equal(after.white_ms,0);assert.equal(after.ending,'timeout');
});
test('friend invitation privileges and uniqueness',async()=>{
 const p=await endpoint(51,'profile'),q=await endpoint(52,'profile');
 await endpoint(51,'friends/request',{code:q.code});
 const f=(await endpoint(51,'friends')).items[0];
 await assert.rejects(endpoint(51,'friends/'+f.id+'/action',{action:'accept'}));
 await assert.rejects(endpoint(53,'friends/'+f.id+'/action',{action:'accept'}));
 await endpoint(52,'friends/'+f.id+'/action',{action:'accept'});
 assert.equal((await endpoint(51,'friends')).items[0].status,'accepted');
 assert.equal((await endpoint(51,'friends/'+f.id)).name,'Player 52');
});
test('all 50 puzzles have exactly one mate, solved status is idempotent',async()=>{
 assert.equal(puzzles.length,50);
 for(const p of puzzles){
   const b=new Chess(p.fen),matches=[];
   for(const m of b.moves({verbose:true})){b.move(m.lan);if(b.isCheckmate())matches.push(m.lan);b.undo()}
   assert.deepEqual(matches,[p.solution]);
 }
 const p=puzzles[0];
 assert.equal((await endpoint(61,'puzzles/'+p.id+'/move',{move:p.solution})).correct,true);
 await endpoint(61,'puzzles/'+p.id+'/move',{move:p.solution});
 assert.equal((await endpoint(61,'profile')).solved,1);
});
test('challenge concurrency, locked hints, records and solved progress',async()=>{
 const [a,b]=await Promise.all([endpoint(71,'challenges/start',{mode:'rush',duration:180}),endpoint(71,'challenges/start',{mode:'survival'})]);
 assert.equal(a.id,b.id);
 await assert.rejects(endpoint(71,'puzzles/'+a.item.id+'/hint'),e=>code(e)==='CONFLICT');
 const solution=puzzles.find(x=>x.id===a.item.id).solution;
 const attempts=await Promise.allSettled([endpoint(71,'challenges/'+a.id+'/move',{cursor:0,move:solution}),endpoint(71,'challenges/'+a.id+'/move',{cursor:0,move:solution})]);
 assert.equal(attempts.filter(x=>x.status==='fulfilled').length,1);
 assert.equal((await endpoint(71,'profile')).solved,1);
 await endpoint(71,'challenges/'+a.id+'/stop');
 assert.equal((await endpoint(71,'challenges/records')).active,null);
 assert.equal((await endpoint(71,'challenges/records')).records.find(x=>x.mode===a.mode&&x.duration===a.duration).best,1);
});
test('subscriber opt-out survives /start, block and unblock; unauthorized broadcasts rejected',async()=>{
 const {default:message}=await import('../tgcloud/handlers/message.js');
 const {default:member}=await import('../tgcloud/handlers/my_chat_member.js');
 const {sent}=await import('./sdk.mjs');
 const update=(text)=>({chat:{id:81,type:'private'},from:{id:81,first_name:'Test'},text});
 await message(update('/start'));await message(update('/unsubscribe'));await message(update('/start'));
 const row=()=>sqlite.prepare('SELECT enabled,blocked FROM chess_subscribers WHERE chat_id=81').get();
 assert.equal(row().enabled,0);
 await member({chat:{id:81,type:'private'},new_chat_member:{status:'kicked'}});assert.equal(row().blocked,1);
 await member({chat:{id:81,type:'private'},new_chat_member:{status:'member'}});assert.equal(row().blocked,0);assert.equal(row().enabled,0);
 const before=sent.length;await message(update('/broadcast hello'));assert.equal(sent.length,before+1);assert.equal(sent.at(-1).chat_id,81);
 await message(update('/subscribe'));assert.equal(row().enabled,1);
});
test('bot opens as white, replies, swaps on rematch and protects analysis',async()=>{
 const a=await endpoint(200,'new',{mode:'bot',color:'black',difficulty:50});
 const path='room/'+a.id;
 assert.equal(a.color,'black');assert.equal(a.moves.length,1);
 const b=await endpoint(200,path+'/move',{move:a.legal[0],ply:1});
 assert.equal(b.moves.length,3);assert.equal(b.can_move,true);
 await assert.rejects(endpoint(200,path+'/analysis/deep',{ply:1}));
 await endpoint(200,path+'/resign');
 const item=await endpoint(200,path+'/analysis/deep',{ply:1});
 assert.equal(item.deep,true);assert.equal((await endpoint(200,path+'/analysis')).items.length,1);
 await assert.rejects(endpoint(201,path+'/analysis/move',{ply:1}));
 const retry=await endpoint(200,path+'/retry/move',{ply:1,move:item.best_uci});
 assert.ok(retry.correct);
 const rem=await endpoint(200,path+'/rematch',{action:'offer'});
 assert.equal((await endpoint(200,'room/'+rem.rematch_room)).color,'white');
});
