import {icon} from "./art.js";
import {$,api,app,btn,confirmAction,copy,empty,ends,esc,formSubmit,fail,go,heading,iButton,modal,modes,nav,onUpdates,pager,pill,pools,prettyDate,prettyTime,ratingPools,share,shareURL,tabBar,toggle} from "./ui.js";

function gameRow(r){
 const result=r.result==="1/2-1/2"?"½–½":r.result||(!r.black?"Ожидание":"Идёт игра");
 const info=[r.chess960?"Chess960":pools[r.pool],r.seconds?prettyTime(r.seconds,r.increment):"",modes[r.mode],r.rated?"Рейтинг":"",ends[r.ending]||"",prettyDate(r.created)].filter(Boolean);
 return `<button class="list-line game-row" ${nav("game",r.id)}>
 <span class="list-icon kind ${r.pool}">${icon(r.chess960?"board":r.seconds?r.pool:"infinity",22)}</span>
 <span class="grow"><b>${esc(r.white)}${r.black?" — "+esc(r.black):""}</b><small>${esc(info.join(" · "))}</small></span>
 ${pill(result,r.result?"":"green")}${icon("chevron",17)}</button>`;
}
export async function games(s,live=false){
 let page=1,pool="all",rated=false,token=0;
 async function load(){
  const seq=++token;
  const data=await s.get(live?"live":`history?page=${page}&pool=${pool}&rated=${Number(rated)}`);
  if(!s.active||seq!==token)return;
  const none=live?empty("watch","Сейчас нет открытых партий","Для просмотра оба игрока должны разрешить наблюдение."):empty("history","Здесь пока нет партий",pool==="all"&&!rated?"Сыграйте партию, чтобы открыть запись ходов и анализ.":"Выберите другой фильтр.",`<button class="btn" ${nav("home")}>К игре</button>`);
  const filters=live?"":`<div class="filters align"><label class="inline-select">Категория<select name="pool">${Object.entries({all:"Все",...ratingPools,unlimited:pools.unlimited}).map(([key,v])=>`<option value="${key}" ${pool===key?"selected":""}>${v}</option>`).join("")}</select></label>${toggle("rated","Только рейтинговые",rated)}</div>`;
  s.mount(`<div class="page">${heading(live?"Смотреть партии":"История партий",live?"Доступные для просмотра игры в реальном времени.":"",iButton("refresh","retry","Обновить список"))}
  <section class="paper stack">${filters}${data.games.length?`<div class="list">${data.games.map(gameRow).join("")}</div>`:none}${pager(page,data.more)}</section></div>`);
 }
 await load();
 s.actions(app,{refresh:load});
 s.delegate(app,"[data-page]",el=>{page=+el.dataset.page;window.scrollTo(0,0);return load()});
 s.on(app,"change",e=>{
  if(e.target.name==="pool")pool=e.target.value;
  if(e.target.name==="rated")rated=e.target.checked;
  page=1;load().catch(fail);
 });
}
const statusLabels={open:"Регистрация",running:"Идёт турнир",finished:"Завершён",cancelled:"Отменён"};
const eventInfo=e=>[prettyTime(e.seconds,e.increment),e.friends_only?"Для друзей":"Открытый","@"+e.host].join(" · ");
function createTournament(){
 const d=modal("Новый турнир",`<form id="new-event" class="stack">
  <label>Название<input name="name" required maxlength="64" autocomplete="off" placeholder="Название турнира"></label>
  <label>Количество мест<input type="number" name="capacity" required min="2" max="16" inputmode="numeric" value="4"></label>
  <div class="fields">
   <label>Минуты<input type="number" required min="0" max="360" value="3" inputmode="numeric" name="minutes"></label>
   <label>Секунды<input type="number" required min="0" max="59" value="0" inputmode="numeric" name="seconds"></label>
   <label>Добавка, с<input type="number" required min="0" max="180" value="2" inputmode="numeric" name="increment"></label>
  </div>
  ${toggle("friends_only","Только для друзей",false)}
  <p>Каждый играет с каждым один раз. От 2 до 16 участников, партия от 10 секунд до 6 часов. Рейтинг Elo не меняется.</p>
  <button type="submit" class="btn primary">Создать и зарегистрироваться</button>
 </form>`);
 formSubmit(d,$("#new-event"),async f=>{
  const data=await api("tournaments",{name:f.get("name"),capacity:Number(f.get("capacity")),seconds:Number(f.get("minutes"))*60+Number(f.get("seconds")),increment:Number(f.get("increment")),friends_only:f.has("friends_only")});
  if(d.active)go("tournaments",data.id,{data});
 });
}
function eventRow(e){
 return `<button class="list-line game-row" ${nav("tournaments",e.id)}>
 <span class="list-icon cup">${icon(e.friends_only?"friends":"trophy",21)}</span>
 <span class="grow"><b>${esc(e.name)}</b><small>${esc(eventInfo(e))} · ${e.count} / ${e.capacity}${e.joined?" · Вы участвуете":""}</small>
 ${e.finished?`<small>${prettyDate(e.finished)}</small>`:""}</span>
 ${pill(statusLabels[e.status],e.status==="open"?"green":"")}${icon("chevron",17)}</button>`;
}
export async function tournaments(s){
 if(s.id)return eventPage(s);
 let history=false,page=1,id=0;
 async function load(){
  const token=++id;
  const result=await s.get(`tournaments?history=${Number(history)}&page=${page}`);
  if(!s.active||token!==id)return;
  const rows=result.items.length?`<div class="list">${result.items.map(eventRow).join("")}</div>`:empty("trophy",history?"Нет завершённых турниров":"Турниров пока нет",history?"Здесь сохраняются результаты и таблицы турниров.":"Создайте открытый турнир или пригласите друзей.");
  s.mount(`<div class="page">${heading("Турниры","Круговая система · от 2 до 16 участников",btn("create","Создать турнир","plus","primary"))}
  <section class="paper stack"><div class="panel-heading">${tabBar({now:"Текущие",history:"История"},history?"history":"now","events")}${iButton("refresh","retry","Обновить турниры")}</div>
  ${rows}${pager(page,result.more)}</section></div>`);
 }
 await load();
 const refresh=onUpdates(s,["tournament"],load);
 s.actions(app,{create:createTournament,refresh});
 s.delegate(app,"[data-events]",el=>{history=el.dataset.events==="history";page=1;return load()});
 s.delegate(app,"[data-page]",el=>{page=+el.dataset.page;window.scrollTo(0,0);return load()});
}
function controls(e){
 const open=e.status==="open",n=e.standings.length;
 const active=e.games.find(g=>g.mine&&!g.result);
 const links=`<div class="align">${iButton("copy","copy","Скопировать ссылку")}${iButton("share","share","Поделиться турниром")}${iButton("refresh","retry","Обновить таблицу")}</div>`;
 let actions="";
 if(open&&e.owner)actions=(n>=2?btn("start","Начать турнир","play","primary"):pill("Нужен ещё один игрок"))+btn("cancel","Отменить турнир","","subtle");
 else if(open)actions=e.joined?btn("leave","Снять заявку","close"):n<e.capacity?btn("join","Участвовать","plus","primary"):pill("Все места заняты");
 else if(active)actions=`<button class="btn primary" ${nav("game",active.id)}>${icon("chess",18)}Открыть мою партию</button>`;
 else if(e.joined&&e.status==="running")actions=pill("Ожидание следующего тура");
 return `<div class="panel-heading wrap"><div class="align">${actions}</div>${links}</div>`;
}
function standings(e){
 const done=e.status==="finished";
 const names=e.standings.filter(p=>p.place===1).map(p=>"@"+p.handle);
 return `<section class="paper stack">
 <div class="panel-heading"><h2>${e.round?"Турнирная таблица":"Участники"}</h2>${pill(e.standings.length+" / "+e.capacity)}</div>
 ${done?`<div class="notice positive">${icon("trophy",23)} <span>${names.length>1?"Победители":"Победитель"} · ${esc(names.join(", "))}</span></div>`:""}
 <table class="standings"><thead><tr><th scope="col">№</th><th scope="col">Игрок</th><th scope="col">Очки</th><th scope="col"><abbr title="Коэффициент Зоннеборна — Бергера">ЗБ</abbr></th><th scope="col">Победы</th></tr></thead><tbody>
 ${e.standings.map((p,i)=>`<tr class="${p.me?"me":""}"><td>${p.place??i+1}</td><th scope="row"><b>${esc(p.name)}</b><small>@${esc(p.handle)}</small></th><td>${p.points}</td><td>${p.sb}</td><td>${p.wins}</td></tr>`).join("")}
 </tbody></table>
 <details><summary>Как определяются места</summary><p class="explain">Победа приносит 1 очко, ничья — ½. При равенстве очков учитывается коэффициент Зоннеборна — Бергера. Это сумма очков побеждённых соперников и половина очков соперников, с которыми сыграна ничья. Затем сравнивается число побед. При полном равенстве место делится.</p></details>
 </section>`;
}
function rounds(e){
 if(!e.games.length)return "";
 return `<section class="paper stack"><h2>Партии по турам</h2>${Array.from({length:e.round},(_,i)=>e.round-i).map(round=>`<div class="round">
  <h3>Тур ${round}</h3><div class="list">${e.games.filter(g=>g.round===round).map(g=>{
   const tag=g.id?"button":"div";
   return `<${tag} class="list-line game-row" ${g.id?nav("game",g.id):""}><span class="grow"><b>@${esc(g.white)} — @${esc(g.black)}</b><small>${g.mine?"Ваша партия":g.id?"Белые — чёрные":"Просмотр закрыт"}</small></span>${pill(g.result||"Игра",g.result?"":"green")}${icon(g.id?"chevron":"lock",16)}</${tag}>`;
  }).join("")}</div></div>`).join("")}</section>`;
}
async function eventPage(s){
 const path="tournaments/"+s.id;
 let e=s.data?.id===s.id?s.data:await s.get(path);
 let updating=0;
 function draw(){
  if(!s.active)return;
  const rulesOpen=$(".standings+details")?.open;
  const label=statusLabels[e.status]+(e.round?" · Тур "+e.round+" из "+e.rounds:"");
  s.mount(`<div class="page">
   <div class="panel-heading"><button class="text-btn" ${nav("tournaments")}>${icon("back",16)}Все турниры</button>${pill(label,"green")}</div>
   ${heading(e.name,eventInfo(e))}${controls(e)}
   ${e.status==="open"?`<p class="explain">Организатор запустит турнир, когда все будут готовы. Часы включатся сразу. Следующий тур начинается после завершения всех партий предыдущего тура.</p>`:""}
   <div class="round-layout ${!e.games.length?"single":""}">${standings(e)}${rounds(e)}</div></div>`);
  if(rulesOpen)$(".standings+details").open=true;
 }
 draw();
 const refresh=onUpdates(s,["tournament"],async()=>{
  const id=++updating;
  const next=await s.get(path);
  if(id!==updating||!s.active)return;
  const start=e.status==="open"||e.round<next.round;
  e=next;draw();
  const active=e.games.find(g=>g.mine&&!g.result);
  if(active&&start)go("game",active.id);
 },3500);
 async function update(action){
  const next=await api(path,{action});
  if(!s.active)return;
  updating++;
  if(next.left)return go("tournaments","",{replace:true});
  e=next;draw();
  const game=e.games.find(g=>g.mine&&!g.result);
  if(game)go("game",game.id);
 }
 s.actions(app,{refresh,join:()=>update("join"),leave:()=>update("leave"),
  start:()=>confirmAction("Начать турнир?","Часы запустятся для всех пар первого тура. Новых участников добавить уже нельзя.","Начать",()=>update("start")),
  cancel:()=>confirmAction("Отменить турнир?","Регистрация закроется для всех участников.","Отменить турнир",()=>update("cancel"),true),
  copy:()=>copy(shareURL("tournament",s.id)),share:()=>share(shareURL("tournament",s.id))
 });
}
