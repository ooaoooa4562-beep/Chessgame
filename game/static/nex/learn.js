import {Board,gameBoard,soundFor} from "./board.js";
import {dailyArt,icon} from "./art.js";
import {$,app,api,btn,ctx,esc,go,heading,iButton,nav,pill,tabBar} from "./ui.js";

const levels={all:"Все",1:"Основы",2:"Средний",3:"Сложный"};
const mate=n=>`Мат в ${n} ${n===1?"ход":"хода"}`;
const moveSide=c=>c==="black"?"Ход чёрных":"Ход белых";
const progress=(n,total,name)=>`<div class="progress"><div class="panel-heading"><strong>${esc(name)}</strong><small>${n} из ${total}</small></div><progress aria-label="${esc(name)}" value="${n}" max="${total}"></progress></div>`;
function message(value,ok){
 const el=$("#feedback");
 el.hidden=!value;
 el.className="notice "+(ok?"positive":"incorrect");
 el.innerHTML=icon(ok?"check":"hint",20)+`<span>${esc(value)}</span>`;
}
function taskFrame(page,title,study,info,footer){
 return `<div class="arena classroom"><section class="stage">
 <div class="panel-heading"><button class="text-btn" ${nav(page)}>${icon("back",17)}${page==="academy"?"К урокам":"К задачам"}</button>
 <strong>${esc(study)}</strong>${iButton("flip","flip","Перевернуть доску")}</div>
 ${gameBoard()}</section>
 <section class="paper side task-panel"><h1>${esc(title)}</h1>${info}
 <div id="feedback" role="status" hidden></div><div id="task-actions" class="stack">${footer}</div></section></div>`;
}
export async function academy(s){
 const {items}=await s.get("lessons");
 if(!s.active)return;
 if(s.id)return lesson(s,items);
 const done=items.filter(i=>i.done).length;
 const next=items.find(i=>!i.done);
 s.mount(`<div class="page">${heading("Шахматная академия","От первого хода до комбинаций и эндшпиля.")}
 <section class="paper align learn-head">${icon("study",39)}${progress(done,items.length,"Пройдено уроков")}
 <button class="btn primary" ${next?nav("academy",next.id):nav("puzzles")}>${next?done?"Продолжить":"Начать":"К задачам"}${icon("arrow",19)}</button></section>
 <div id="level"></div><div id="curriculum" class="course-grid"></div></div>`);
 function render(filter){
  $("#level").innerHTML=tabBar(levels,filter,"level");
  const group=new Map();
  for(const [index,t] of items.entries()){
   if(filter!=="all"&&String(t.level)!==filter)continue;
   if(!group.has(t.category))group.set(t.category,[]);
   group.get(t.category).push(`<button class="list-line" ${nav("academy",t.id)}>
   <span class="num ${t.done?"done":""}">${t.done?icon("check",18):String(index+1).padStart(2,"0")}</span>
   <span class="grow"><b>${esc(t.title)}</b><small>${levels[t.level]}${t.done?" · Пройдено":""}</small></span>${icon("chevron",18)}</button>`);
  }
  $("#curriculum").innerHTML=[...group].map(([name,rows])=>`<section class="paper"><h2>${esc(name)}</h2><div class="list">${rows.join("")}</div></section>`).join("");
 }
 render("all");
 s.delegate(app,"[data-level]",el=>render(el.dataset.level));
}
function lesson(s,items){
 const index=items.findIndex(t=>t.id===s.id);
 if(index<0)throw Error("Урок не найден");
 const t=items[index],next=items[index+1];
 const turn=t.fen.split(" ")[1]==="b"?"black":"white";
 s.mount(taskFrame("academy",t.title,moveSide(turn),
 `<div class="align">${pill("Урок "+(index+1)+" из "+items.length)}${pill(t.category,"green")}</div>
 <p>${esc(t.description)}</p><div class="task">${icon("board",21)}<strong>${esc(t.task)}</strong></div>`,
 `<button class="btn primary" id="next" ${next?nav("academy",next.id):nav("puzzles")} hidden>${next?"Следующий урок":"К задачам"}${icon("arrow",18)}</button>${btn("reset","Начать заново","retry","subtle")}`));
 const board=new Board($("#board"),s,async move=>{
  const result=await api("lessons/"+t.id+"/move",{move},s.signal);
  if(!s.active)return;
  message(result.message,result.correct);
  if(result.correct){
   board.set(result,true);
   soundFor(result);$("#next").hidden=false;
   ctx.medals();
  }
 });
 function reset(){
  board.set({...t,ply:0,turn,can_move:true});
  message("");$("#next").hidden=true;
 }
 board.flip(turn==="black");reset();
 s.actions(app,{flip:()=>board.flip(),reset});
}
export async function puzzles(s){
 if(s.id)return puzzle(s);
 const {items,daily}=await s.get("puzzles");
 if(!s.active)return;
 const solved=items.filter(t=>t.solved).length,today=items.find(t=>t.id===daily);
 const next=items.find(t=>t.in_progress&&!t.solved)||items.find(t=>!t.solved);
 s.mount(`<div class="page">${heading("Шахматные задачи","Найдите форсированный мат за один, два или три хода.")}
 <div class="puzzle-head"><section class="paper align learn-head">${progress(solved,items.length,"Решено задач")}
 ${next?`<button class="btn primary" ${nav("puzzles",next.id)}>${solved||next.in_progress?"Продолжить":"Решать"}${icon("arrow",18)}</button>`:""}</section>
 <button class="daily" ${nav("puzzles","daily")}><span class="daily-icon">${dailyArt}</span><span class="grow"><strong>Задача дня</strong><small>${today.solved?"Решена":mate(today.mate)}</small></span>${icon(today.solved?"check":"chevron")}</button></div>
 <div id="level"></div><div id="tasks" class="stack"></div></div>`);
 function render(filter){
  $("#level").innerHTML=tabBar({all:"Все",one:"В 1 ход",two:"В 2 хода",three:"В 3 хода"},filter,"level");
  $("#tasks").innerHTML=[1,2,3].filter(n=>filter==="all"||["one","two","three"][n-1]===filter).map(n=>{
   const group=items.filter(t=>t.mate===n);
   return `<section class="paper stack"><div class="panel-heading"><h2>${mate(n)}</h2>${pill(group.filter(t=>t.solved).length+" / "+group.length)}</div>
   <div class="task-grid">${group.map(t=>`<button ${nav("puzzles",t.id)} class="task-id ${t.solved?"done":t.in_progress?"partial":""}" aria-label="Задача ${t.number}${t.solved?", решена":t.in_progress?", начата":""}">${t.number}${t.solved?icon("check",13):""}</button>`).join("")}</div></section>`;
  }).join("");
 }
 render("all");
 s.delegate(app,"[data-level]",el=>render(el.dataset.level));
}
async function puzzle(s){
 let t=await s.get("puzzles/"+s.id);
 if(!s.active)return;
 s.mount(taskFrame("puzzles",mate(t.mate),moveSide(t.color),
 `<div class="align">${pill("Задача № "+t.number)}${s.id==="daily"?pill("Задача дня","green"):""}</div>
 <div id="remaining"></div><p id="puzzle-note"></p>`,""));
 let submitting=false;
 const board=new Board($("#board"),s,move=>send({move}));
 board.flip(t.color==="black");
 async function send(data){
  if(submitting||board.animating)return;
  submitting=true;
  try{
   const answer=await api("puzzles/"+t.id+"/move",{...data,ply:t.ply},s.signal);
   if(!s.active)return;
   if(data.action==="hint")return board.showHint(answer.square);
   t=answer;render(t.correct);
   if(t.correct)soundFor(t);
   if(t.done)ctx.medals();
  }finally{submitting=false}
 }
 function render(animate=false){
  board.set({...t,can_move:!t.done},animate);
  $("#remaining").innerHTML=progress(Math.ceil(t.ply/2),t.mate,"Найдено ходов");
  $("#puzzle-note").textContent=t.done?"Попыток за всё время — "+t.attempts:"Вы играете "+(t.color==="white"?"белыми.":"чёрными.")+" После вашего хода соперник ответит автоматически.";
  message(t.message||(t.done?"Задача решена!":""),t.correct||t.done);
  $("#task-actions").innerHTML=(t.done?btn("next","Следующая задача","arrow","primary"):btn("hint","Подсказка","hint"))+btn("reset","Начать заново","retry","subtle");
 }
 render();
 s.actions(app,{flip:()=>board.flip(),hint:()=>send({action:"hint"}),reset:()=>send({action:"reset"}),next:async()=>{
  const {items}=await s.get("puzzles");
  const next=items.slice(t.number).concat(items.slice(0,t.number-1)).find(k=>!k.solved);
  if(s.active)go("puzzles",next?.id||"");
 }});
}
