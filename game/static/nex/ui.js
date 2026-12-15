import {icon} from './art.js';

export const $=(selector,root=document)=>root.querySelector(selector);
export const $$=(selector,root=document)=>[...root.querySelectorAll(selector)];
export const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
export const root=document.documentElement;
export const app=$("#app");
export const dialog=$("#dialog");
export const bot=document.body.dataset.bot;
export const bus=new EventTarget();
export const emit=(name,detail)=>bus.dispatchEvent(new CustomEvent(name,{detail}));
export const ctx={me:null,tg:null,page:"",id:"",go:null,lobby:false,scope:null};
export const stored = {
 get(key,fallback=null){try{return JSON.parse(localStorage.getItem("nex2."+key))??fallback}catch{return fallback}},
 set(key,value){try{localStorage.setItem("nex2."+key,JSON.stringify(value))}catch{}}
};
export const prefs={theme:'dark',palette:'green',pieces:'classic',sound:true,animation:!matchMedia('(prefers-reduced-motion: reduce)').matches,coords:true,premove:true,...stored.get("settings",{})};
export function applyPrefs(){
 for(const name of ['theme','palette','pieces','animation','coords']) root.dataset[name]=String(prefs[name]);
 const color=prefs.theme==="light"?"#f0f2ef":"#151718";
 $('meta[name="theme-color"]').content=color;
 try{ctx.tg?.setHeaderColor(color);ctx.tg?.setBackgroundColor(color)}catch{}
 stored.set("settings",prefs);
 emit('settings',prefs);
}
export class ApiError extends Error {
 constructor(message,status){super(message);this.status=status}
}
export async function api(path,data,signal){
 const controller=new AbortController();
 const abort=()=>controller.abort();
 if(signal?.aborted)throw new DOMException("Закрыто","AbortError");
 signal?.addEventListener("abort",abort,{once:true});
 const timeout=setTimeout(abort,18000);
 try{
  const headers={"Accept":"application/json"};
  const opts={signal:controller.signal,headers,cache:"no-store",credentials:"same-origin"};
  if(data!==undefined){
    headers["Content-Type"]="application/json";
    headers["X-CSRFToken"]=$('meta[name="csrf-token"]').content;
    opts.method="POST";opts.body=JSON.stringify(data);
  }
  const response=await fetch("/api/"+path,opts);
  const content=await response.json().catch(()=>({}));
  if(!response.ok)throw new ApiError(content.error||"Ошибка сервера "+response.status,response.status);
  return content;
 }catch(e){
  if(signal?.aborted||e instanceof ApiError)throw e;
  throw new ApiError("Проверьте соединение и повторите попытку.",0);
 }finally{clearTimeout(timeout);signal?.removeEventListener("abort",abort)}
}
export function toast(message,type="",ms=3400){
 const container=$("#toasts");
 const el=document.createElement('div');
 el.className="toast "+type;
 el.innerHTML=(type==="medal"?icon("medal",34):type==="error"?icon("report"):icon("check"))+`<span>${esc(message)}</span>`;
 if(type==="error")el.setAttribute('role','alert');
 if(container.children.length>=3)container.firstElementChild.remove();
 container.append(el);
 setTimeout(()=>el.remove(),ms);
}
export function fail(e){
 if(e?.name==="AbortError")return;
 if(!(e instanceof ApiError))console.error(e);
 const message=e?.message||"Не удалось выполнить действие";
 if(dialog.open){
  const alert=$(".modal-error",dialog);
  alert.textContent=message;alert.hidden=false;
  alert.scrollIntoView({block:"nearest"});
 }else toast(message,"error",5000);
}
export function go(page,id="",options){return ctx.go(page,String(id||""),options)}
export const nav=(page,id="")=>`data-nav="${page}" data-id="${esc(id)}"`;
export const iButton=(id,symbol,title,extra="")=>`<button type="button" class="icon-btn ${extra}" data-act="${id}" title="${esc(title)}" aria-label="${esc(title)}">${icon(symbol)}</button>`;
export const btn=(id,label,key="",extra="")=>`<button type="button" class="btn ${extra}" data-act="${id}">${key?icon(key,19):""}${esc(label)}</button>`;
export const toggle=(field,label,value,attrs="")=>`<label class="switch-row"><span>${esc(label)}</span><input type="checkbox" role="switch" name="${field}" ${value?"checked":""} ${attrs}><i></i></label>`;
export const pill=(label,kind="")=>`<span class="pill ${kind}">${esc(label)}</span>`;
export const empty=(symbol,title,hint="",cta="")=>`<div class="empty">${icon(symbol,38)}<h3>${esc(title)}</h3>${hint?`<p>${esc(hint)}</p>`:""}${cta}</div>`;
export const heading=(title,sub="",extra="")=>`<header class="page-title"><div><h1>${esc(title)}</h1>${sub?`<p>${esc(sub)}</p>`:""}</div>${extra}</header>`;
export const line=(symbol,label,note="",attrs="",side=icon('chevron',18))=>`<button type="button" class="list-line" ${attrs}><span class="list-icon">${icon(symbol,23)}</span><span class="grow"><b>${esc(label)}</b>${note?`<small>${esc(note)}</small>`:""}</span>${side}</button>`;
export const pools={bullet:"Bullet",blitz:"Blitz",rapid:"Rapid",classical:"Classical",unlimited:"Без времени"};
export const modes={match:"Онлайн",friend:"С другом",local:"На двоих",bot:"Stockfish",tournament:"Турнир"};
export const ends={resign:"Сдача",checkmate:"Мат",stalemate:"Пат",timeout:"Время истекло",insufficient_material:"Недостаточно материала",agreement:"По соглашению",fivefold_repetition:"Пятикратное повторение",threefold_repetition:"Троекратное повторение",fifty_moves:"Правило 50 ходов",seventyfive_moves:"Правило 75 ходов",expired:"Поиск завершён",cancelled:"Отменено"};
export const prettyTime=(s,inc=0)=>!s?"Без времени":s%60?`${s} с${inc?" + "+inc+" с":""}`:inc?`${s/60} + ${inc}`:`${s/60} мин`;
export const prettyDate=t=>new Date(t).toLocaleDateString("ru-RU",{day:"numeric",month:"short",year:"numeric"});
export const delta=n=>n>0?"+"+n:String(n);
export const tabBar=(labels,value,attr="tab")=>`<div class="segments">${Object.entries(labels).sort(([a],[b])=>Number(b==="all")-Number(a==="all")).map(([key,title])=>`<button type="button" data-${attr}="${esc(key)}" aria-pressed="${String(value)===key}">${esc(title)}</button>`).join("")}</div>`;
export function avatar(p={},opt=""){
 const letter=Array.from(p.name||"")[0];
 const fallback=p.kind?icon(p.kind,23):letter?esc(letter.toUpperCase()):icon("profile",23);
 return `<span class="avatar ${opt}" aria-hidden="true"><span>${fallback}</span>${p.avatar?`<img src="${esc(p.avatar)}" alt="" referrerpolicy="no-referrer">`:""}${p.online===true?'<i></i>':''}</span>`;
}
export function parseId(value){
 return value.match(/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}/i)?.[0]||value.trim();
}
export async function copy(value){
 try{await navigator.clipboard.writeText(value);toast("Скопировано")}
 catch{
  modal("Скопировать",`<textarea aria-label="Текст для копирования" readonly>${esc(value)}</textarea><p>Выделите и скопируйте текст вручную.</p>`);
  $("textarea",dialog).select();
 }
}
export function shareURL(key,id){
 const param=key==="room"?id:"t_"+id;
 return bot?`https://t.me/${bot}?startapp=${param}`:location.origin+`/?${key}=${id}`;
}
export async function share(url){
 if(ctx.tg?.initData&&ctx.tg.openTelegramLink)return ctx.tg.openTelegramLink("https://t.me/share/url?url="+encodeURIComponent(url)+"&text="+encodeURIComponent("Сыграем в NEX Chess?"));
 if(navigator.share){try{await navigator.share({title:"NEX Chess",url})}catch(err){if(err.name!=="AbortError")await copy(url)}}
 else await copy(url);
}
export async function act(el,fn){
 if(!el||el.dataset.pending)return;
 el.dataset.pending="true";
 try{await fn(el)}catch(e){fail(e)}finally{delete el.dataset.pending}
}
export function scope(){
 const ctr=new AbortController();
 const signal=ctr.signal;
 const on=(target,type,fn,opts={})=>target.addEventListener(type,fn,{...opts,signal});
 const clean=fn=>signal.addEventListener("abort",fn,{once:true});
 const interval=(fn,ms)=>{const id=setInterval(fn,ms);clean(()=>clearInterval(id))};
 function delegate(target,selector,fn){
   on(target,"click",e=>{
    const el=e.target.closest(selector);
    if(el&&target.contains(el)&&!el.disabled)act(el,()=>fn(el,e));
   });
 }
 function actions(target,map){
   on(target,"click",e=>{const el=e.target.closest("[data-act]");if(el&&target.contains(el)&&!el.disabled&&map[el.dataset.act])act(el,()=>map[el.dataset.act](el))});
 }
 let mounted=false;
 function mount(html){if(!signal.aborted){app.innerHTML=html;mounted=true}}
 function stop(){ctr.abort()}
 return {on,clean,interval,delegate,actions,mount,signal,stop,get mounted(){return mounted},get:(path)=>api(path,undefined,signal),get active(){return !signal.aborted}};
}
let modalScope;
export function modal(title,body,handlers={}){
 modalScope?.stop();
 const s=scope();modalScope=s;
 dialog.innerHTML=`<div class="modal-head"><h2 id="modal-title">${esc(title)}</h2>${iButton("close","close","Закрыть")}</div><div class="modal-body">${body}<div class="modal-error" role="alert" hidden></div></div>`;
 s.actions(dialog,{close:()=>dialog.close(),...handlers});
 s.on(dialog,"close",()=>{if(!dialog.open)s.stop()});
 if(!dialog.open)dialog.showModal();
 return s;
}
export function confirmAction(title,text,action,fn,danger=false){
 modal(title,`<p>${esc(text)}</p><div class="row">${btn("close","Отмена")}${btn("ok",action,"",danger?"danger":"primary")}</div>`,{ok:async()=>{dialog.close();await fn()}});
}
let audio;
export function armSound(){
 if(!prefs.sound)return;
 try{
  const Audio=window.AudioContext||window.webkitAudioContext;
  if(!Audio)return;
  audio??=new Audio();
  if(audio.state==="suspended")audio.resume().catch(()=>{});
 }catch{}
}
export function sound(kind){
 if(!prefs.sound||!audio||audio.state!=="running")return;
 const tones={move:[330],capture:[165,235],check:[523,784],end:[392,494,587,784],award:[587,784,988,1174]};
 (tones[kind]||tones.move).forEach((hz,i)=>{
  const osc=audio.createOscillator(),gain=audio.createGain();
  const at=audio.currentTime+i*(kind==="capture"?.035:.095);
  const length=kind==="move"||kind==="capture"?.095:.21;
  osc.type=kind==="move"||kind==="capture"?"triangle":"sine";
  osc.frequency.setValueAtTime(hz,at);
  if(length<.1)osc.frequency.exponentialRampToValueAtTime(80,at+length);
  gain.gain.setValueAtTime(.0001,at);gain.gain.exponentialRampToValueAtTime(.17,at+.004);
  gain.gain.exponentialRampToValueAtTime(.0001,at+length);
  osc.connect(gain);gain.connect(audio.destination);osc.start(at);osc.stop(at+length+.01);
  osc.onended=()=>{osc.disconnect();gain.disconnect()};
 });
}

export const ratingPools=Object.fromEntries(Object.entries(pools).filter(([key])=>key!=="unlimited"));
export function pager(page,more){
 if(!more&&page===1)return "";
 return `<div class="align pagination">
 <button class="icon-btn" data-page="${page-1}" aria-label="Предыдущая страница" ${page<=1?"disabled":""}>${icon("prev")}</button>
 <small>Страница ${page}</small>
 <button class="icon-btn" data-page="${page+1}" aria-label="Следующая страница" ${more?"":"disabled"}>${icon("next")}</button></div>`;
}
export function onUpdates(s,kinds,load,offlineDelay=15000){
 let timer,busy=false,again=false;
 async function refresh(){
  if(!s.active||document.hidden||!navigator.onLine)return;
  if(busy){again=true;return}
  try{busy=true;await load()}
  catch(e){if(s.active)fail(e)}
  finally{busy=false;if(again){again=false;schedule()}}
 }
 function schedule(){clearTimeout(timer);timer=setTimeout(refresh,160)}
 s.on(bus,"notice",e=>{if(kinds.includes(e.detail.kind))schedule()});
 s.on(bus,"connected",schedule);
 s.on(document,"visibilitychange",()=>{if(!document.hidden)schedule()});
 s.interval(()=>{if(!ctx.lobby)refresh()},offlineDelay);
 s.clean(()=>clearTimeout(timer));
 return refresh;
}
export function formSubmit(s,form,fn){
 s.on(form,"submit",e=>{
  e.preventDefault();
  const button=$('[type="submit"]',form);
  act(button,async()=>{
   button.disabled=true;
   try{await fn(new FormData(form))}
   finally{button.disabled=false}
  });
 });
}
