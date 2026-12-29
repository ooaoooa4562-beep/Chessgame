import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const here=path.dirname(fileURLToPath(import.meta.url));
const root=path.resolve(process.env.CHESS_SOURCE||path.join(here,'..'));
const dist=path.join(here,'dist'),lib=path.join(here,'tgcloud/lib');
// Git can check out CRLF on Windows. Keep multiline matches independent of the checkout.
const read=p=>fs.readFileSync(path.join(root,p),'utf8').replace(/\r\n?/g,'\n');
const replaceExactly=(s,a,b)=>{if(!s.includes(a)||s.indexOf(a)!==s.lastIndexOf(a))throw Error('Source layout changed: '+a);return s.replace(a,b)};
const asset=path.join(root,'game/static/nex');
fs.mkdirSync(lib,{recursive:true});
for(const file of ['chess.js','chess.LICENSE.txt'])fs.copyFileSync(path.join(asset,file),path.join(lib,file));
const {Chess}=await import('./tgcloud/lib/chess.js');
const squares=Array.from({length:64},(_,i)=>'abcdefgh'[i%8]+(1+Math.floor(i/8)));
const pos=s=>squares.indexOf(s);
const distance=(a,b)=>Math.max(Math.abs(pos(a)%8-pos(b)%8),Math.abs(Math.floor(pos(a)/8)-Math.floor(pos(b)/8)));
function fen(bk,wk,piece,sq){
  const board=Array(64).fill('');board[pos(bk)]='k';board[pos(wk)]='K';board[pos(sq)]=piece;
  const ranks=[];for(let rank=7;rank>=0;rank--){let row='',empty=0;for(let file=0;file<8;file++){const p=board[rank*8+file];if(!p)empty++;else{if(empty)row+=empty;empty=0;row+=p}}if(empty)row+=empty;ranks.push(row)}
  return ranks.join('/')+' w - - 0 1';
}
const puzzles=[];
for(const piece of ['Q','R']){
  let found=0;
  outer:for(const bk of ['a8','h8','a1','h1'])for(const wk of squares){
    if(distance(bk,wk)<2||distance(bk,wk)>3)continue;
    for(const sq of squares){
      if(sq===bk||sq===wk)continue;
      const f=fen(bk,wk,piece,sq),b=new Chess(f);
      // Legal start: the nonmoving black king must not already be checked.
      if(b.isAttacked(bk,'w')||b.isGameOver())continue;
      const solutions=[];for(const m of b.moves({verbose:true})){b.move(m.lan);if(b.isCheckmate())solutions.push(m.lan);b.undo()}
      if(solutions.length!==1)continue;
      puzzles.push({id:'endgame-'+String(puzzles.length+1).padStart(2,'0'),fen:f,solution:solutions[0]});
      if(++found===25)break outer;
    }
  }
}
if(puzzles.length!==50)throw Error('Puzzle generation failed');
fs.writeFileSync(path.join(lib,'puzzle-data.js'),'export const puzzles = '+JSON.stringify(puzzles,null,2)+';\n');
fs.rmSync(dist,{recursive:true,force:true});
fs.mkdirSync(path.join(dist,'static'),{recursive:true});
fs.cpSync(asset,path.join(dist,'static/nex'),{recursive:true});
let html=read('templates/index.html'),template=read('templates/difficulty.html');
const choices=[[1,'Новичок',.05],[10,'Любитель',.1],[20,'Средний',.3],[30,'Опытный',.5],[40,'Эксперт',1],[50,'Мастер',2],[60,'Кошмар',3],[70,'Непредсказуемый',4],[80,'Невозможный',5],[90,'GrandMaster',8],[95,'Titan',12],[100,'Absolute',15],[101,'NEXUS',18]];
for(const picker of ['level','autoLevel']){
  let section=template.replace(/\{% if picker == "level" %\}([\s\S]*?)\{% endif %\}/g,(_,inside)=>picker==='level'?inside:'');
  section=section.replace(/\{% for level, config in bot_levels.items %\}[\s\S]*?\{% endfor %\}/,choices.map(([n,label,cap])=>'<option value="'+n+'" data-cap="'+cap+'"'+(n===10?' selected':'')+(n===101?' hidden disabled':'')+'>'+n+' · '+label+'</option>').join('\n')).replaceAll('{{ picker }}',picker);
  html=replaceExactly(html,'{% include "difficulty.html" with picker="'+picker+'" %}',section);
}
html=replaceExactly(html,'{% if offline %}data-offline="1"{% endif %} data-csrf="{{ csrf }}" data-bot="{{ bot_username }}"','data-tgcloud="1" data-csrf="" data-bot=""');
if(/\{%|\{\{/.test(html))throw Error('Unrendered Django template');
html=html.replace('<title>Chess</title>','<title>Chess · TGCloud preview</title>').replace('Play, solve daily chess puzzles and review your games with Stockfish.','Telegram Serverless test build.');
let app=read('game/static/nex/app.js');
const apiStart=app.indexOf('async function api(path, data)');
const start=app.indexOf('  const opts = {',apiStart);
const end=app.indexOf('  try {\n    GameAudio.response(path, data, j);',start);
if(apiStart<0||start<0||end<0)throw Error('game/static/nex/app.js: missing API adapter anchor in api(path, data)');
app=app.slice(0,start)+`  if (!tg?.Serverless?.call) throw Error("Открой Chess в Telegram.");
  const started = performance.now();
  const j = await new Promise((resolve,reject) => {
    const timer = setTimeout(() => reject(Error("Сервер не ответил. Повтори попытку.")),30000);
    const [route, query=""] = path.split("?");
    tg.Serverless.call("chess", { path: route, query: Object.fromEntries(new URLSearchParams(query)), data: data && route !== "auth" ? data : {} }, (err, result) => {
      clearTimeout(timer);
      if(err) reject(Error(err.message || "Ошибка сервера")); else resolve(result);
    });
  });
  latency = Math.round(performance.now()-started);
`+ app.slice(end);
app=replaceExactly(app,'  if (!navigator.onLine || !id || socket || Date.now() < socketRetry || !window.WebSocket) return;','  // TGCloud has no documented WebSocket API; existing polling continues.\n  return;');
app=replaceExactly(app,'if (offlineShell || !navigator.onLine) {\n      localHome();','if (offlineShell || !navigator.onLine || !tg?.initData) {\n      localHome();');
app=replaceExactly(app,'    account = j;','    account = j;\n    document.body.dataset.bot = j.bot_username || "";');
html=html.replace('Переподключить Telegram','Проверить Telegram API');
const csvStart=app.indexOf('      r = await fetch(',app.indexOf('$("adminExport").onclick'));
const csvEnd=app.indexOf('      a = node("a");',csvStart);
if(csvStart<0||csvEnd<0)throw Error('Admin export block missing');
app=app.slice(0,csvStart)+String.raw`      report = await api("admin/export/" + key + "?offset=" + adminOffset + "&q=" + encodeURIComponent($("adminSearch").value));
    const quote = value => {
      const raw=String(value ?? "");
      const safe=/^[\s]*[=+@-]/.test(raw) ? "'"+raw : raw;
      return '"' + safe.replaceAll('"','""') + '"';
    };
    const csv=[report.fields,...report.items.map(row=>report.fields.map(field=>row[field]))]
      .map(row=>row.map(quote).join(",")).join("\r\n");
    const url=URL.createObjectURL(new Blob(["\ufeff",csv],{type:"text/csv;charset=utf-8"})),
`+app.slice(csvEnd);
html=html.replaceAll('Stockfish','Chess JS');
app=app.replaceAll('Stockfish','Chess JS');
const studio=path.join(dist,'static/nex/studio.js');
if(fs.existsSync(studio))fs.writeFileSync(studio,read('game/static/nex/studio.js').replaceAll('Stockfish','Chess JS'));
fs.writeFileSync(path.join(dist,'static/nex/app.js'),app);
fs.writeFileSync(path.join(dist,'index.html'),html);
fs.mkdirSync(path.join(dist,'offline'),{recursive:true});
fs.writeFileSync(path.join(dist,'offline/index.html'),html.replace('data-tgcloud="1"','data-tgcloud="1" data-offline="1"'));
fs.writeFileSync(path.join(dist,'chess-sw.js'),read('game/worker.js').replace('chess-offline-v4.0.0','chess-offline-tgcloud-preview-1').replaceAll('"/offline/"','"/offline/index.html"'));
console.log('Built original Chessgame shell and '+puzzles.length+' server-validated puzzles. Preview only.');
