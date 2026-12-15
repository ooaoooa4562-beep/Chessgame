import {icon} from "./art.js";
import {plot,bindPlot} from "./chart.js";
import {$,api,app,avatar,btn,confirmAction,copy,ctx,delta,dialog,empty,esc,formSubmit,go,heading,iButton,modal,nav,onUpdates,pager,parseId,pill,prettyDate,prettyTime,ratingPools,tabBar,toast,toggle} from "./ui.js";

function identity(p){
 return `${avatar(p)}<span class="grow"><b>${esc(p.name)}</b><small>@${esc(p.handle)}${typeof p.online==="boolean"?(p.online?" · в сети":" · не в сети"):""}</small></span>`;
}
function edit(p,save){
 const choices={public:"Все игроки",friends:"Только друзья",private:"Только участники партии"};
 const d=modal("Профиль и приватность",`<form class="stack" id="privacy">
 <label>Уникальное имя<input name="handle" value="${esc(p.handle)}" required minlength="3" maxlength="24" autocomplete="off" autocapitalize="off" spellcheck="false"></label>
 <small>Начните с латинской буквы. Можно добавить цифры и знак подчёркивания.</small>
 <label>Кто может смотреть мои партии<select name="visibility">${Object.entries(choices).map(([key,text])=>`<option value="${key}" ${key===p.visibility?"selected":""}>${text}</option>`).join("")}</select></label>
 <div class="switch-list">${toggle("show_online","Показывать статус в сети",p.show_online)}${toggle("allow_requests","Принимать заявки в друзья",p.allow_requests)}</div>
 <button type="submit" class="btn primary">Сохранить</button></form>`);
 formSubmit(d,$("#privacy"),async data=>{
  const updated=await api("profile",{handle:data.get("handle"),visibility:data.get("visibility"),allow_requests:data.has("allow_requests"),show_online:data.has("show_online"),pool:p.pool});
  const old=ctx.me.handle;
  Object.assign(ctx.me,{handle:updated.handle,ratings:updated.ratings});
  if(old!==updated.handle){
   try{const last=localStorage.getItem("nex2.last."+old);if(last)localStorage.setItem("nex2.last."+updated.handle,last)}catch{}
  }
  ctx.updateHeader();
  if(d.active){dialog.close();save(updated);toast("Настройки сохранены")}
 });
}
const stats=p=>[["Партий",p.played],["Победы",p.wins],["Ничьи",p.draws],["Поражения",p.losses],["Доля побед",p.win_rate+"%"],["Друзья",p.friends],["Уроки",p.learned],["Задачи",p.solved]].map(([key,v])=>`<div><dt>${key}</dt><dd>${v}</dd></div>`).join("");
function medal(m){
 const symbols={solved:"puzzle",puzzle:"puzzle",lesson:"study",rated:"rank",win:"crown",champion:"trophy",bot:"bot",friend:"friends",blitz:"blitz",bullet:"bullet",rapid:"rapid",classical:"classical",tournament:"trophy"};
 const key=Object.keys(symbols).find(k=>m.id.includes(k));
 return `<article class="award ${m.unlocked?"earned":""}">
 <span class="medal-face">${icon(symbols[key]||"medal",28)}</span>
 <div><h3>${esc(m.title)}</h3><p>${esc(m.description)}</p>
 ${m.unlocked?`<small>${icon("check",15)} Получена ${prettyDate(m.date)}</small>`:`<div class="align"><progress aria-label="${esc(m.title)}" max="${m.target}" value="${m.progress}"></progress><small>${m.progress} / ${m.target}</small></div>`}</div></article>`;
}
function ratingChart(changes,index){
 const date=prettyDate(changes[0].created);
 const labels=["До первой партии на графике · "+changes[0].before,...changes.map(m=>prettyDate(m.created)+" · "+m.after+" Elo ("+delta(m.after-m.before)+")")];
 return plot({values:[changes[0].before,...changes.map(m=>m.after)],labels,index,title:"Рейтинг после партии",axis:[date,prettyDate(changes[changes.length-1].created)]});
}
export async function profile(s){
 const own=!s.id;
 let page=1,request=0,medalFilter="all";
 let p=await s.get(own?"profile":"friends/"+s.id);
 if(!s.active)return;
 function draw(){
  const earned=p.achievements.filter(a=>a.unlocked).length;
  s.mount(`<div class="page">
  ${heading(own?"Мой профиль":"Профиль друга","",own?btn("edit","Изменить","edit","small"):btn("invite","Пригласить","chess","primary"))}
  <section class="paper profile-summary">
   <div class="identity">${identity(p)}${own?iButton("handle","copy","Скопировать имя"):""}</div>
   <dl class="stats">${stats(p)}</dl>
  </section>
  <section class="paper stack" id="ratings"></section>
  <section class="paper stack"><div class="panel-heading wrap"><h2>Медали <small>${earned} / ${p.achievements.length}</small></h2><div id="medal-tabs"></div></div>
  <div id="medals"></div></section></div>`);
  ratings();medals();
  if(own)ctx.me.ratings=p.ratings;
 }
 function medals(){
  $("#medal-tabs").innerHTML=tabBar({all:"Все",earned:"Получены",rest:"Впереди"},medalFilter,"medal");
  const awards=p.achievements.filter(m=>medalFilter==="all"||m.unlocked===(medalFilter==="earned")).sort((a,b)=>Number(b.unlocked)-Number(a.unlocked));
  $("#medals").innerHTML=awards.length?`<div class="medals">${awards.map(medal).join("")}</div>`:empty("medal",medalFilter==="earned"?"Пока нет медалей":"Все медали получены");
 }
 function ratings(){
  const list=p.changes||[];
  const cells=Object.entries(ratingPools).map(([key,title])=>{
   const tag=own?"button":"div";
   return `<${tag} class="score-choice" ${own?`data-pool="${key}" aria-pressed="${key===p.pool}"`:""}><span class="kind ${key}">${icon(key,18)}${title}</span><b>${p.ratings[key]}</b></${tag}>`;
  }).join("");
  $("#ratings").innerHTML=`<div class="panel-heading"><h2>Рейтинг Elo</h2>${own?`<button class="link" ${nav("history")}>История партий ${icon("chevron",15)}</button>`:""}</div>
  <div class="rating-choices">${cells}</div>
  ${own?list.length?`<div id="growth">${ratingChart(list)}</div>
   <details><summary>Изменения рейтинга · ${ratingPools[p.pool]}</summary>
   <div class="list">${[...list].reverse().map(m=>`<button class="list-line" ${nav("game",m.room_id)}><span class="grow">${prettyDate(m.created)}</span><b>${m.before} → ${m.after}</b><span class="${m.after>m.before?"success":"negative"}">${delta(m.after-m.before)}</span>${icon("chevron",16)}</button>`).join("")}</div></details>${pager(page,p.more)}`:
  `<p class="explain">График ${ratingPools[p.pool]} появится после первой рейтинговой партии. ${p.telegram?"":"Для рейтинговых игр войдите через Telegram."}</p>`:""}`;
 }
 async function reload(pool,num){
  const id=++request;
  const data=await s.get(`profile?pool=${pool}&page=${num}`);
  if(!s.active||id!==request)return;
  p=data;page=num;ratings();
 }
 draw();
 bindPlot(s,index=>{$("#growth").innerHTML=ratingChart(p.changes,index)});
 s.delegate(app,"[data-pool]",el=>reload(el.dataset.pool,1));
 s.delegate(app,"[data-page]",el=>reload(p.pool,+el.dataset.page));
 s.delegate(app,"[data-medal]",el=>{medalFilter=el.dataset.medal;medals()});
 s.actions(app,{edit:()=>edit(p,updated=>{request++;p=updated;page=1;draw()}),handle:()=>copy("@"+p.handle),invite:()=>invite(p.handle)});
}
function invite(handle){go("home","",{data:{invite:handle}})}
function addFriend(me,refresh){
 const d=modal("Добавить друга",`<form id="send-request" class="stack">
 <label>Имя игрока или код друга<input required maxlength="80" name="person" autocomplete="off" autocapitalize="off" placeholder="@имя или код" spellcheck="false"></label>
 <button class="btn primary" type="submit">Отправить заявку</button>
 </form><h3>Мои данные</h3>
 <div class="copy-row"><span>@${esc(me.handle)}</span>${iButton("name","copy","Скопировать имя")}</div>
 <div class="copy-row"><code>${esc(me.code)}</code>${iButton("code","copy","Скопировать код")}</div>`,
 {name:()=>copy("@"+me.handle),code:()=>copy(me.code)});
 formSubmit(d,$("#send-request"),async form=>{
  const name=form.get("person").trim();
  await api("friends/request",name.length>25?{code:parseId(name)}:{handle:name});
  if(!d.active)return;
  dialog.close();toast("Заявка отправлена");await refresh();
 });
}
const status={accepted:"Друзья",incoming:"Входящие",outgoing:"Исходящие"};
function friendRow(p){
 const friend=p.status==="accepted";
 const tag=friend?"button":"div";
 return `<div class="person-row" data-person="${p.id}">
  <${tag} class="identity" ${friend?nav("profile",p.id):""}>${identity(p)}</${tag}>
  <div class="align">${friend?btn("invite","Играть","chess","small"):p.status==="incoming"?btn("accept","Принять","check","small primary"):""}
  ${iButton("manage","more","Действия с @"+p.handle)}</div>
 </div>`;
}
export async function friends(s){
 const [me,first]=await Promise.all([s.get("profile"),s.get("friends")]);
 if(!s.active)return;
 let items=first,tab=first.items.some(p=>p.status==="incoming")?"incoming":"accepted";
 s.mount(`<div class="page">${heading("Друзья","",btn("add","Добавить друга","invite","primary"))}
 <div id="invites"></div>
 <section class="paper stack"><div class="panel-heading wrap"><button class="link" data-act="name">${icon("copy",17)} @${esc(me.handle)}</button><div class="align">${btn("blocked","Блокировки","block","text-btn")}${iButton("reloadList","retry","Обновить список")}</div></div>
 <div id="friend-tabs"></div><div id="people"></div>
 </section></div>`);
 function draw(data){
  if(!s.active)return;
  items=data;
  $("#invites").hidden=!items.invites.length;
  $("#invites").innerHTML=items.invites.length?`<section class="paper"><h2>Приглашения в игру</h2>${items.invites.map(g=>`<div class="person-row" data-room="${g.id}"><div class="grow"><b>${esc(g.white)}</b><small>${g.chess960?"Chess960 · ":""}${prettyTime(g.seconds,g.increment)}</small></div>${btn("join","Войти","play","small primary")}</div>`).join("")}</section>`:"";
  const counts=Object.fromEntries(Object.entries(status).map(([k,v])=>[k,v+" "+items.items.filter(p=>p.status===k).length]));
  $("#friend-tabs").innerHTML=tabBar(counts,tab,"friends");
  const visible=items.items.filter(p=>p.status===tab);
  $("#people").innerHTML=visible.length?`<div class="list">${visible.map(friendRow).join("")}</div>`:empty("friends",tab==="accepted"?"Добавьте первого друга":"Заявок пока нет",tab==="accepted"?"Обменяйтесь именами или кодом, чтобы приглашать друг друга в игру.":"");
 }
 const refresh=onUpdates(s,["friend","invite","start"],async()=>draw(await s.get("friends")));
 draw(first);
 async function action(row,op){
  await api("friends/"+row.id+"/action",{action:op});
  if(op==="accept"){tab="accepted";ctx.medals()}
  await refresh();
 }
 async function block(handle,op){
  await api("block",{action:op,handle});await refresh();
  toast(op==="block"?"Игрок заблокирован":"Блокировка снята");
 }
 function manage(row){
  const label={accepted:"Удалить из друзей",outgoing:"Отозвать заявку",incoming:"Отклонить заявку"}[row.status];
  modal("@"+row.handle,`${btn("remove",label,"close")}${btn("block","Заблокировать","block","danger")}`,{
   remove:()=>confirmAction(label+"?","Игрок @"+row.handle,"Подтвердить",()=>action(row,"remove"),true),
   block:()=>confirmAction("Заблокировать игрока?","Заявки, дружба и ожидающие приглашения с @"+row.handle+" будут отменены.","Заблокировать",()=>block(row.handle,"block"),true)
  });
 }
 function blocked(){
  const d=modal("Блокировки",`<form id="block-handle" class="stack"><label>Имя игрока<input required name="handle" maxlength="25" placeholder="@имя" autocapitalize="off"></label>
  <button class="btn" type="submit">Заблокировать</button></form>${items.blocked.length?`<div class="list">${items.blocked.map(handle=>`<div class="person-row"><strong class="grow">@${esc(handle)}</strong><button class="btn small" data-unblock="${esc(handle)}">Снять</button></div>`).join("")}</div>`:"<p>Заблокированных игроков нет.</p>"}`);
  d.delegate(dialog,"[data-unblock]",el=>{dialog.close();return block(el.dataset.unblock,"unblock")});
  formSubmit(d,$("#block-handle"),data=>{
   const handle=data.get("handle").trim();
   confirmAction("Заблокировать игрока?",handle+" не сможет отправлять вам заявки. Связь и приглашения будут отменены.","Заблокировать",()=>block(handle,"block"),true);
  });
 }
 const person=el=>items.items.find(p=>p.id===Number(el.closest("[data-person]").dataset.person));
 s.delegate(app,"[data-friends]",el=>{tab=el.dataset.friends;draw(items)});
 s.actions(app,{name:()=>copy("@"+me.handle),add:()=>addFriend(me,refresh),reloadList:refresh,blocked,
  invite:el=>invite(person(el).handle),manage:el=>manage(person(el)),accept:el=>action(person(el),"accept"),
  join:async el=>{const game=await api("join",{id:el.closest("[data-room]").dataset.room});if(s.active)go("game",game.id,{data:game})}
 });
}
export async function leaders(s){
 let pool="blitz",friendsOnly=false,page=1,request=0;
 async function load(poolName,scope,num){
  const id=++request;
  const data=await s.get(`leaders?pool=${poolName}&friends=${Number(scope)}&page=${num}`);
  if(!s.active||id!==request)return;
  pool=poolName;friendsOnly=scope;page=num;
  const table=`<div class="list ranking">${data.items.map(r=>`<div class="person-row ${r.me?"me":""}">
   <span class="place">${r.place}</span><div class="identity">${identity(r)}</div><span class="games-count">Партий · ${r.games}</span><b class="rating">${r.value}</b>
  </div>`).join("")}</div>${pager(page,data.more)}`;
  s.mount(`<div class="page">${heading("Таблица лидеров","",tabBar({global:"Все игроки",friends:"Среди друзей"},scope?"friends":"global","scope"))}
  <section class="paper stack">${tabBar(ratingPools,pool,"pool")}
  ${data.items.length?table:empty("trophy","Результатов пока нет","Здесь появятся участники рейтинговых партий в категории "+ratingPools[pool]+".",`<button class="btn" ${nav("home")}>К игре</button>`)}
  </section></div>`);
 }
 await load(pool,friendsOnly,page);
 s.delegate(app,"[data-page]",el=>load(pool,friendsOnly,+el.dataset.page));
 s.delegate(app,"[data-pool]",el=>load(el.dataset.pool,friendsOnly,1));
 s.delegate(app,"[data-scope]",el=>load(pool,el.dataset.scope==="friends",1));
}
