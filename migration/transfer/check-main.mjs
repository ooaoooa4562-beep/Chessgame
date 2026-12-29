import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {stripVTControlCharacters} from 'node:util';
import {randomBytes} from 'node:crypto';

const here=path.dirname(fileURLToPath(import.meta.url));
const root=path.dirname(here);
const modules=['rules.js','competition.js','engine.js'];
const stop=message=>{throw Error(message)};
const directory=p=>{
  const stat=fs.lstatSync(p,{throwIfNoEntry:false});
  if(!stat?.isDirectory()||stat.isSymbolicLink())stop('Не найдена обычная папка '+p);
};
export function cliCommand(linked){
  const cli=[root,linked].map(p=>path.join(p,'node_modules','@tgcloud','cli'))
    .find(p=>fs.existsSync(path.join(p,'package.json'))&&JSON.parse(fs.readFileSync(path.join(p,'package.json'),'utf8')).version==='0.3.0');
  if(!cli)stop('Нужна версия CLI из проекта. Выполни npm.cmd ci --ignore-scripts и повтори проверку.');
  return args=>{
    const result=spawnSync(process.execPath,[path.join(cli,'bin','tgcloud.js'),...args],{
      cwd:linked,stdio:['ignore','pipe','pipe'],encoding:'utf8',timeout:90000,
      shell:false,windowsHide:true,env:{...process.env,NO_COLOR:'1',TGCLOUD_NO_PAGER:'1'}});
    // Neither stderr nor raw webhook output may appear in the shareable report.
    if(result.status!==0)stop('Ошибка TGCloud при выполнении '+args[0]+'. Проверь сеть и авторизацию CLI.');
    return stripVTControlCharacters(result.stdout||'');
  };
}
export function webhookInfo(output){
  const url=output.match(/^\s*url:\s*([^\r\n]+)/m)?.[1]?.trim();
  const pending=output.match(/pending updates:\s*(\d+)/)?.[1]??'?';
  let kind='unknown';
  if(url==='(none set)')kind='none';
  else if(url?.startsWith('https://')){
    try{
      const host=new URL(url).hostname;
      kind=host.endsWith('.onrender.com')?'Render':output.includes('✓ in sync')?'TGCloud':'external';
    }catch{}
  }
  return kind+' / pending='+pending;
}
export function checkMain(linked,run,source=path.join(root,'..')){
  directory(linked);
  const base=path.join(linked,'tgcloud'),lib=path.join(base,'lib'),tasks=path.join(base,'tasks');
  for(const dir of [base,lib,tasks])directory(dir);
  const checkId=()=>{
    if(!/^Linked to app8895800324 \(saved\)\r?$/m.test(run(['status'])))stop('CLI не подтвердил привязку к Chessgame. Проверка остановлена.');
  };
  checkId();
  const before=webhookInfo(run(['webhook']));
  const tag='chessProbe'+randomBytes(8).toString('hex');
  const folder=path.join(lib,tag),task=path.join(tasks,tag+'.js');
  const created=[];
  const put=(dest,body)=>{
    fs.writeFileSync(dest,body,{flag:'wx'});
    created.push([dest,body]);
  };
  fs.mkdirSync(folder);
  let result;
  try{
    for(const name of modules)put(path.join(folder,name),fs.readFileSync(path.join(root,'tgcloud/lib',name),'utf8'));
    put(path.join(folder,'chess.js'),fs.readFileSync(path.join(source,'game/static/nex/chess.js'),'utf8'));
    put(task,fs.readFileSync(path.join(here,'main-probe.js'),'utf8').replaceAll('PROBE_NAME',tag));
    const output=run(['run','tasks/'+tag,'{}']);
    result=output.match(/^< (CHESS_CHECK_[A-Z_]+)(?:[ \t]+\d+ms)?\r?$/m)?.[1];
  }finally{
    for(const [file,content] of created.reverse()){
      if(fs.existsSync(file)&&fs.readFileSync(file,'utf8')===content)fs.unlinkSync(file);
    }
    fs.rmdirSync(folder);
  }
  if(result!=='CHESS_CHECK_OK')stop(result||'Ответ TGCloud не распознан. Успех не подтверждён.');
  checkId();
  const after=webhookInfo(run(['webhook']));
  return ['CHESS_CHECK_OK','Webhook before: '+before,'Webhook after: '+after,'No deployment or data import.'].join('\n');
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  try{
    if(process.env.TGCLOUD_TOKEN||process.env.TGCLOUD_DEBUG)stop('Открой терминал без TGCLOUD_TOKEN и TGCLOUD_DEBUG.');
    const linked=path.resolve(process.argv[2]||'D:/Chess_gameebot');
    console.log('Проверяю подключение, шахматные правила, Elo и SQLite…');
    console.log(checkMain(linked,cliCommand(linked)));
  }catch(e){console.error(e.message);process.exitCode=1}
}
