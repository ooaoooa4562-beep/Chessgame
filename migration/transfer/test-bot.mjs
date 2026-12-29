// Fresh test bot only. The official CLI reads the secret directly from the terminal.
// Never accept a token as an argument or reuse a parent project's credentials.
import {existsSync, mkdirSync, mkdtempSync, lstatSync, readdirSync} from 'node:fs';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {spawnSync} from 'node:child_process';
import {createInterface} from 'node:readline/promises';
import {stripVTControlCharacters} from 'node:util';
import path from 'node:path';
import {writeStage} from './write-stage.mjs';

const root=fileURLToPath(new URL('../',import.meta.url));
const cli=path.join(root,'node_modules/@tgcloud/cli/bin/tgcloud.js');
const requireSafe=(ok,msg)=>{if(!ok)throw Error(msg)};
export function testId(status){
  const match=status.match(/^Linked to app([1-9]\d*) \(saved\)\r?$/m);
  const id=Number(match?.[1]);
  requireSafe(Number.isSafeInteger(id)&&id!==8895800324,'Остановка. Нужен отдельный тестовый бот.');
  return id;
}
export function checkParents(dir){
  for(let p=path.resolve(dir);;p=path.dirname(p)){
    requireSafe(!existsSync(path.join(p,'.tgcloud')),'В родительской папке уже привязан бот. Запусти из отдельной копии GitHub.');
    if(path.dirname(p)===p)break;
  }
}
export function verifyEmpty(cliRun,id){
  const summary=cliRun(['fetch']);
  requireSafe(/^Snapshot updated — 0 modules \(revision 0\)\r?$/m.test(summary),
    'Проект не пуст или ревизию подтвердить не удалось. Нужен новый бот.');
  requireSafe(testId(cliRun(['status']))===id,'Изменился ID бота.');
}
export function identify(cliRun,id){
  const output=cliRun(['run','endpoints/restore','{action:"identify"}','--ctx','{initData:{user:{id:8261666607}}}']);
  // Parse only the CLI return line, never the request header or a log.
  const result=output.match(/^< (\{[^\r\n]+\})(?:[ \t]+\d+ms)?\r?$/m)?.[1]||'';
  const actual=Number(result.match(/[{,]id:(\d+)[,}]/)?.[1]);
  const name=result.match(/[{,]username:['"]([a-zA-Z0-9_]+)['"][,}]/)?.[1];
  requireSafe(name&&actual===id&&id!==8895800324,'Telegram не подтвердил ID и имя тестового бота.');
  return name;
}
export async function deployTest({run,id,ask}){
  verifyEmpty(run,id);
  const username=identify(run,id);
  run(['migrate','--local','--dry-run'],true);
  const answer=await ask(username,id);
  if(answer.trim().toLowerCase()!=='@'+username.toLowerCase())return false;
  verifyEmpty(run,id);
  requireSafe(identify(run,id)===username,'Имя изменилось. Публикация отменена.');
  run(['push'],true);
  requireSafe(testId(run(['status']))===id,'Изменился ID бота. Миграция остановлена.');
  requireSafe(identify(run,id)===username,'Имя изменилось. Миграция остановлена.');
  run(['migrate','--safe'],true);
  run(['migrate','--dry-run'],true);
  return true;
}
function nodeStep(args,cwd,show=true){
  const result=spawnSync(process.execPath,args,{cwd,encoding:'utf8',windowsHide:false,
    stdio:show?'inherit':['ignore','pipe','pipe'],shell:false,
    env:{...process.env,NO_COLOR:'1',TGCLOUD_NO_PAGER:'1'}});
  if(result.status!==0){
    const detail=show?'':stripVTControlCharacters((result.stderr||'')+' '+(result.stdout||''))
      .replace(/app\d+:[^\s]+/gi,'[скрыто]').slice(-450);
    throw Error('Команда не завершилась успешно. '+detail);
  }
  return stripVTControlCharacters(result.stdout||'');
}
async function main(){
  requireSafe(process.stdin.isTTY&&process.stdout.isTTY,'Используй интерактивный терминал VS Code.');
  requireSafe(!process.env.TGCLOUD_TOKEN&&!process.env.TGCLOUD_DEBUG,'Отключи переменные TGCLOUD_TOKEN и TGCLOUD_DEBUG в этом терминале.');
  requireSafe(existsSync(cli),'Сначала выполни npm.cmd ci --ignore-scripts');
  const base=path.join(root,'restore-stage');
  checkParents(base);
  if(existsSync(base))requireSafe(!lstatSync(base).isSymbolicLink(),'Не используй ссылку для restore-stage.');
  nodeStep(['build.mjs'],root);
  nodeStep(['--test',...readdirSync(path.join(root,'tests')).filter(f=>f.endsWith('.test.mjs')).map(f=>'tests/'+f)],root);
  mkdirSync(base,{recursive:true});
  const dir=mkdtempSync(path.join(base,'test-'));
  const run=(args,show=false)=>nodeStep([cli,...args],dir,show);
  console.log('Проект проверки',dir);
  console.log('Вставь CLI Access Token НОВОГО тестового бота только в скрытое поле TGCloud.');
  run(['login'],true);
  const id=testId(run(['status']));
  writeStage(dir,id);
  const done=await deployTest({run,id,ask:async(name,id)=>{
    console.log('Telegram подтвердил @'+name+' (ID '+id+'). Будет опубликован только импортёр и создана его схема.');
    const rl=createInterface({input:process.stdin,output:process.stdout});
    try{return await rl.question('Сверь имя с BotFather. Для публикации введи @'+name+' или нажми Enter для отмены > ')}
    finally{rl.close()}
  }});
  console.log(done?'Проверь результат миграции в выводе CLI. Персональные данные ещё не загружены.':'Публикация отменена.');
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)
  main().catch(e=>{console.error(e.message);process.exitCode=1});
