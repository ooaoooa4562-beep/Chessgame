import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {keys} from '../transfer/layout.js';
import {classify,prepare,withSchema} from '../transfer/plan-main.mjs';

const plan=['Schema out of sync — 14 changes:',...[...keys,'events','transfer'].map(k=>'@@ chess_'+k+': new table @@'),
  '@@ chess_rooms.chess_elo_seq: new index @@','(dry-run — nothing was applied)'].join('\r\n');
const ready='No schema changes. Database is in sync with your local tgcloud\\schema.js.';
function project(t){
  const dir=fs.mkdtempSync(path.join(tmpdir(),'preflight '));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  fs.mkdirSync(path.join(dir,'tgcloud'));
  const file=path.join(dir,'tgcloud/schema.js');
  fs.writeFileSync(file,'original\r\n');
  const calls=[];
  let applied=false;
  function run(args){
    const cmd=args.join(' ');calls.push(cmd);
    if(cmd==='status')return 'Linked to app8895800324 (saved)';
    if(cmd==='webhook')return '  url: https://example.test/private\npending updates: 0\n✓ in sync';
    assert.match(fs.readFileSync(file,'utf8'),/chess_profiles/);
    if(cmd==='migrate --local --dry-run')return applied?ready:plan;
    assert.equal(cmd,'migrate --local --safe');applied=true;
  }
  function original(){
    assert.equal(fs.readFileSync(file,'utf8'),'original\r\n');
    assert.deepEqual(fs.readdirSync(path.dirname(file)),['schema.js']);
  }
  return {dir,run,original,calls};
}
test('schema preview refuses drops, unexpected objects, partial targets and warnings',()=>{
  assert.equal(classify(plan).tables,13);
  for(const bad of ['invalid',plan+'\nWarning: review',plan.replace('new table','drop table'),plan.replace('chess_rooms','other'),plan.replace('chess_rooms','chess_profiles')])
    assert.throws(()=>classify(bad));
});
test('no write on Enter or on failed preview, linked schema restored byte for byte',async t=>{
  const {dir,run,original,calls}=project(t);
  assert.throws(()=>withSchema(dir,()=>{throw Error('timeout')}),/timeout/);original();
  await prepare(dir,run,async()=>{original();return ''},()=>{});
  assert.ok(!calls.some(x=>x.includes('--safe')));original();
});
test('only a full create plan with confirmation allows safe migration, then a second preview',async t=>{
  const {dir,run,original,calls}=project(t),log=[];
  await prepare(dir,run,async()=>'CREATE 8895800324',x=>log.push(x));
  assert.equal(log.at(-1),'SCHEMA_READY');
  assert.equal(calls.filter(s=>s==='migrate --local --safe').length,1);
  assert.equal(calls.at(-1),'migrate --local --dry-run');original();
});
test('abort if the preview changes, a backup remains, or the webhook is busy',async t=>{
  const {dir,run,calls,original}=project(t);
  const confirm=async()=>'CREATE 8895800324';
  let previews=0;
  await assert.rejects(prepare(dir,args=>{
    const out=run(args);
    if(args[0]==='migrate'&&++previews===2)return out.replace('chess_elo_seq','chess_white_recent');
    return out;
  },confirm,()=>{}),/План изменился/);
  await assert.rejects(prepare(dir,args=>run(args).replace('updates: 0','updates: 1'),confirm),/очередь/);
  assert.ok(!calls.some(x=>x.includes('--safe')));original();
  fs.writeFileSync(path.join(dir,'tgcloud/schema.js.chess-original'),'backup');
  assert.throws(()=>withSchema(dir,()=>assert.fail()),/резервная/);
  assert.throws(()=>classify(plan.replace('chess_elo_seq','chess_unknown')));
  assert.throws(()=>classify(plan+'\n'+ready));
});
