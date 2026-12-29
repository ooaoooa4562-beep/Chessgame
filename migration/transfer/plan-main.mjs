// The CLI reads schema.js relative to the linked project. Preserve its exact
// original file and never copy credentials or touch the webhook configuration.
import fs from 'node:fs';
import path from 'node:path';
import {createInterface} from 'node:readline/promises';
import {pathToFileURL} from 'node:url';
import {checkMain,cliCommand,webhookInfo} from './check-main.mjs';
import {keys} from './layout.js';

const schema=fs.readFileSync(new URL('../tgcloud/schema.js',import.meta.url),'utf8');
const tables=new Set([...keys,'events','transfer'].map(s=>'chess_'+s));
const indexes=new Set([
  ...['white_recent','black_recent','elo_seq','white_elo','black_elo','waiting_casual'].map(k=>'chess_rooms.chess_'+k),
  'chess_runs.chess_one_active_run',
  ...['friendships.friend','solved.solved','medals.medal','analysis.analysis','deliveries.delivery']
    .map(k=>'chess_'+k.replace('.','.chess_')+'_pair')
]);
const create='CREATE 8895800324';
const ensure=(ok,msg)=>{if(!ok)throw Error(msg)};
export function classify(plan){
  ensure(!/\b(?:drop|alter|delete|update|truncate|warning|manual)\b/i.test(plan),
    'В плане есть изменения существующих объектов или предупреждение. Проверка остановлена.');
  if(!plan.includes('@@')&&!plan.includes('Schema out of sync')&&/^No schema changes\. Database is in sync with your local tgcloud[\\/]schema\.js\.\r?$/m.test(plan))
    return {tables:0,indexes:0};
  const header=plan.match(/^Schema out of sync — (\d+) changes?:\r?$/m);
  const items=[...plan.matchAll(/^@@ (.+?): (.+?) @@\r?$/gm)];
  ensure(!plan.includes('No schema changes')&&header&&Number(header[1])===items.length&&items.length>0&&plan.includes('(dry-run — nothing was applied)'),
    'Не удалось подтвердить план TGCloud. Изменения не применены.');
  const created=new Set(),seen=new Set();
  for(const [,target,kind] of items){
    ensure(!seen.has(target)&&((kind==='new table'&&tables.has(target))||(kind==='new index'&&indexes.has(target))),
      'Допускаются только новые таблицы и индексы Chessgame.');
    seen.add(target);
    if(kind==='new table')created.add(target);
  }
  ensure(created.size===tables.size,'Часть таблиц уже существует. Автоматическое применение отключено.');
  return {tables:created.size,indexes:items.length-created.size,preview:plan.trim()};
}
export function withSchema(linked,fn){
  const base=path.join(linked,'tgcloud');
  const file=path.join(base,'schema.js');
  const backup=path.join(base,'schema.js.chess-original');
  ensure(fs.lstatSync(base).isDirectory()&&fs.lstatSync(file).isFile(),'Нужен обычный файл tgcloud/schema.js.');
  ensure(!fs.existsSync(backup),'Найдена резервная копия schema.js.chess-original. Проверь предыдущий запуск.');
  if(fs.readFileSync(file,'utf8')===schema)return fn();
  // Exclusive hard link gives us a recoverable original even on interruption.
  fs.linkSync(file,backup);
  fs.unlinkSync(file);
  try{
    fs.writeFileSync(file,schema,{flag:'wx'});
    return fn();
  }finally{
    if(fs.existsSync(file)){
      ensure(fs.lstatSync(file).isFile()&&fs.readFileSync(file,'utf8')===schema,
        'Файл изменился во время проверки. Исходник сохранён в schema.js.chess-original.');
      fs.unlinkSync(file);
    }
    fs.linkSync(backup,file);
    fs.unlinkSync(backup);
  }
}
export function checkLink(run){
  ensure(/^Linked to app8895800324 \(saved\)\r?$/m.test(run(['status'])),'Привязка бота изменилась.');
  const before=webhookInfo(run(['webhook']));
  ensure(before==='TGCloud / pending=0','Проверь вебхук и очередь. Ожидается TGCloud / pending=0.');
}
export function dryRun(linked,run){
  checkLink(run);
  return classify(withSchema(linked,()=>run(['migrate','--local','--dry-run'])));
}
export async function prepare(linked,run,ask,report=console.log){
  const plan=dryRun(linked,run);
  if(!plan.tables){report('SCHEMA_READY');return}
  report('SCHEMA_PLAN  tables='+plan.tables+'  indexes='+plan.indexes);
  if((await ask()).trim()!==create){report('PREVIEW_ONLY');return}
  checkLink(run);
  withSchema(linked,()=>{
    const fresh=classify(run(['migrate','--local','--dry-run']));
    ensure(fresh.preview===plan.preview,'План изменился. Повтори проверку.');
    checkLink(run);
    ensure(fs.readFileSync(path.join(linked,'tgcloud/schema.js'),'utf8')===schema,'Локальная схема изменилась.');
    run(['migrate','--local','--safe']);
  });
  ensure(dryRun(linked,run).tables===0,'Проверь остаток изменений. Не запускай push.');
  report('SCHEMA_READY');
}
export async function askConsole(question){
  if(!process.stdin.isTTY||!process.stdout.isTTY)return '';
  const rl=createInterface({input:process.stdin,output:process.stdout});
  try{return await rl.question(question)}finally{rl.close()}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  try{
    ensure(!process.env.TGCLOUD_TOKEN&&!process.env.TGCLOUD_DEBUG,'Отключи переменные TGCLOUD_TOKEN и TGCLOUD_DEBUG.');
    const linked=path.resolve(process.argv[2]||'D:/Chess_gameebot'),run=cliCommand(linked);
    console.log(checkMain(linked,run));
    await prepare(linked,run,()=>askConsole('Создать пустые таблицы в TGCloud основного бота? Введи '+create+' или нажми Enter для отмены > '));
  }catch(e){console.error(e.message);process.exitCode=1}
}
