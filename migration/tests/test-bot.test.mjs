import test from 'node:test';
import assert from 'node:assert/strict';
import {checkParents,testId,deployTest} from '../transfer/test-bot.mjs';
import {mkdtempSync,mkdirSync,rmSync} from 'node:fs';
import path from 'node:path';
import {tmpdir} from 'node:os';

function fake({id=123456,revision=0,probe=123456,swap=false}={}){
  const commands=[];
  const run=args=>{
    commands.push(args.join(' '));
    switch(args[0]){
      case 'status':return 'Linked to app'+id+' (saved)\r\nLocal revision: '+revision+'\r\n';
      case 'fetch':return 'Snapshot updated — 0 modules (revision '+revision+')\r\n';
      case 'run':return "< {username:'test_bot',id:"+probe+"}  17ms\r\n";
      case 'migrate':if(swap)id=8895800324;return 'ok';
      case 'push':return 'ok';
      default:throw Error('Unexpected command');
    }
  };
  return {commands,run,id:123456,ask:async()=>'@test_bot'};
}
test('test bot setup refuses production, inherited credentials and ambiguous CLI output',t=>{
  assert.throws(()=>testId('Linked to app8895800324 (saved)'));
  assert.throws(()=>testId('Linked to app123456 (from env)'));
  assert.throws(()=>testId('Not linked to a bot yet.'));
  const folder=mkdtempSync(path.join(tmpdir(),'chess-parent-'));
  t.after(()=>rmSync(folder,{recursive:true,force:true}));
  checkParents(folder);
  mkdirSync(path.join(folder,'.tgcloud'));
  assert.throws(()=>checkParents(path.join(folder,'nested')));
});
test('no deploy on mismatched getMe, used app, failed confirmation, or changed link',async()=>{
  for(const options of [{probe:55555},{revision:1},{swap:true},{id:8895800324}]){
    const cfg=fake(options);
    await assert.rejects(deployTest(cfg));
    assert.ok(!cfg.commands.includes('push')&&!cfg.commands.includes('migrate --safe'));
  }
  const cfg=fake();
  assert.equal(await deployTest({...cfg,ask:async()=>''}),false);
  assert.ok(!cfg.commands.includes('push'));
});
test('fresh, verified, explicitly named test bot uses only safe migrations after dry run',async()=>{
  const cfg=fake();
  assert.ok(await deployTest(cfg));
  assert.deepEqual(cfg.commands.filter(x=>x==='push'||x.startsWith('migrate')),[
    'migrate --local --dry-run','push','migrate --safe','migrate --dry-run']);
});
