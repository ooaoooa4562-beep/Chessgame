import { $, bus, dialog, modal, btn, prefs, fail, esc, sound } from "./ui.js";
import {piece, pieceNames, isWhite} from "./pieces.js";
const files="abcdefgh";
export function parse(fen){
 const out={};
 fen.split(" ")[0].split("/").forEach((row,r)=>{
  let f=0;
  for(const p of row){
    if(/\d/.test(p))f+=Number(p);
    else if(pieceNames[p.toLowerCase()])out[files[f++]+(8-r)]=p;
  }
 });
 return out;
}

export function gameBoard(name="board"){
 return `<div class="board-wrap"><div class="board" id="${name}" role="group" aria-label="Шахматная доска"></div></div>`;
}

function coord(square,flipped){
 const x=files.indexOf(square[0]),y=8-Number(square[1]);
 return flipped?[7-x,7-y]:[x,y];
}
function squareAt(x,y,flipped){
 if(x<0||y<0||x>=8||y>=8)return "";
 return files[flipped?7-x:x]+(flipped?y+1:8-y);
}
function transform(sq,flipped){
 const [x,y]=coord(sq,flipped);
 return `translate(${x*100}%,${y*100}%)`;
}

export class Board{
 constructor(el,scope,onMove){
  this.el=el;this.scope=scope;this.onMove=onMove;
  this.cells=new Map();this.nodes=new Map();
  this.position={};this.state={};this.selected="";this.queued="";this.flipped=false;
  this.transition=0;
  this.makeGrid();
  // A whole number of CSS pixels per tile even in fractional Telegram viewports.
  const resize=()=>{
   const w=el.parentElement.clientWidth;
   if(w>0)el.style.width=(8*Math.floor(w/8))+"px";
  };
  resize();
  const observer=new ResizeObserver(resize);
  observer.observe(el.parentElement);
  scope.clean(()=>{observer.disconnect();this.transition++;this.endDrag()});
  scope.on(bus,"settings",()=>{
    if(!prefs.premove)this.cancelPremove();
    if(this.style!==prefs.pieces){
     this.style=prefs.pieces;
     for(const [sq,node] of this.nodes)node.innerHTML=piece(this.position[sq]);
    }
    this.mark();
  });
  scope.on(el,"pointerdown",e=>this.startDrag(e));
  scope.on(el,"pointermove",e=>this.moveDrag(e));
  scope.on(el,"pointerup",e=>this.release(e));
  scope.on(el,"pointercancel",()=>this.endDrag());
  scope.on(el,"lostpointercapture",()=>this.endDrag());
  scope.on(el,"contextmenu",e=>{e.preventDefault();this.cancelPremove()});
  scope.on(el,"click",e=>{
    if(e.detail===0){
     const target=e.target.closest(".sq");
     if(target)this.choose(target.dataset.square);
    }
  });
  scope.on(el,"keydown",e=>{
    if(e.key==="Escape"){this.cancelPremove();return}
    const dir={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowRight:[1,0],ArrowLeft:[-1,0]}[e.key];
    if(!dir||!e.target.dataset.square)return;
    e.preventDefault();
    const [x,y]=coord(e.target.dataset.square,this.flipped);
    const next=this.cells.get(squareAt(x+dir[0],y+dir[1],this.flipped));
    if(next){e.target.tabIndex=-1;next.tabIndex=0;next.focus()}
  });
 }
 makeGrid(){
  this.endDrag();
  this.cells.clear();
  const fragment=document.createDocumentFragment();
  for(let y=0;y<8;y++)for(let x=0;x<8;x++){
   const sq=squareAt(x,y,this.flipped),el=document.createElement("button");
   el.type="button";el.tabIndex=(x===0&&y===0)?0:-1;
   el.dataset.square=sq;
   el.className="sq "+((x+y)%2?"dark":"light");
   if(x===0)el.innerHTML=`<span class="coord" aria-hidden="true" data-char="${sq[1]}"></span>`;
   if(y===7)el.insertAdjacentHTML("beforeend",`<span class="coord file" aria-hidden="true" data-char="${sq[0]}"></span>`);
   fragment.append(el);this.cells.set(sq,el);
  }
  this.layer??=document.createElement("div");
  this.layer.className="piece-layer";this.layer.setAttribute("aria-hidden","true");
  fragment.append(this.layer);
  this.el.replaceChildren(fragment);
 }
 flip(value=!this.flipped){
  if(this.flipped===value)return;
  this.transition++;
  this.animating=false;
  this.flipped=value;
  this.makeGrid();
  this.paint(this.state.fen,[],false);
  this.mark();
 }
 get canPremove(){
  return prefs.premove&&!this.state.can_move&&!!this.state.premoves?.length;
 }
 get options(){
  return this.canPremove?this.state.premoves:this.state.legal||[];
 }
 set(state,animate=false){
  const before=this.state;
  this.state=state;
  if(before.fen===state.fen&&this.nodes.size){
   if(!this.animating)this.mark();
   return;
  }
  this.endDrag();
  this.selected="";this.hint="";
  const token=++this.transition;
  this.animating=false;
  const frames=state.frames||[];
  let fresh=[];
  if(animate&&before.fen&&prefs.animation&&frames.length){
   const from=before.moves?.length??before.ply??0,to=state.moves?.length??state.ply??0;
   const candidates=frames.filter(f=>f.ply>from&&f.ply<=to);
   if(candidates.length===to-from&&candidates.length<=2)fresh=candidates;
  }
  const show=async()=>{
   if(fresh.length){
    this.animating=true;
    for(const frame of fresh){
     if(token!==this.transition)return;
     this.mark({...frame,last:frame.uci,turn:frame.fen.split(" ")[1]==="b"?"black":"white"},false);
     await Promise.all(this.paint(frame.fen,frame.paths,true));
    }
    if(token!==this.transition)return;
    this.animating=false;
   }else this.paint(state.fen,[],false);
   this.mark();
   if(this.queued&&state.can_move){
    const move=this.queued;
    this.cancelPremove();
    if(state.legal?.includes(move))this.submit(move);
   }else if(state.result)this.cancelPremove();
  };
  show().catch(fail);
 }
 paint(fen,paths=[],animate=true){
  if(!fen)return [];
  const pos=parse(fen),origins=new Map(paths.map(m=>[m.slice(2,4),m.slice(0,2)]));
  const previous=this.nodes,next=new Map(),animations=[];
  const moved=new Set(origins.values());
  this.style=prefs.pieces;
  for(const [sq,p] of Object.entries(pos)){
   const oldSq=origins.get(sq)||sq;
   let node=previous.get(oldSq);
   if(!node||(moved.has(oldSq)&&!origins.has(sq))){
    node=document.createElement("div");node.className="man";
    this.layer.append(node);
   }
   if(node.dataset.piece!==p){node.dataset.piece=p;node.innerHTML=piece(p)}
   node.dataset.at=sq;
   const to=transform(sq,this.flipped);
   node.style.transform=to;
   if(animate&&oldSq!==sq&&node.animate&&prefs.animation){
    const a=node.animate([{transform:transform(oldSq,this.flipped),zIndex:3},{transform:to,zIndex:3}],{duration:145,easing:"cubic-bezier(.22,.72,.2,1)"});
    animations.push(a.finished.catch(()=>{}));
   }
   next.set(sq,node);
  }
  const keep=new Set(next.values());
  for(const node of previous.values())if(!keep.has(node))node.remove();
  this.nodes=next;this.position=pos;
  return animations;
 }
 mark(view=this.state,interactive=true){
  const pos=view.fen?parse(view.fen):this.position;
  const targets=new Set();const captures=new Set();
  if(interactive&&this.selected){
   for(const m of this.options){
    if(!m.startsWith(this.selected))continue;
    const to=m.slice(2,4);targets.add(to);
    if((view.captures||[]).includes(m)||pos[to]&&isWhite(pos[to])!==isWhite(pos[this.selected]||""))captures.add(to);
   }
  }
  const last=view.last||"";
  for(const [sq,el] of this.cells){
   const p=pos[sq];
   const checked=view.check&&p===(view.turn==="white"?"K":"k");
   const selected=interactive&&sq===this.selected;
   const target=targets.has(sq),capture=captures.has(sq);
   const cls=["sq",(Number(sq[1])+files.indexOf(sq[0]))%2?"dark":"light",
    (sq===last.slice(0,2)||sq===last.slice(2,4))&&"last",checked&&"checked",
    selected&&"selected",sq===this.hint&&"hint",target&&"target",capture&&"capture",
    (sq===this.queued.slice(0,2)||sq===this.queued.slice(2,4))&&"queued"].filter(Boolean).join(" ");
   if(el.className!==cls)el.className=cls;
   const name=sq+(p?`, ${isWhite(p)?"белые":"чёрные"}, ${pieceNames[p.toLowerCase()]}`:"")
     +(checked?", шах":"")+(capture?", взятие":target?", доступный ход":"");
   if(el.getAttribute("aria-label")!==name)el.setAttribute("aria-label",name);
   if(el.getAttribute("aria-pressed")!==String(selected))el.setAttribute("aria-pressed",String(selected));
  }
 }
 showHint(sq){this.hint=sq;this.selected=sq;this.mark()}
 cancelPremove(){this.selected="";this.queued="";this.hint="";this.mark();this.onQueue?.("")}
 canStart(sq){
  return !!this.position[sq]&&this.options.some(m=>m.startsWith(sq));
 }
 startDrag(e){
  if(e.button!==0||!e.isPrimary||this.busy||this.animating||this.drag)return;
  const square=e.target.closest(".sq")?.dataset.square;
  if(!square)return;
  this.drag={id:e.pointerId,x:e.clientX,y:e.clientY,square,rect:this.el.getBoundingClientRect(),active:false};
  this.el.setPointerCapture(e.pointerId);
 }
 moveDrag(e){
  const d=this.drag;
  if(!d||d.id!==e.pointerId)return;
  if(!d.active){
   if(Math.hypot(e.clientX-d.x,e.clientY-d.y)<5||!this.canStart(d.square))return;
   this.selected=d.square;this.queued="";d.active=true;
   d.node=this.nodes.get(d.square);
   d.node.classList.add("drag");this.mark();
  }
  e.preventDefault();
  const size=d.rect.width/8;
  const fit=n=>Math.min(7,Math.max(0,n/size-.5))*100;
  const tx=fit(e.clientX-d.rect.left),ty=fit(e.clientY-d.rect.top);
  d.node.style.transform=`translate(${tx}%,${ty}%)`;
  const to=this.hit(e,d);
  if(d.over!==to){this.cells.get(d.over)?.classList.remove("over");this.cells.get(to)?.classList.add("over");d.over=to}
 }
 hit(e,d){
  return squareAt(Math.floor(8*(e.clientX-d.rect.left)/d.rect.width),Math.floor(8*(e.clientY-d.rect.top)/d.rect.height),this.flipped);
 }
 endDrag(){
  const d=this.drag;if(!d)return;
  if(d.node){
   d.node.style.transform=transform(d.square,this.flipped);
   d.node.classList.remove("drag");
   this.cells.get(d.over)?.classList.remove("over");
  }
  this.drag=null;
  if(this.el.hasPointerCapture(d.id))this.el.releasePointerCapture(d.id);
 }
 release(e){
  const d=this.drag;if(!d||e.pointerId!==d.id)return;
  const to=this.hit(e,d);
  this.endDrag();
  if(to&&(d.active||to===d.square))this.choose(to);
  else if(d.active){this.selected="";this.mark()}
 }
 choose(sq){
  if(this.pending||this.busy||this.animating||!this.scope.active)return;
  const choices=this.selected?this.options.filter(m=>m.slice(0,4)===this.selected+sq):[];
  if(choices.length===1)return this.submit(choices[0]);
  if(choices.length>1){
   const white=isWhite(this.position[this.selected]);
   const s=modal("Превращение пешки",`<div class="promotions">${choices.map(m=>`<button type="button" aria-label="${esc(pieceNames[m[4]])}" data-promotion="${m}">${piece(white?m[4].toUpperCase():m[4])}</button>`).join("")}</div>${btn("close","Отмена")}`);
   s.delegate(dialog,"[data-promotion]",el=>{dialog.close();if(this.options.includes(el.dataset.promotion))return this.submit(el.dataset.promotion)});
   return;
  }
  if(this.queued)this.cancelPremove();
  this.selected=this.selected!==sq&&this.canStart(sq)?sq:"";this.hint="";this.mark();
 }
 async submit(move){
  this.selected="";
  if(this.canPremove){this.queued=move;this.mark();this.onQueue?.(move);return}
  if(!this.state.legal?.includes(move)||this.busy)return;
  this.busy=true;this.mark();
  try{await this.onMove(move)}catch(e){fail(e)}
  finally{this.busy=false}
 }
}
export function soundFor(state){
 const last=state.frames?.at(-1);
 sound(state.result||state.done?"end":state.check?"check":last?.taken?"capture":"move");
}
