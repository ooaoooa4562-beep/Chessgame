import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {convert} from './convert.mjs';
import {batches,restore} from './importer.js';
import {sqlite} from '../tests/sdk.mjs';
import {keys} from './layout.js';
import assert from 'node:assert/strict';

const out=path.resolve(process.argv[3]||'.');
const project=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const relative=path.relative(project,out);
if(!relative||(!relative.startsWith('..'+path.sep)&&!path.isAbsolute(relative)))throw Error('Output must be outside the repository');
const source=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const data=convert(source);
const counts=Object.fromEntries(keys.map(k=>[k,data.tables[k].length]));
const chunks=batches(data);
const manifest={batch:createHash('sha256').update(JSON.stringify(chunks)).digest('hex'),counts};
const db={
  get:(s,a)=>sqlite.prepare(s).get(a),
  run:(s,a)=>({rowsAffected:sqlite.prepare(s).run(a).changes})
};
const invoke=(action,more={})=>restore(db,{action,manifest,...more});
assert.equal((await invoke('open')).cursor,0);
await assert.rejects(invoke('seal'));
for(const [cursor,chunk] of chunks.entries()){
  const result=await invoke('append',{cursor,...chunk});
  assert.equal(result.cursor,cursor+1);
  if(cursor===0){
    await assert.rejects(invoke('append',{cursor,...chunk}));
    assert.equal((await invoke('open')).cursor,1);
  }
}
assert.ok((await invoke('seal')).complete);
assert.ok((await invoke('open')).complete);
await assert.rejects(invoke('append',{cursor:0,...chunks[0]}));
const n=(s,...params)=>sqlite.prepare('SELECT count(*) AS n FROM '+s).get(...params).n;
assert.equal(n('chess_rooms')+n("chess_legacy WHERE key LIKE 'unfinished/%'"),source.game_room.length);
assert.equal(n('chess_rooms WHERE result=\'\''),0);
assert.equal(n('chess_subscribers WHERE enabled=0'),source.broadcasts_subscriber.filter(x=>!x.enabled).length);
for(const x of source.broadcasts_subscriber)assert.equal(n('chess_subscribers WHERE chat_id=? AND enabled=?',x.chat_id,Number(x.enabled)),1);
assert.equal(n("chess_deliveries WHERE status IN ('pending','sending')"),0);
assert.equal(n("chess_broadcasts WHERE status='running'"),0);
assert.equal(n('chess_friendships'),source.game_friendship.length);
assert.equal(n('chess_analysis'),source.game_moveanalysis.length);
const summary={captured:source.captured,...data.checks,counts,disabled:n('chess_subscribers WHERE enabled=0'),
 blocked:n('chess_subscribers WHERE blocked=1'),reachable:n('chess_subscribers WHERE enabled=1 AND blocked=0'),
 chunks:chunks.length,largestChunk:Math.max(...chunks.map(x=>Buffer.byteLength(JSON.stringify(x)))),sealed:true};
fs.mkdirSync(out,{recursive:true,mode:0o700});
for(const [file,body] of [['restore.chess-private.json',{manifest,chunks}],['verification.json',summary]]){
 fs.writeFileSync(path.join(out,file),JSON.stringify(body,null,2)+'\n',{mode:0o600,flag:'wx'});
}
console.log(summary);
