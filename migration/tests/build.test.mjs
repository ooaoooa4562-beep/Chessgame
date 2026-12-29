import vm from 'node:vm';
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const migration = fileURLToPath(new URL('../', import.meta.url));
const source = path.resolve(process.env.CHESS_SOURCE || path.join(migration, '..'));

test('Mini App builds from a Windows CRLF checkout and uses Serverless RPC', async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'chess build-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const cwd = path.join(root, 'migration');
  fs.mkdirSync(cwd);
  for (const file of ['build.mjs', 'package.json']) {
    fs.copyFileSync(path.join(migration, file), path.join(cwd, file));
  }
  for (const file of [
    'templates/index.html', 'templates/difficulty.html', 'game/worker.js',
    'game/static/nex/app.js', 'game/static/nex/chess.js', 'game/static/nex/chess.LICENSE.txt',
  ]) {
    const dest = path.join(root, file);
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    const text = fs.readFileSync(path.join(source, file), 'utf8');
    fs.writeFileSync(dest, text.replace(/\r?\n/g, '\r\n'));
  }
  execFileSync(process.execPath, ['build.mjs'], {
    cwd, env: { ...process.env, CHESS_SOURCE: root },
  });
  const output = file => fs.readFileSync(path.join(cwd, 'dist', file), 'utf8');
  assert.match(output('index.html'), /data-tgcloud="1"/);
  assert.match(output('offline/index.html'), /data-offline="1"/);
  const app = output('static/nex/app.js');
  assert.ok(app.includes('report = await api("admin/export/"'));
  assert.ok(!app.includes('Stockfish'));
  assert.ok(!app.includes('#unrealStart,#leagueLink,#botOptions'));
  assert.match(app, /tg\.Serverless\.call\("chess",/);
  assert.ok(!app.includes('fetch("/api/" + path, opts)'));
  assert.ok(app.includes('if (offlineShell || !navigator.onLine || !tg?.initData)'));
  const bridge=app.slice(app.indexOf('async function api(path, data)'),app.indexOf('function page(next)'));
  const calls=[];
  const sandbox={URLSearchParams,performance,setTimeout,clearTimeout,offlineShell:false,latency:0,
    localizeData:x=>x,GameAudio:{response(){}},tg:{Serverless:{call(name,payload,callback){
      calls.push([name,JSON.parse(JSON.stringify(payload))]);
      if(payload.path==='denied')callback({message:'Access denied'});
      else callback(null,{ok:true});
    }}}};
  const request=vm.runInNewContext(bridge+';api',sandbox);
  await request('auth',{initData:'do-not-forward'});
  assert.deepEqual(calls[0],['chess',{path:'auth',query:{},data:{}}]);
  await request('leaders?category=rapid&friends=1');
  assert.deepEqual(calls[1][1].query,{category:'rapid',friends:'1'});
  await assert.rejects(request('denied'),/Access denied/);
  execFileSync(process.execPath, ['--check', 'dist/static/nex/app.js'], { cwd });
});
