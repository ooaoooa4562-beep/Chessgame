import {api, ApiError, ctx, emit, toast} from "./ui.js";

// A missed commit is recovered on the next heartbeat or on reconnect. Commands
// are never blindly retried: a response can be lost after the commit.
export class Link{
 constructor(scope,code="",onState=()=>{},onStatus=()=>{}){
  this.scope=scope;this.code=code;this.onState=onState;this.onStatus=onStatus;
  this.pending=new Map();this.seq=0;this.revision=-1;this.backoff=500;
  this.ready=false;this.lastBeat=0;this.lastPoll=0;this.socket=null;
  scope.clean(()=>{this.disconnect();clearTimeout(this.retry)});
  scope.on(window,"online",()=>this.connect());
  scope.on(window,"offline",()=>{this.disconnect();this.status(false)});
  scope.on(document,"visibilitychange",()=>{
    if(!document.hidden){this.connect();this.sync()}
  });
  scope.interval(()=>this.tick(),500);
  this.connect();
 }
 status(ready){
  this.ready=ready;
  if(!this.code)ctx.lobby=ready;
  this.onStatus(ready?"live":navigator.onLine?"fallback":"offline");
 }
 disconnect(){
  if(this.socket){
   this.socket.onclose=null;
   this.socket.close();this.socket=null;
  }
  this.ready=false;
  for(const entry of this.pending.values()){
   clearTimeout(entry.timer);
   entry.reject(new ApiError("Связь прервалась. Сверяем позицию с сервером.",0));
  }
  this.pending.clear();
 }
 reconnect(){
  this.disconnect();
  if(!this.scope.active)return;
  this.status(false);
  clearTimeout(this.retry);
  this.retry=setTimeout(()=>this.connect(),this.backoff+Math.random()*300);
  this.backoff=Math.min(15000,this.backoff*1.8);
  if(this.code)this.poll();
 }
 connect(){
  if(!this.scope.active||!navigator.onLine||this.socket&&this.socket.readyState<2)return;
  clearTimeout(this.retry);
  this.started=performance.now();
  let ws;
  try{ws=new WebSocket((location.protocol==="https:"?"wss://":"ws://")+location.host+"/ws/"+(this.code?"room/"+this.code:"lobby")+"/")}
  catch{return this.reconnect()}
  this.socket=ws;
  ws.onclose=event=>{
   if(ws!==this.socket)return;
   if(event.code===4403&&this.code){this.disconnect();this.onStatus("forbidden");return}
   this.reconnect();
  };
  ws.onerror=()=>ws.close();
  ws.onmessage=event=>{
   if(ws!==this.socket||!this.scope.active)return;
   let msg;try{msg=JSON.parse(event.data)}catch{return this.reconnect()}
   this.heard=performance.now();this.backoff=500;
   if(!this.ready){
    this.status(true);
    this.beat();
    if(!this.code)emit("connected");
   }
   if(msg.type==="pong"){
    const now=Date.now(),rtt=now-this.sent;
    if(rtt>=0&&rtt<5000){
      this.skew=msg.server_ms-(now-rtt/2);
      this.halfRtt=rtt/2;
    }
    if("opponent" in msg)this.onStatus("opponent",msg.opponent);
   }
   if(msg.state)this.receive(msg.state);
   if(msg.type==="notice")emit("notice",msg);
   const task=this.pending.get(msg.request);
   if(task){
    clearTimeout(task.timer);this.pending.delete(msg.request);
    if(msg.type==="error"){task.reject(new ApiError(msg.error,msg.status));this.sync()}
    else task.resolve(msg.state);
   }else if(msg.type==="error")toast(msg.error,"error");
  };
 }
 receive(s,transit){
  if(s.id!==this.code||s.revision<this.revision||!this.scope.active)return;
  this.revision=s.revision;
  const elapsed=Number.isFinite(this.skew)?Date.now()+this.skew-s.server_ms:transit??0;
  this.onState(s,Math.min(5000,Math.max(0,elapsed)));
 }
 beat(){
  if(this.socket?.readyState!==1)return;
  this.lastBeat=performance.now();this.sent=Date.now();
  this.socket.send(JSON.stringify({type:"ping",revision:this.revision}));
 }
 tick(){
  if(document.hidden)return;
  const now=performance.now();
  if(this.ready){
   if(now-this.heard>26000){this.reconnect();return}
   if(now-this.lastBeat>=11000)this.beat();
  }else if(navigator.onLine){
   if(this.socket&&now-this.started>6500)this.reconnect();
   if(this.code&&now-this.lastPoll>1850)this.poll();
  }
 }
 sync(){
  if(!this.code)return;
  if(this.ready&&this.socket?.readyState===1)this.socket.send('{"type":"sync"}');
  else this.poll();
 }
 async poll(){
  if(!this.scope.active||!this.code||!navigator.onLine||this.polling)return;
  this.polling=true;this.lastPoll=performance.now();
  try{
   const s=await this.scope.get("room/"+this.code);
   if(!this.ready){this.receive(s,(performance.now()-this.lastPoll)/2);this.onStatus("fallback")}
  }catch(err){
   if(err.status===404||err.status===403)this.onStatus("forbidden");
   else if(this.scope.active)this.onStatus("offline");
  }finally{this.polling=false}
 }
 async send(type,params={}){
  if(!navigator.onLine)throw new ApiError("Нет подключения к сети",0);
  if(!this.ready||this.socket?.readyState!==1){
   const start=performance.now();
   try{
    const s=await api("room/"+this.code+"/"+type,params);
    this.receive(s,(performance.now()-start)/2);
    return s;
   }catch(err){this.sync();throw err}
  }
  const request=++this.seq;
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{
     this.pending.delete(request);this.reconnect();
     reject(new ApiError("Сервер не ответил. Проверяем состояние партии.",0));
    },12000);
    this.pending.set(request,{resolve,reject,timer});
    try{this.socket.send(JSON.stringify({...params,type,request}))}
    catch{this.reconnect()}
  });
 }
}
