import {dailyArt,icon} from "./art.js";
import {Board,gameBoard,soundFor} from "./board.js";
import {piece,isWhite} from "./pieces.js";
import {Link} from "./network.js";
import {$,$$,api,app,avatar,btn,bus,confirmAction,copy,ctx,delta,dialog,ends,esc,fail,go,iButton,modal,modes,nav,parseId,pill,pools,prefs,prettyTime,share,shareURL,stored,toast,toggle} from "./ui.js";

const controls={bullet:[[60,0],[60,1],[120,1]],blitz:[[180,0],[180,2],[300,0]],rapid:[[600,0],[600,5],[900,10]],classical:[[1800,0],[1800,20],[3600,30]]};
const modeList={match:["globe","Онлайн","Найти соперника"],friend:["friends","С другом","Создать приглашение"],bot:["bot","Компьютер","Играть со Stockfish"],local:["local","На двоих","Начать партию"]};
const speed=cfg=>{
 if(!cfg.seconds)return "unlimited";
 const time=cfg.seconds+40*cfg.increment;
 return time<180?"bullet":time<600?"blitz":time<1800?"rapid":"classical";
};
export function timeGrid(cfg){
 return `<div class="time-grid">${Object.entries(controls).map(([key,row])=>`<div class="time-group"><div class="kind ${key}">${icon(key,18)}<span>${pools[key]}</span></div>${row.map(([seconds,increment])=>`<button type="button" aria-pressed="${cfg.seconds===seconds&&cfg.increment===increment}" data-seconds="${seconds}" data-increment="${increment}">${prettyTime(seconds,increment)}</button>`).join("")}</div>`).join("")}</div>`;
}
function customTime(cfg,changed){
 const s=modal("Контроль времени",`${timeGrid(cfg)}
 <div class="row"><button class="btn" data-seconds="0" data-increment="0">${icon("infinity",20)}Без времени</button>
 <button class="btn" data-seconds="300" data-increment="3">5 + 3</button></div>
 <h3>Свой контроль</h3>
 <form class="stack" id="custom">
 <div class="fields"><label>Минуты<input type="number" min="0" max="360" required name="minutes" value="${Math.floor(cfg.seconds/60)}" inputmode="numeric"></label>
 <label>Секунды<input name="seconds" type="number" min="0" max="59" required value="${cfg.seconds%60}" inputmode="numeric"></label>
 <label>Добавка, с<input name="inc" type="number" min="0" max="180" required value="${cfg.increment}" inputmode="numeric"></label></div>
 <small>От 10 секунд до 6 часов. Добавка после каждого хода.</small><button class="btn primary">Применить</button></form>`);
 s.delegate(dialog,"[data-seconds]",el=>{dialog.close();changed(+el.dataset.seconds,+el.dataset.increment)});
 s.on($("#custom"),"submit",e=>{
   e.preventDefault();
   const d=new FormData(e.target),time=Number(d.get("minutes"))*60+Number(d.get("seconds"));
   const input=e.target.elements.seconds;
   input.setCustomValidity(time>=10&&time<=21600?"":"Задайте от 10 секунд до 6 часов");
   if(!input.reportValidity())return;
   dialog.close();changed(time,Number(d.get("inc")));
 });
 s.on($("#custom"),"input",e=>e.currentTarget.elements.seconds.setCustomValidity(""));
}
export function clockText(ms){
 const seconds=Math.max(0,Math.ceil(ms/1000));
 if(ms<10000)return "0:"+String(Math.max(0,ms)/1000<10?(Math.max(0,Math.floor(ms/100))/10).toFixed(1):"10.0").padStart(4,"0");
 return Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0");
}
function strip(loc){
 return `<div class="player player-${loc}"><div class="who"></div><div class="clock"><span class="clock-dot"></span><span class="digits"></span></div></div>`;
}
function boardStage(){
 return `<section class="stage">${strip("top")}${gameBoard()}${strip("bottom")}</section>`;
}
function player(loc,p,name,rating,taken="",advantage=0,bot=false){
 const el=$(`.player-${loc} .who`);
 const code=JSON.stringify([p,name,rating,taken,advantage,bot,prefs.pieces]);
 if(el.dataset.view===code)return;
 el.dataset.view=code;
 el.innerHTML=`${avatar(p,bot?"botpic":p?.kind?"empty-pic":"userpic")}<div class="nickname"><div><strong>${esc(name)}</strong>${rating!==null?`<span class="elo">${rating}</span>`:""}</div>
 ${taken?`<div class="captured">${[...taken].sort((a,b)=>"pnbrq".indexOf(a.toLowerCase())-"pnbrq".indexOf(b.toLowerCase())).map(c=>piece(c)).join("")}${advantage>0?`<b>+${advantage}</b>`:""}</div>`:""}</div>`;
}
function face(loc,ms,white,active=false){
 const el=$(`.player-${loc} .clock`);
 const value=ms===null?"∞":clockText(ms);
 const digits=$(".digits",el);
 if(digits.textContent!==value)digits.textContent=value;
 el.classList.toggle("white-clock",white);
 el.classList.toggle("ticking",active);
 el.classList.toggle("low",active&&ms!==null&&ms<10000);
}
function enterRoom(){
 const s=modal("Войти по коду",`<form id="join" class="stack"><label>Код комнаты или ссылка<input name="code" autocomplete="off" required placeholder="Вставьте приглашение"></label>
 <button class="btn primary">Присоединиться</button></form>`);
 s.on($("#join"),"submit",async e=>{
  e.preventDefault();const b=$("button",e.target);b.disabled=true;
  try{const r=await api("join",{id:parseId(e.target.elements.code.value)});dialog.close();go("game",r.id,{data:r})}
  catch(e){fail(e)}finally{b.disabled=false}
 });
}
function studioExtras(cfg){
 if(cfg.mode==="bot"){
  return `<label class="inline-select">Уровень Stockfish<select name="level">${[[1,"Новичок"],[3,"Любитель"],[5,"Средний"],[8,"Опытный"],[12,"Эксперт"],[18,"Мастер"],[20,"Максимум"]].map(([v,label])=>`<option value="${v}" ${cfg.level===v?"selected":""}>${v} · ${label}</option>`).join("")}</select></label>`
 }
 if(cfg.mode==="friend"&&cfg.invite)return `<div class="row"><b>Приглашение @${esc(cfg.invite)}</b>${iButton('clearInvite','close','Убрать получателя')}</div>`;
 return "";
}
export function home(s){
 const me=ctx.me;
 const saved=stored.get("setup",{});
 const cfg={seconds:300,increment:0,mode:"match",rated:me.telegram,chess960:false,level:3,...saved};
 if(!Object.prototype.hasOwnProperty.call(modeList,cfg.mode))cfg.mode="match";
 if(s.data?.invite){cfg.mode="friend";cfg.invite=s.data.invite}
 if(s.data?.mode)cfg.mode=s.data.mode;
 s.mount(`<div class="arena lobby">${boardStage()}<section class="side">
 <div id="active"></div>
 <div id="setup" class="paper"></div>
 <button class="daily" ${nav("puzzles","daily")}><span class="daily-icon">${dailyArt}</span><span class="grow"><strong>Задача дня</strong><small>Мат в ${me.daily} ${me.daily===1?"ход":"хода"}</small></span>${icon("chevron")}</button>
 </section></div>`);
 const setup=$("#setup");
 let submitting=false;
 const allowed=()=>cfg.mode==="match"&&!cfg.chess960&&me.telegram&&me.presets.some(([t,i])=>cfg.seconds===t&&cfg.increment===i);
 const update=(time,inc)=>{cfg.seconds=time;cfg.increment=inc;render()};
 const begin=async(mode=cfg.mode,move="")=>{
  if(submitting)return;
  submitting=true;
  const cta=$(".start",setup);
  cta.disabled=true;
  try{
   let game=await api("new",{seconds:cfg.seconds,increment:cfg.increment,chess960:cfg.chess960,mode,rated:mode==="match"&&allowed()&&cfg.rated,level:cfg.level,invite:mode==="friend"?cfg.invite:undefined});
   if(move&&game.legal.includes(move)){
    try{game=await api(`room/${game.id}/move`,{move,ply:0})}
    catch(e){fail(e);game=await api("room/"+game.id)}
   }
   if(s.active)await go("game",game.id,{data:game});
  }finally{submitting=false;cta.disabled=false}
 };
 const board=new Board($("#board"),s,move=>{
   if(cfg.chess960){toast("Начните партию, чтобы получить позицию Chess960.");return}
   modal("Сделать первый ход?",`<p>Ход <b>${move.slice(0,2)}–${move.slice(2,4)}</b> начнёт тренировочную партию с выбранным контролем времени.</p>${btn("bot","Играть со Stockfish","bot","primary")}${btn("local","Играть на двоих","local")}`,{
     bot:()=>{dialog.close();return begin("bot",move)},local:()=>{dialog.close();return begin("local",move)}
   });
 });
 board.set({...me.preview,turn:"white",can_move:true});
 function render(){
  const canRate=allowed();
  const rated=canRate&&cfg.rated;
  const type=speed(cfg);
  const other=cfg.mode==="bot"?"Stockfish":cfg.mode==="local"?"Чёрные":cfg.invite&&cfg.mode==="friend"?"@"+cfg.invite:"Соперник";
  player("top",{kind:cfg.mode==="bot"?"bot":"profile"},other,null,"",0,cfg.mode==="bot");
  player("bottom",{...me,online:ctx.lobby},cfg.mode==="local"?"Белые":me.name,me.ratings[type]??null);
  for(const where of ["top","bottom"])face(where,cfg.seconds?cfg.seconds*1000:null,where==="bottom");
  const standard=Object.values(controls).flat().some(([t,i])=>cfg.seconds===t&&cfg.increment===i);
  setup.innerHTML=`<div class="panel-heading"><h1>Новая партия</h1>${iButton("settings","sliders","Настройки доски")}</div>
  <div class="mode-grid">${Object.entries(modeList).map(([k,[symbol,name]])=>`<button type="button" data-mode="${k}" aria-pressed="${cfg.mode===k}">${icon(symbol,24)}<span>${name}</span></button>`).join("")}</div>
  <div class="desktop-time"><div class="control-label"><h3>Контроль времени</h3><button class="link" data-act="custom">${standard?"Свой":prettyTime(cfg.seconds,cfg.increment)}${icon("down",15)}</button></div>${timeGrid(cfg)}</div>
  <button type="button" class="compact-time" data-act="custom">${icon(type==="unlimited"?"infinity":type,20)}<b>${prettyTime(cfg.seconds,cfg.increment)}</b>${type!=="unlimited"?pools[type]:""}${icon("down",17)}</button>
  ${studioExtras(cfg)}
  <div class="game-options">
    ${canRate?toggle("rated","Рейтинговая",rated):cfg.mode==="match"?`<button class="hint-btn" data-act="practice">${icon("lock",16)}Без рейтинга</button>`:`<span>Тренировка</span>`}
    ${toggle("chess960","Chess960",cfg.chess960)}
  </div>
  <button type="button" class="btn primary start" data-act="start">${icon("play",21)}${cfg.mode==="friend"&&cfg.invite?"Пригласить друга":modeList[cfg.mode][2]}</button>
  ${cfg.mode==="friend"?`<button class="link join" data-act="join">${icon("link",18)}Войти по коду комнаты</button>`:""}`;
  const {invite,...remember}=cfg;stored.set("setup",remember);
 }
 const active=me.active?.[0];
 if(active)$("#active").innerHTML=`<button class="resume" ${nav("game",active.id)}>${icon("retry",20)}<span>Вернуться в партию · ${modes[active.mode]}</span>${icon("chevron",18)}</button>`;
 render();
 s.on(bus,"connected",render);
 s.delegate(setup,"[data-mode]",el=>{cfg.mode=el.dataset.mode;render()});
 s.delegate(setup,"[data-seconds]",el=>update(+el.dataset.seconds,+el.dataset.increment));
 s.on(setup,"change",e=>{const el=e.target;cfg[el.name]=el.type==="checkbox"?el.checked:Number(el.value);render()});
 s.actions(setup,{custom:()=>customTime(cfg,update),join:enterRoom,start:()=>begin(),clearInvite:()=>{delete cfg.invite;render()},
  practice:()=>modal("Тренировочная партия",`<p>Для рейтинговой игры войдите через Telegram, выберите обычные шахматы и один из стандартных контролей времени. В тренировке Elo останется прежним.</p>${btn("close","Понятно","","primary")}`)
 });
}

const labelForResult={"1-0":"Белые победили","0-1":"Чёрные победили","1/2-1/2":"Ничья","*":"Комната закрыта"};
export function moveList(moves,selected,blackFirst=false,number=1){
 let rows="";
 const offset=Number(blackFirst);
 for(let i=-offset;i<moves.length;i+=2){
  const cell=n=>n<0||n>=moves.length?'<span></span>':`<button type="button" class="notation" data-ply="${n+1}" aria-pressed="${n+1===selected}">${esc(moves[n])}</button>`;
  rows+=`<div class="move-row"><span>${number+(i+offset)/2}.</span>${cell(i)}${cell(i+1)}</div>`;
 }
 return rows;
}
export function scrubber(index,count){
 return `<div class="scrubber">${[["first","В начало",index===0],["prev","Назад на ход",index===0],["next","Вперёд на ход",index===count],["last","В конец",index===count]].map(([k,n,disabled])=>`<button type="button" data-seek="${k}" aria-label="${n}" title="${n}" ${disabled?"disabled":""}>${icon(k,21)}</button>`).join("")}</div>`;
}
export function bindSeek(s,seek,index,total){
 const offset=k=>seek(({first:0,prev:Math.max(0,index()-1),next:Math.min(total(),index()+1),last:total()})[k]);
 s.delegate(app,"[data-ply]",el=>seek(Number(el.dataset.ply)));
 s.delegate(app,"[data-seek]",el=>offset(el.dataset.seek));
 s.on(document,"keydown",e=>{
  if(dialog.open||e.target.closest("input,select,textarea,.board")||!["ArrowLeft","ArrowRight"].includes(e.key))return;
  e.preventDefault();Promise.resolve(offset(e.key==="ArrowLeft"?"prev":"next")).catch(fail);
 });
}
export function showMoves(el,html){
 el.innerHTML=html;
 const current=$('[aria-pressed="true"]',el);
 if(!current)return;
 const container=el.getBoundingClientRect(),r=current.getBoundingClientRect();
 if(r.bottom>container.bottom||r.top<container.top)el.scrollTop+=r.top-container.top-el.clientHeight/2;
 if(r.right>container.right||r.left<container.left)el.scrollLeft+=r.left-container.left-el.clientWidth/2;
}
function invitationPanel(state){
 if(state.mode==="match")return `<div class="finding"><span class="spinner"></span><h2>Ищем соперника</h2><p>${pools[state.pool]} · ${prettyTime(state.seconds,state.increment)}</p><span id="wait-time"></span></div>${btn("cancel","Отменить поиск","close")}`;
 const url=shareURL("room",state.id);
 return `<div class="finding">${icon("invite",38)}<h2>Пригласите друга</h2><p>Партия начнётся, когда соперник присоединится.</p></div>
 <label>Код комнаты<input readonly value="${esc(state.id)}"></label>
 ${btn("share","Поделиться","share","primary")}${btn("copy","Копировать ссылку","copy")}
 ${btn("cancel","Закрыть комнату","close","subtle")}`;
}
function negotiate(r){
 function offer(kind,name,description,value){
  if(value==="incoming")return `<div class="offer"><strong>${description}</strong><div class="row">${btn(kind+"-accept","Принять","check","primary")}${btn(kind+"-decline","Отклонить","close")}</div></div>`;
  if(value==="mine")return `<div class="offer">Предложение отправлено ${btn(kind+"-cancel","Отменить","close","subtle")}</div>`;
  return btn(kind+"-offer",name,kind==="draw"?"draw":"retry",kind==="rematch"?"primary":"");
 }
 if(r.result){
  if(r.event)return `<button class="btn primary" ${nav("tournaments",r.event)}>${icon("trophy")}К турниру</button>`;
  if(r.color==="spectator"||r.result==="*")return "";
  if(r.rematch_room)return `<button class="btn primary" ${nav("game",r.rematch_room)}>Открыть реванш</button>`;
  return offer("rematch","Реванш",r.rated?"Предложен реванш без рейтинга":"Предложен реванш",r.rematch_offer);
 }
 if(r.color==="spectator")return "";
 const online=["friend","match","tournament"].includes(r.mode);
 const claim=r.claim||r.claim_moves?.length?btn("claim","Заявить ничью","draw","primary"):"";
 return `${claim}<div class="row actions">${online?offer("draw","Ничья","Соперник предлагает ничью",r.draw_offer):""}${btn("resign","Сдаться","flag","resign")}</div>`;
}
function reportDialog(state){
 const other=state.color==="white"?"black":"white";
 const handle=state.people[other]?.handle;
 const s=modal("Честная игра",`<form id="report" class="stack">
 <label>Причина<select name="reason"><option value="fair_play">Подозрительная игра</option><option value="abuse">Поведение</option><option value="name">Имя игрока</option><option value="other">Другое</option></select></label>
 <label>Комментарий<textarea name="details" maxlength="600" placeholder="Что произошло?"></textarea></label>
 <small>Жалоба попадёт на ручную проверку.</small><button class="btn primary">Отправить жалобу</button></form>${handle?btn("block","Заблокировать @"+handle,"block"):""}`,{
 block:()=>confirmAction("Заблокировать игрока?","Партия продолжится. Новые заявки и приглашения будут закрыты. Дружба прекратится.","Заблокировать",async()=>{await api("block",{action:"block",handle});toast("Игрок заблокирован")},true)
 });
 s.on($("#report"),"submit",async e=>{
  e.preventDefault();const b=$("button",e.target);b.disabled=true;
  try{const response=await api("room/"+state.id+"/report",Object.fromEntries(new FormData(e.target)));dialog.close();toast(response.created?"Жалоба принята":"Жалоба уже зарегистрирована")}
  catch(err){fail(err)}finally{b.disabled=false}
 });
}

export async function game(s){
 const id=s.id;
 const first=s.data?.id===id?s.data:await s.get("room/"+id+"?history=1");
 if(!s.active)return;
 s.mount(`<div class="arena live-game">${boardStage()}
 <section class="side paper room-panel">
  <div class="room-head">${iButton("leave","back","К выбору партии")}<div class="grow" id="room-label"></div><span id="network" role="status"></span>${iButton("settings","settings","Настройки")}</div>
  <div class="game-status" id="game-status" aria-live="polite"></div>
  <div class="timeline"><div class="move-list" id="moves"></div><div class="tools"></div></div>
  <div class="queue-info" hidden></div>
  <div class="game-actions"></div>
  <div class="room-foot"></div>
 </section></div>`);
 let state,at=0,cursor=null,timeline=[],needsSync=false,connection="live",analysisBusy=false;
 const board=new Board($("#board"),s,move=>send("move",{move,ply:state.moves.length}));
 const current=()=>cursor??state.moves.length;
 const total=()=>state.moves.length;
 function setPlayers(){
  const captured=cursor===null?state.taken:timeline.slice(0,cursor).map(f=>f.taken).join("");
  for(const loc of ["top","bottom"]){
   const white=board.flipped===(loc==="top"),side=white?"white":"black",isBot=!white&&state.mode==="bot";
   const info=state.people[side]||{kind:isBot?"bot":"profile"};
   const taken=[...captured].filter(c=>isWhite(c)!==white).join("");
   player(loc,info,(state[side]||"Ожидание")+(isBot?" · "+state.level:""),
     state.rated&&state[side]?state[side+"_rating"]:null,taken,cursor===null?state.material*(white?1:-1):0,isBot);
  }
 }
 function clocks(){
  if(!state||!s.active)return;
  const elapsed=performance.now()-at;
  for(const loc of ["top","bottom"]){
   const white=board.flipped===(loc==="top"),side=white?"white":"black";
   const active=!state.result&&!state.waiting&&state.turn===side&&state.seconds>0;
   const remaining=state[side+"_ms"]-(active?elapsed:0);
   face(loc,state.seconds?remaining:null,white,active);
   if(active&&remaining<=0&&!needsSync){needsSync=true;link.sync()}
  }
  if(state.waiting&&state.deadline&&$("#wait-time")){
   const left=Math.max(0,state.deadline-state.server_ms-elapsed);
   $("#wait-time").textContent=clockText(left);
   if(left<=0&&!needsSync){needsSync=true;link.sync()}
  }
 }
 function view(){
  if(cursor===null)return state;
  const f=timeline[cursor-1],fen=f?.fen||state.start_fen;
  return {fen,last:f?.uci||"",check:f?.check,turn:fen.split(" ")[1]==="b"?"black":"white",legal:[],ply:cursor};
 }
 function render(animate=false){
  const r=state;
  const spectator=r.color==="spectator";
  const online=["friend","match","tournament"].includes(r.mode);
  const changes=r.changes?.[r.color];
  board.set(view(),animate&&cursor===null);
  setPlayers();clocks();
  $("#room-label").innerHTML=`<strong>${r.chess960?"Chess960":r.seconds?pools[r.pool]:modes[r.mode]} · ${prettyTime(r.seconds,r.increment)}</strong><small>${spectator?"Наблюдение":r.rated?"Рейтинговая":r.event?"Тур "+r.round:modes[r.mode]+" · Тренировка"}</small>`;
  let title=r.result?labelForResult[r.result]:r.turn==="white"?"Ход белых":"Ход чёрных";
  if(!r.result&&!spectator&&r.mode!=="local")title=r.can_move?"Ваш ход":r.mode==="bot"?"Stockfish думает":"Ход соперника";
  if(!r.result&&r.check)title+=" · Шах";
  if(cursor!==null)title="Просмотр · "+cursor+" / "+total();
  const text=cursor===null&&r.result?[r.result!=="*"?r.result:"",ends[r.ending],changes?`${changes.after} Elo (${delta(changes.after-changes.before)})`:""].filter(Boolean).join(" · "):"";
  $("#game-status").innerHTML=r.waiting?"":`<h2>${esc(title)}</h2>${text?`<p>${esc(text)}</p>`:""}`;
  $(".timeline").hidden=r.waiting;
  showMoves($("#moves"),r.moves.length?moveList(r.moves,current()):'<p class="first-move">Здесь появятся ходы партии</p>');
  $(".tools").innerHTML=`${iButton("flip","flip","Перевернуть доску")}${scrubber(current(),total())}${iButton("sound",prefs.sound?"sound":"mute","Звук")}`;
  const actions=$(".game-actions");
  if(r.waiting)actions.innerHTML=invitationPanel(r);
  else if(r.result==="*")actions.innerHTML=`<button class="btn primary" ${nav("home")}>К выбору партии</button>`;
  else actions.innerHTML=`${cursor!==null&&!r.result?btn("return","Вернуться в игру","last","primary"):negotiate(r)}
    ${r.result?`<div class="row">${btn("analyse","Анализ","analysis")}<a class="btn" download href="/api/room/${id}/pgn">${icon("download",18)}PGN</a></div>`:""}
    ${r.mode==="bot"&&!r.result&&!r.can_move?btn("bot","Запросить ответ Stockfish","retry","subtle"):""}`;
  $(".room-foot").innerHTML=r.waiting?"":`${r.event&&!r.result?`<button class="link" ${nav("tournaments",r.event)}>${icon("trophy",16)}Турнир</button>`:""}
   ${online&&!spectator&&r.result!=="*"?btn("report","Пожаловаться","report","text-btn"):""}
   ${r.rated&&r.result?'<small>Реванш без рейтинга</small>':""}`;
 }
 function accept(r,transit=0){
  if(!s.active||state&&r.revision<state.revision)return;
  if(state&&r.revision===state.revision&&r.server_ms<state.server_ms)return;
  const previous=state;state=r;
  at=performance.now()-transit;needsSync=false;
  if(!previous)board.flip(r.color==="black");
  for(const frame of r.frames)timeline[frame.ply-1]=frame;
  const changed=!previous||r.revision!==previous.revision;
  if(changed){
   ctx.me.active=ctx.me.active.filter(g=>g.id!==r.id);
   if(r.color!=="spectator"&&!r.result){
    stored.set("last."+ctx.me.handle,r.id);
    ctx.me.active.unshift(r);
   }
   if(r.result&&r.changes?.[r.color])ctx.me.ratings[r.pool]=r.changes[r.color].after;
   if(previous&&(previous.moves.length!==r.moves.length||!previous.result&&r.result)){
    soundFor(r);
    if(r.can_move)try{ctx.tg?.HapticFeedback?.impactOccurred("light")}catch{}
   }
   if(r.result&&!previous?.result)ctx.medals();
   if(r.rematch_room&&(r.ending==="matched"||previous&&!previous.rematch_room)){
    go("game",r.rematch_room,{replace:true});return;
   }
   if(r.result&&previous&&!previous.result)cursor=null;
   render(!!previous&&previous.moves.length!==r.moves.length);
  }else{setPlayers();clocks()}
 }
 function status(kind,value){
  if(!s.active)return;
  if(kind==="forbidden"){toast("Доступ к партии закрыт","error");go("home","",{replace:true});return}
  if(kind==="opponent"&&state){
   const person=state.people[state.color==="white"?"black":"white"];
   if(person&&person.online!==value){person.online=value;setPlayers()}
   return;
  }
  connection=kind;
  const info={live:["Соединение активно",""],fallback:["Резервная синхронизация","HTTP"],offline:["Переподключение","Нет сети"]}[kind];
  if(info)$("#network").innerHTML=`<span class="net ${kind}" title="${info[0]}" aria-label="${info[0]}">${icon("wifi",17)}${info[1]}</span>`;
 }
 const link=new Link(s,id,accept,status);
 const send=(kind,data)=>link.send(kind,data);
 link.receive(first);
 status(navigator.onLine?"live":"offline");
 board.onQueue=m=>{
  const el=$(".queue-info");if(!el)return;
  el.hidden=!m;
  el.innerHTML=m?`Предход ${esc(m.slice(0,2))}–${esc(m.slice(2))} ${iButton("clear","close","Отменить предход")}`:"";
 };
 s.interval(clocks,100);
 s.on(bus,"settings",()=>render());
 async function seek(n){
  board.cancelPremove();
  if(n&&n<total()&&!timeline[n-1]){
   const all=await s.get("room/"+id+"?history=1");
   for(const f of all.frames)timeline[f.ply-1]=f;
  }
  if(!s.active)return;
  cursor=n===total()?null:n;render();
 }
 bindSeek(s,seek,current,total);
 const actions={
  flip:()=>{board.flip();setPlayers();clocks()},
  leave:()=>go("home"),
  sound:async()=>{prefs.sound=!prefs.sound;const {applyPrefs,armSound,sound}=await import("./ui.js");applyPrefs();armSound();if(prefs.sound)sound("move")},
  clear:()=>board.cancelPremove(),
  return:()=>seek(total()),
  copy:()=>copy(shareURL("room",id)),share:()=>share(shareURL("room",id)),
  report:()=>reportDialog(state),
  cancel:async()=>{const r=await send("cancel");if(r.result==="*")go("home","",{replace:true})},
  bot:()=>send("bot"),
  resign:()=>confirmAction("Сдаться?","Партия завершится сразу после подтверждения.","Сдаться",()=>send("resign"),true),
  analyse:async()=>{
   if(analysisBusy)return;
   analysisBusy=true;
   try{const study=await api("studies",{room:id});if(s.active)go("analysis",study.id,{data:study})}
   finally{analysisBusy=false}
  },
  claim:()=>{
   if(state.claim)return send("draw",{action:"claim"});
   const m=modal("Заявить ничью",`<p>Выберите намеченный ход, который даёт право на ничью.</p>${state.claim_moves.map(uci=>`<button class="btn" data-claim="${uci}">${uci}</button>`).join("")}`);
   m.delegate(dialog,"[data-claim]",el=>{dialog.close();return send("draw",{action:"claim",move:el.dataset.claim})});
  }
 };
 for(const kind of ["draw","rematch"])for(const action of ["offer","accept","decline","cancel"])actions[kind+"-"+action]=()=>send(kind,{action});
 s.actions(app,actions);
}

