import {Board,gameBoard,soundFor} from "./board.js";
import {icon} from "./art.js";
import {moveList,bindSeek,scrubber,showMoves} from "./play.js";
import {plot,bindPlot} from "./chart.js";
import {$,api,app,btn,bus,copy,ctx,empty,esc,fail,formSubmit,go,heading,iButton,line,modal,nav,pager,pill,prettyDate,tabBar,toggle} from "./ui.js";

const states={idle:"Без оценки",queued:"В очереди",running:"Идёт анализ",stopping:"Остановка",stopped:"Приостановлено",ready:"Готово",failed:"Ошибка анализа"};
const active=study=>["queued","running","stopping"].includes(study.status);
const classes={
 Brilliant:["Блестящий","Лучший ход с жертвой, сохраняющий позицию и превосходящий второй вариант минимум на 8 п. п."],
 Great:["Сильнейший","Лучший ход с отрывом от второго варианта минимум на 10 п. п."],
 Best:["Лучший","Первая линия Stockfish."],
 Excellent:["Отличный","Потеря менее 2 п. п."],
 Good:["Хороший","Потеря от 2 до 6 п. п."],
 Inaccuracy:["Неточность","Потеря от 6 до 12 п. п."],
 Mistake:["Ошибка","Потеря от 12 до 25 п. п."],
 Missed:["Упущенный шанс","Оценка упала с 75 % или выше до 60 % или ниже."],
 Blunder:["Грубая ошибка","Потеря от 25 п. п."]
};
function criteria(){
 modal("Оценки NEX",`<p>Оценка Stockfish переводится в ожидаемый результат для ходившей стороны. Сравниваем результат до и после хода в процентных пунктах. Для лучшего хода потеря равна нулю. Упущенный шанс имеет приоритет перед порогами потерь.</p>
 <div class="stack">${Object.entries(classes).map(([key,[name,text]])=>`<div><b class="tag-${key}">${key} · ${name}</b><p>${text}</p></div>`).join("")}</div>
 <p>Точность хода равна 100 × exp(−потеря / 17). Точность партии — среднее по ходам игрока. Глубина ограничена ресурсами сервера, оценки приблизительны.</p>${btn("close","Понятно","","primary")}`);
}
export async function analysis(s){
 if(s.id)return review(s);
 const first=await s.get("studies");
 if(!s.active)return;
 let tab="pgn",page=1,token=0;
 s.mount(`<div class="page">${heading("Анализ партий","Разбирайте ходы и исследуйте варианты со Stockfish.")}
 <div class="library"><section class="paper stack">
 <h2>Новый разбор</h2><div id="source"></div>
 <form id="import-game" class="stack">
  <div id="pgn-input" class="stack"><label>Запись партии PGN<textarea name="pgn" maxlength="48000" rows="7" spellcheck="false" placeholder="Вставьте одну партию в формате PGN"></textarea></label>
  <input type="file" name="file" hidden accept=".pgn,.txt,application/x-chess-pgn,text/plain">
  ${btn("file","Выбрать файл","upload","subtle")}
  <small>Загружается основная линия до 600 полуходов.</small></div>
  <div id="fen-input" class="stack" hidden><label>Позиция FEN<textarea name="fen" maxlength="128" rows="4" spellcheck="false" placeholder="Положение фигур, ход, рокировки…"></textarea></label>
  ${btn("initial","Начальная позиция","board","subtle")}${toggle("chess960","Chess960",false)}</div>
  <button type="submit" class="btn primary">${icon("analysis",19)}Открыть позицию</button>
 </form>
 <p class="explain">Во время рейтинговой партии и поиска соперника разбор недоступен.</p>
 </section>
 <div class="stack"><section class="paper history-link">${line("history","Разобрать свою партию","Выбрать из истории",nav("history"))}</section>
 <section class="paper stack"><h2>Мои разборы</h2><div id="studies"></div></section></div></div></div>`);
 const form=$("#import-game"),f=form.elements;
 function source(){
  $("#source").innerHTML=tabBar({pgn:"Партия PGN",fen:"Позиция FEN"},tab,"source");
  for(const name of ["pgn","fen"]){
   $("#"+name+"-input").hidden=tab!==name;f[name].required=tab===name;
  }
 }
 function library(data){
  $("#studies").innerHTML=data.items.length?`<div class="list">${data.items.map(t=>line("analysis",t.title,states[t.status]+" · "+prettyDate(t.created),nav("analysis",t.id))).join("")}</div>${pager(page,data.more)}`:empty("analysis","Пока нет разборов","Загрузите PGN, укажите FEN или выберите завершённую игру.");
 }
 source();library(first);
 s.delegate(app,"[data-source]",el=>{tab=el.dataset.source;source()});
 s.delegate(app,"[data-page]",async el=>{
  const id=++token,num=+el.dataset.page;
  const data=await s.get("studies?page="+num);
  if(id===token&&s.active){page=num;library(data)}
 });
 s.actions(app,{file:()=>f.file.click(),initial:()=>{f.fen.value=ctx.me.preview.fen;f.chess960.checked=false}});
 s.on(f.file,"change",async()=>{
  const file=f.file.files[0];if(!file)return;
  try{
   if(file.size>120000)throw Error("Файл PGN слишком большой");
   const text=(await file.text()).replace(/^\uFEFF/,"").trim();
   if(text.length>48000)throw Error("Допускается до 48 000 символов PGN");
   f.pgn.value=text;
  }catch(e){f.pgn.value="";f.pgn.setCustomValidity(e.message);f.pgn.reportValidity();f.pgn.setCustomValidity("")}
  finally{f.file.value=""}
 });
 formSubmit(s,form,async data=>{
  const study=await api("studies",tab==="pgn"?{pgn:data.get("pgn")}:{fen:data.get("fen"),chess960:data.has("chess960")});
  if(s.active)go("analysis",study.id,{data:study});
 });
}

const score=p=>!p?"—":p.mate===0?"Мат":p.mate!=null?(p.mate>0?"+":"−")+"M"+Math.abs(p.mate):(p.cp>0?"+":"")+(p.cp/100).toFixed(2);
const turn=fen=>fen.split(" ")[1]==="w"?"white":"black";
function number(study,i){
 if(i===0)return "Начало";
 const offset=turn(study.start_fen)==="black"?1:0;
 const n=Number(study.start_fen.split(" ")[5])+Math.floor((i-1+offset)/2);
 return n+((i+offset)%2?". ":"… ")+study.frames[i-1].san;
}
function advantage(study,index){
 const list=study.positions;
 if(list.length<2)return "";
 const labels=list.map((p,i)=>number(study,i)+" · "+score(p));
 return plot({values:list.map(p=>p.cp),limits:[-600,600],scale:["−6","+6","0"],labels,title:"Оценка позиции в пешках со стороны белых",index,axis:["Начало",number(study,list.length-1)]});
}
function variations(p,over){
 if(!p)return "";
 if(!p.lines.length)return `<p class="explain">${p.mate===0?"Мат на доске.":"Ничейная позиция."}</p>`;
 return `<div class="alternatives">
 <div class="panel-heading"><strong>Лучшие варианты</strong><small>Глубина ${p.depth}</small></div>
 ${p.lines.map(line=>`<button class="variation" ${over?"disabled":""} data-variation="${esc(line.move)}" title="Сыграть ${esc(line.san)}">
 <b>${score(line)}</b><span>${esc(line.variation)}</span>${icon("chevron",16)}</button>`).join("")}</div>`;
}
function accuracy(study){
 const pct=n=>n==null?"—":n+"%";
 return `<div class="accuracy"><small>Точность</small><span><i></i>Белые <b>${pct(study.accuracy.white)}</b></span><span><i></i>Чёрные <b>${pct(study.accuracy.black)}</b></span></div>`;
}
function summaryTable(study){
 return `<details id="report-table"><summary>Оценки по ходам</summary><table class="evaluations">
 <thead><tr><th scope="col">Ход</th><th scope="col">Оценка</th><th scope="col">Класс</th><th scope="col">Точность</th></tr></thead>
 <tbody>${study.positions.map((p,i)=>{
  const tag=study.tags[i-1];
  return `<tr><th scope="row"><button class="link" data-ply="${i}">${esc(number(study,i))}</button></th>
   <td>${score(p)}</td><td class="tag-${tag?.class||""}">${tag?.class||"—"}</td><td>${tag?tag.accuracy+"%":"—"}</td></tr>`;
 }).join("")}</tbody></table></details>`;
}

async function review(s){
 const path="studies/"+s.id;
 let study=s.data?.id===s.id?s.data:await s.get(path);
 if(!s.active)return;
 let index=s.data?.focus??0;
 const count=()=>study.frames.length;
 s.mount(`<div class="arena review">
 <section class="stage">
 <div class="panel-heading"><button class="text-btn" ${nav("analysis")}>${icon("back",17)}К разборам</button>
 <div class="align">${iButton("copyFen","copy","Скопировать FEN")}<a class="btn small subtle" href="/api/${path}/pgn" download>${icon("download",16)}PGN</a></div></div>
 <div class="evaluated"><div id="advantage" role="img" aria-label="Оценка пока недоступна"><span></span></div>${gameBoard()}</div>
 <div class="tools" id="seek-tools"></div>
 </section>
 <section class="side paper room-panel analysis-panel">
 <div class="panel-heading"><h1>${esc(study.title)}</h1>${iButton("criteria","hint","Как оцениваются ходы")}</div>
 <div id="program" class="stack"></div>
 <div id="position" aria-live="polite"></div>
 <div id="lines"></div>
 <div class="move-list" id="study-moves"></div>
 <div id="insight"></div>
 <div id="all-scores"></div>
 </section></div>`);
 const board=new Board($("#board"),s,play);
 let seekTimer,recovery,version=0,selection=0,busy=false;
 const cache=new Map();
 const frame=()=>study.frames[index-1];
 const fen=()=>frame()?.fen||study.start_fen;
 function drawBar(){
  const p=study.positions[index];
  const bar=$("#advantage");
  const proportion=p?50+49*Math.tanh(p.cp/380):50;
  bar.classList.toggle("reversed",board.flipped);
  bar.classList.toggle("unknown",!p);
  $("span",bar).style.height=proportion+"%";
  bar.setAttribute("aria-label",p?"Оценка за белых "+score(p):"Оценка пока недоступна");
 }
 function drawPosition(){
  const p=study.positions[index],tag=study.tags[index-1];
  drawBar();
  $("#position").innerHTML=`<div class="panel-heading"><b class="score">${score(p)}</b><b>${esc(number(study,index))}</b>
   ${tag?`<span class="move-class tag-${tag.class}">${tag.class}</span>`:pill(turn(fen())==="white"?"Ход белых":"Ход чёрных")}</div>
   ${tag?`<small>${classes[tag.class][0]} · Потеря ${tag.loss} п. п. · Точность ${tag.accuracy}%</small>`:""}`;
  $("#lines").innerHTML=variations(p,board.state.over);$("#lines").hidden=!p;
  $("#insight").innerHTML=advantage(study,index);$("#insight").hidden=study.positions.length<2;
 }
 function drawEngine(){
  const busy=active(study),state=study.status;
  $("#program").innerHTML=`<div class="panel-heading"><strong>Stockfish</strong>${pill(states[state],state==="ready"?"green":"")}</div>
   ${busy?`<div class="progress"><small role="status">Проверено позиций · ${study.positions.length} / ${study.total}</small><progress value="${study.positions.length}" max="${study.total}" aria-label="Проверено позиций"></progress></div>`:""}
   ${state==="failed"?'<p class="negative explain">Движок не ответил. Повторите попытку позже.</p>':""}
   ${state==="ready"||state==="stopping"?"":busy?btn("stop","Остановить","close","small"):btn("run",state==="stopped"?"Продолжить анализ":"Запустить анализ","analysis","primary")}
   ${study.tags.length?accuracy(study):""}`;
  const expanded=$("#report-table")?.open;
  $("#all-scores").hidden=!study.positions.length;
  $("#all-scores").innerHTML=study.positions.length?summaryTable(study):"";
  if(expanded&&$("#report-table"))$("#report-table").open=true;
  drawPosition();
  clearTimeout(recovery);
  if(busy)recovery=setTimeout(refresh,ctx.lobby?7000:1900);
 }
 function seek(ply,animate=true){
  if(!s.active||ply<0||ply>count())return;
  const previous=index;
  index=ply;
  const id=++selection;
  clearTimeout(seekTimer);
  const current=frame();
  const partial={ply:index,fen:fen(),turn:turn(fen()),check:current?.check,last:current?.uci||"",frames:current?[current]:[],legal:[]};
  const full=cache.get(index);
  board.set({...partial,...full},animate&&index===previous+1);
  if(!full){
   seekTimer=setTimeout(async()=>{
    try{
     const options=await s.get(path+"?ply="+ply);
     if(!s.active||id!==selection||options.fen!==partial.fen)return;
     if(cache.size>25)cache.delete(cache.keys().next().value);
     cache.set(ply,options);
     board.set({...partial,...options});
    }catch(e){if(s.active&&id===selection)fail(e)}
   },animate?70:0);
  }
  const moves=$("#study-moves");
  moves.hidden=!count();
  showMoves(moves,moveList(study.frames.map(f=>f.san),index,turn(study.start_fen)==="black",Number(study.start_fen.split(" ")[5])));
  $("#seek-tools").innerHTML=iButton("flip","flip","Перевернуть доску")+scrubber(index,count())+iButton("branch","branch","Как исследовать вариант");
  drawPosition();
 }
 async function play(move){
  if(busy)return;
  if(frame()?.ply!==index&&index)return;
  if(study.frames[index]?.uci===move){seek(index+1);return}
  const current=index;
  busy=true;version++;
  try{
   const next=await api(path+"/move",{move,ply:current},s.signal);
   if(!s.active)return;
   soundFor(next);
   if(next.id!==study.id){
    go("analysis",next.id,{data:{...next,focus:current+1}});
    return;
   }
   study=next;seek(current+1);drawEngine();
  }finally{busy=false}
 }
 async function refresh(){
  if(!s.active||!active(study))return;
  if(document.hidden||busy||!navigator.onLine){recovery=setTimeout(refresh,3500);return}
  const seq=++version;
  try{
   const latest=await s.get(path);
   if(!s.active||seq!==version)return;
   study=latest;
   drawEngine();
  }catch(e){
   if(!s.active||seq!==version)return;
   if(e.status===409){fail(e);go("analysis","",{replace:true});return}
   recovery=setTimeout(refresh,4500);
  }
 }
 async function control(action){
  if(busy)return;version++;busy=true;
  try{
   const latest=await api(path+"/analyse",{action},s.signal);
   if(!s.active)return;
   study=latest;drawEngine();
  }finally{busy=false}
 }
 board.flip(turn(study.start_fen)==="black");
 seek(index,false);drawEngine();
 bindSeek(s,seek,()=>index,count);
 bindPlot(s,seek);
 s.on(bus,"notice",e=>{if(e.detail.kind==="analysis"&&e.detail.study===s.id)refresh()});
 s.on(bus,"connected",refresh);
 s.on(document,"visibilitychange",()=>{if(!document.hidden)refresh()});
 s.clean(()=>{clearTimeout(seekTimer);clearTimeout(recovery)});
 s.actions(app,{flip:()=>{board.flip();drawBar()},criteria,copyFen:()=>copy(fen()),
  branch:()=>modal("Изучение вариантов",`<p>Выберите позицию стрелками, в записи или на графике. Сыграйте ход на доске или нажмите на предложенную линию. При отклонении от записи сохранится отдельный вариант.</p><p>Оценки даны за белых в пешках. M означает мат. На графике значения ограничены диапазоном от −6 до +6, полная оценка всегда показана числом.</p>${btn("close","Понятно","","primary")}`),
  run:()=>control("start"),stop:()=>control("stop")
 });
 s.delegate(app,"[data-variation]",el=>play(el.dataset.variation));
}
