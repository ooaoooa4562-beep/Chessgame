import {brand,icon} from "./art.js";
import {installPieces,piece} from "./pieces.js";
import {Link} from "./network.js";
import {$,$$,app,applyPrefs,api,armSound,avatar,btn,bus,ctx,dialog,empty,esc,fail,go,iButton,line,modal,nav,prefs,root,scope,sound,stored,toast,toggle} from "./ui.js";
import {home,game} from "./play.js";

const routes={
 home:["Играть","chess",home],
 puzzles:["Задачи","puzzle",async s=>(await import("./learn.js")).puzzles(s)],
 academy:["Академия","study",async s=>(await import("./learn.js")).academy(s)],
 analysis:["Анализ","analysis",async s=>(await import("./analysis.js")).analysis(s)],
 tournaments:["Турниры","trophy",async s=>(await import("./events.js")).tournaments(s)],
 live:["Смотреть","watch",async s=>(await import("./events.js")).games(s,true)],
 leaders:["Рейтинг","rank",async s=>(await import("./people.js")).leaders(s)],
 friends:["Друзья","friends",async s=>(await import("./people.js")).friends(s)],
 history:["История","history",async s=>(await import("./events.js")).games(s,false)],
 profile:["Профиль","profile",async s=>(await import("./people.js")).profile(s)],
 game:["Партия","chess",game]
};
const pages=Object.keys(routes).slice(0,9);
const mobile=["home","puzzles","academy","friends"];
const session=scope();
const menuButton=k=>`<button type="button" class="nav-item" aria-label="${routes[k][0]}" title="${routes[k][0]}" ${nav(k)}>${icon(routes[k][1],22)}<span>${routes[k][0]}</span></button>`;
function header(){
 const me=ctx.me;
 $("#rail").innerHTML=`<button class="brand" ${nav("home")} aria-label="NEX Chess">${brand}</button>
  <nav aria-label="Навигация">${pages.map((k,i)=>(i===4?'<div class="divider"></div>':'')+menuButton(k)).join("")}</nav>
  <div class="rail-foot"><button class="nav-item" data-act="settings" title="Настройки" aria-label="Настройки">${icon("settings",22)}Настройки</button>
   <button class="account" title="Мой профиль" ${nav("profile")}>${avatar({...me,online:ctx.lobby},"userpic")}<span class="grow"><b>${esc(me.name)}</b><small>${me.telegram?"@"+esc(me.handle):"Мой профиль"}</small></span>${icon("chevron",17)}</button>
  </div>`;
 $("#dock").innerHTML=mobile.map(menuButton).join("")+`<button class="nav-item" data-act="more">${icon("more",22)}<span>Ещё</span></button>`;
 phone();highlight();
}
function phone(){
 $("#phone").innerHTML=`${ctx.page&&ctx.page!=="home"?`${iButton("back","back","Назад")}<b>${routes[ctx.page][0]}</b>`:`<button class="brand" ${nav("home")} aria-label="NEX Chess">${brand}</button>`}
 <span class="grow"></span>${iButton("more","more","Меню","landscape-menu")}${iButton("settings","settings","Настройки")}<button class="mini-me" aria-label="Мой профиль" ${nav("profile")}>${avatar(ctx.me,"userpic")}</button>`;
}
function highlight(){
 const active=ctx.page==="game"?"home":ctx.page;
 for(const el of $$(".nav-item,[data-nav].account")){
  const current=el.dataset.nav===active||el.dataset.act==="more"&&!mobile.includes(active);
  el.classList.toggle("chosen",current);
  if(current)el.setAttribute("aria-current","page");else el.removeAttribute("aria-current");
 }
}
function settings(){
 const palettes={green:"Лес",wood:"Орех",blue:"Океан",slate:"Графит"};
 const s=modal("Настройки",`<div class="setting-pair"><strong>Оформление</strong>
   <div class="segments">${["dark","light"].map(t=>`<button aria-label="${t==="dark"?"Тёмная тема":"Светлая тема"}" data-pref="theme" data-value="${t}" aria-pressed="${prefs.theme===t}">${icon(t==="dark"?"moon":"sun",18)}${t==="dark"?"Тёмная":"Светлая"}</button>`).join("")}</div></div>
   <div><strong>Стиль доски</strong><div class="swatches">${Object.entries(palettes).map(([v,n])=>`<button data-pref="palette" data-value="${v}" aria-pressed="${prefs.palette===v}"><span data-palette="${v}"></span>${n}</button>`).join("")}</div></div>
   <div><strong>Фигуры</strong><div class="sets">${["classic","modern"].map(k=>`<button data-pref="pieces" data-value="${k}" aria-pressed="${prefs.pieces===k}"><span>${piece("K",k)}${piece("n",k)}</span>${k==="classic"?"Классика":"Геометрия"}</button>`).join("")}</div></div>
   <div class="switch-list">${toggle("sound","Звуки",prefs.sound)}${toggle("animation","Анимации",prefs.animation)}${toggle("premove","Предварительные ходы",prefs.premove)}${toggle("coords","Координаты",prefs.coords)}</div>
   <button class="btn full" ${nav("profile")}>${icon("lock",17)}Профиль и приватность</button>
   ${ctx.tg?.isVersionAtLeast?.("8.0")?btn("fullscreen",ctx.tg.isFullscreen?"Выйти из полного экрана":"На весь экран","fullscreen"):""}`,
  {fullscreen:()=>{ctx.tg.isFullscreen?ctx.tg.exitFullscreen():ctx.tg.requestFullscreen();dialog.close()}});
 s.delegate(dialog,"[data-pref]",el=>{
  const key=el.dataset.pref;
  prefs[key]=el.dataset.value;
  for(const b of $$(`[data-pref="${key}"]`,dialog))b.setAttribute("aria-pressed",String(b===el));
  applyPrefs();
 });
 s.on(dialog,"change",e=>{
  const el=e.target;
  if(el.matches('input[type="checkbox"]')){prefs[el.name]=el.checked;applyPrefs();if(el.name==="sound"&&el.checked){armSound();sound("move")}}
 });
}
function more(){
 modal("Меню",`<div class="list">${pages.filter(k=>!$("#dock").offsetWidth||!mobile.includes(k)).concat("profile").map(k=>line(routes[k][1],routes[k][0],"",nav(k))).join("")}${line("settings","Настройки","",'data-act="settings"')}</div>`);
}
function back(){
 if(dialog.open){dialog.close();return}
 if(history.state?.nex&&history.state.depth>0)history.back();
 else go("home","",{replace:true});
}
const path=(page,id)=>page==="home"?"/":"/?"+new URLSearchParams(id?{page,id}:{page});
async function render(page,id="",options={}){
 if(!Object.prototype.hasOwnProperty.call(routes,page))page="home";
 if(!/^[a-zA-Z0-9_-]{0,80}$/.test(id))id="";
 if(dialog.open)dialog.close();
 ctx.scope?.stop();
 const s=scope();
 ctx.scope=s;ctx.page=page;ctx.id=id;
 s.id=id;s.data=options.data;
 document.body.dataset.page=page;
 if(!options.pop){
  const depth=(history.state?.depth||0)+(options.replace?0:1);
  history[options.replace?"replaceState":"pushState"]({nex:true,page,id,depth},"",path(page,id));
 }
 document.title=routes[page][0]+" · NEX Chess";
 try{page==="home"?ctx.tg?.BackButton.hide():ctx.tg?.BackButton.show()}catch{}
 phone();highlight();
 window.scrollTo(0,0);
 app.removeAttribute("aria-busy");
 const wait=setTimeout(()=>{if(s.active&&!s.mounted){app.setAttribute("aria-busy","true");s.mount('<div class="initial"><span class="spinner"></span></div>')}},230);
 try{
  await routes[page][2](s);
  if(s.active){app.classList.remove("enter");void app.offsetWidth;app.classList.add("enter")}
 }catch(e){
  if(!s.active)return;
  if(!e.status&&e.name!=="AbortError")console.error(e);
  s.mount(`<div class="paper narrow">${empty("report","Не удалось открыть раздел",e.message,btn("retry","Повторить","retry","primary")+`<button class="btn" ${nav("home")}>К игре</button>`)}</div>`);
  s.actions(app,{retry:()=>go(page,id,{replace:true})});
 }finally{clearTimeout(wait);if(s.active)app.removeAttribute("aria-busy")}
}
ctx.go=render;
ctx.refresh=()=>go(ctx.page,ctx.id,{replace:true});
ctx.updateHeader=header;

let reading=false;
async function medals(){
 if(reading)return;reading=true;
 try{
  const {items}=await api("notifications");
  if(items.length){
   sound("award");
   toast(items.length>1?`Новые медали · ${items.map(m=>m.title).join(", ")}`:"Новая медаль · "+items[0].title,"medal",5500);
   await api("notifications",{keys:items.map(m=>m.id)});
  }
 }catch{}finally{reading=false}
}
ctx.medals=medals;
session.on(bus,"notice",({detail:m})=>{
 if(m.kind==="medals")medals();
 if(m.kind==="friend"&&ctx.page!=="friends")toast("Обновления в разделе «Друзья»");
 if(m.kind==="invite")toast("В разделе «Друзья» новое приглашение");
 if(m.kind==="start"&&m.room!==ctx.id){
  if(m.event===ctx.id||ctx.page==="home"&&m.event)go("game",m.room);
  else toast("Партия началась. Откройте историю игр.");
 }
});
session.on(bus,"settings",()=>{if(ctx.me)header()});
session.on(document,"pointerdown",armSound,{passive:true});
session.on(document,"keydown",armSound);
session.on(document,"error",e=>{if(e.target.matches?.(".avatar img"))e.target.remove()},{capture:true});
session.delegate(document,"[data-nav]",el=>go(el.dataset.nav,el.dataset.id));
session.actions(document,{settings,more,back,reload:()=>location.reload()});
session.on(window,"popstate",e=>{if(ctx.me)render(e.state?.page||"home",e.state?.id||"",{pop:true})});
session.on(dialog,"click",e=>{
 if(e.target!==dialog)return;
 const r=dialog.getBoundingClientRect();
 if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();
});

async function initTelegram(){
 if(!window.Telegram?.WebApp&&(/tgWebApp/i.test(location.hash)||window.TelegramWebviewProxy)){
  await new Promise((ok,bad)=>{
   const script=document.createElement("script");
   script.src="https://telegram.org/js/telegram-web-app.js";
   const timeout=setTimeout(()=>bad(Error("Telegram не ответил. Откройте приложение заново.")),10000);
   script.onload=()=>{clearTimeout(timeout);ok()};
   script.onerror=()=>{clearTimeout(timeout);bad(Error("Не удалось подключить Telegram."))};
   document.head.append(script);
  });
 }
 const tg=ctx.tg=window.Telegram?.WebApp;
 if(!tg)return;
 try{tg.ready();tg.expand();tg.BackButton.onClick(back)}catch{}
 const safe=()=>{
   const a=tg.safeAreaInset||{},b=tg.contentSafeAreaInset||{};
   for(const side of ["top","bottom","left","right"])root.style.setProperty("--tg-"+side,(Number(a[side]||0)+Number(b[side]||0))+"px");
 };
 safe();
 for(const event of ["safeAreaChanged","contentSafeAreaChanged","fullscreenChanged"])tg.onEvent?.(event,safe);
 try{if(tg.isVersionAtLeast?.("7.7"))tg.disableVerticalSwipes()}catch{}
 try{if(tg.isVersionAtLeast?.("8.0")&&!tg.isFullscreen)tg.requestFullscreen()}catch{}
}

async function start(){
 installPieces();applyPrefs();
 const q=new URLSearchParams(location.search);
 try{
  await initTelegram();applyPrefs();
  const me=ctx.me=await api("auth",{initData:ctx.tg?.initData||""});
  const last=stored.get("last."+me.handle);
  header();
  new Link(session,"",undefined,status=>{ctx.lobby=status==="live";header()});
  if(me.unread)medals();
  let page=q.get("page")||"home",id=q.get("id")||"";
  const param=ctx.tg?.initDataUnsafe?.start_param||q.get("room");
  if(q.get("tournament")||param?.startsWith("t_")){
    page="tournaments";id=q.get("tournament")||param.slice(2);
  }else if(param){
   try{const r=await api("join",{id:param});page="game";id=r.id}
   catch(e){fail(e)}
  }else if(!q.has("page")){
   const live=me.active.find(g=>g.rated)||me.active.find(g=>g.id===last)||me.active.find(g=>g.black&&["match","friend","tournament"].includes(g.mode));
   if(live){page="game";id=live.id}
  }
  await render(page,id,{replace:true});
 }catch(e){app.innerHTML=`<div class="paper narrow">${empty("wifi","Не удалось войти",e.message,btn("reload","Повторить","retry","primary"))}</div>`}
}
start();
