import './register.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {checkMain,webhookInfo} from '../transfer/check-main.mjs';
import {api,db,sent,queued} from './sdk.mjs';

const source=process.env.CHESS_SOURCE||fileURLToPath(new URL('../../',import.meta.url));
const status='Linked to app8895800324 (saved)\r\n';
const webhook='Webhook:\r\n  url:              https://chess.onrender.com/private-hook\r\n  pending updates:  3\r\n';
function folder(t){
  const dir=fs.mkdtempSync(path.join(tmpdir(),'chess check-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  fs.mkdirSync(path.join(dir,'tgcloud/lib'),{recursive:true});
  fs.mkdirSync(path.join(dir,'tgcloud/tasks'));
  fs.writeFileSync(path.join(dir,'tgcloud/tasks/keep.js'),'original');
  return dir;
}
test('primary bot preflight uses status, webhook inspection and a transient run only',async t=>{
  const dir=folder(t),copy=folder(t),commands=[];
  const result=checkMain(dir,args=>{
    commands.push(args[0]);
    if(args[0]==='status')return status;
    if(args[0]==='webhook'){assert.equal(args.length,1);return webhook}
    assert.equal(args[0],'run');
    fs.cpSync(path.join(dir,'tgcloud'),path.join(copy,'tgcloud'),{recursive:true});
    return '< CHESS_CHECK_OK  47ms\r\n';
  },source);
  assert.deepEqual(commands,['status','webhook','run','status','webhook']);
  assert.equal(webhookInfo(webhook),'Render / pending=3');
  assert.ok(!result.includes('private-hook')&&!result.includes('https://'));
  assert.deepEqual(fs.readdirSync(path.join(dir,'tgcloud/tasks')),['keep.js']);
  assert.deepEqual(fs.readdirSync(path.join(dir,'tgcloud/lib')),[]);
  const files=fs.readdirSync(path.join(copy,'tgcloud/tasks'));
  const module=await import(pathToFileURL(path.join(copy,'tgcloud/tasks',files.find(f=>f!=='keep.js'))));
  const old=api.getMe,write=db.run;
  db.run=()=>assert.fail('No writes allowed');
  try{
    api.getMe=async()=>({id:1});
    assert.equal(await module.default(),'CHESS_CHECK_WRONG_APP');
    api.getMe=async()=>({id:8895800324});
    assert.equal(await module.default(),'CHESS_CHECK_OK');
    assert.equal(sent.length+queued.length,0);
  }finally{api.getMe=old;db.run=write}
});
test('wrong app stops before run and a failed check cleans only its temporary files',t=>{
  const dir=folder(t);
  assert.throws(()=>checkMain(dir,([op])=>{assert.equal(op,'status');return 'Linked to app1 (saved)'},source),/CLI/);
  assert.throws(()=>checkMain(dir,([op])=>{
    if(op==='status')return status;
    if(op==='webhook')return webhook;
    throw Error('fixture failure');
  },source),/fixture failure/);
  assert.equal(fs.readFileSync(path.join(dir,'tgcloud/tasks/keep.js'),'utf8'),'original');
  assert.deepEqual(fs.readdirSync(path.join(dir,'tgcloud/lib')),[]);
  assert.deepEqual(fs.readdirSync(path.join(dir,'tgcloud/tasks')),['keep.js']);
});
