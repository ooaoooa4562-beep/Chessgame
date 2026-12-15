import {$,esc,app} from "./ui.js";

// Each point is an actual position or rating change. Project the same index onto
// a line, a keyboard slider and a persistent, readable value.
export function plot({values,labels,title,index=values.length-1,limits,scale,axis}){
 if(values.length<2)return "";
 const lo=Math.min(...values),hi=Math.max(...values);
 const min=limits?.[0]??Math.floor((lo-3)/5)*5;
 const max=limits?.[1]??Math.ceil((hi+3)/5)*5;
 const x=i=>+(i/(values.length-1)*500).toFixed(2);
 const y=v=>+(120*(max-Math.min(max,Math.max(min,v)))/(max-min)).toFixed(2);
 const points=values.map((v,i)=>x(i)+","+y(v)).join(" ");
 const current=Math.max(0,Math.min(index,values.length-1));
 const base=y(limits?0:min);
 return `<div class="chart">
  <div class="plot">
   <div class="y-axis" aria-hidden="true"><span>${esc(scale?.[1]??max)}</span><span>${esc(scale?.[2]??Math.round((max+min)/2))}</span><span>${esc(scale?.[0]??min)}</span></div>
   <div class="plot-track" tabindex="0" role="slider" aria-label="${esc(title)}" aria-valuemin="0" aria-valuemax="${values.length-1}" aria-valuenow="${current}" aria-valuetext="${esc(labels[current])}">
    <svg viewBox="0 0 500 120" preserveAspectRatio="none" aria-hidden="true">
     <path class="rule" d="M0 0H500M0 60H500M0 120H500" vector-effect="non-scaling-stroke"/>
     <polygon points="0,${base} ${points} 500,${base}" fill="currentColor" opacity=".12"/>
     <polyline points="${points}" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" fill="none" vector-effect="non-scaling-stroke"/>
     <path d="M${x(current)} 0V120" stroke="currentColor" opacity=".7" stroke-dasharray="4 4" vector-effect="non-scaling-stroke"/>
    </svg>
    <span class="plot-dot" style="left:${x(current)/5}%;top:${y(values[current])/1.2}%"></span>
   </div>
  </div>
  <div class="panel-heading chart-labels"><small>${esc(axis[0])}</small><small>${esc(axis[1])}</small></div>
  <output class="chart-value">${esc(labels[current])}</output></div>`;
}
export function bindPlot(s,change){
 function choose(el,value){
  const index=Math.min(+el.getAttribute("aria-valuemax"),Math.max(0,value));
  const preserve=document.activeElement===el;
  change(index);
  if(preserve)$(".plot-track",app)?.focus({preventScroll:true});
 }
 s.delegate(app,".plot-track",(el,e)=>{
  const {left,width}=el.getBoundingClientRect();
  choose(el,Math.round((e.clientX-left)/width*Number(el.getAttribute("aria-valuemax"))));
 });
 s.on(app,"keydown",e=>{
  if(!e.target.matches(".plot-track"))return;
  const index=Number(e.target.getAttribute("aria-valuenow"));
  const step={ArrowLeft:-1,ArrowRight:1,ArrowUp:1,ArrowDown:-1,Home:-Infinity,End:Infinity,PageUp:10,PageDown:-10}[e.key];
  if(step===undefined)return;
  e.preventDefault();e.stopPropagation();choose(e.target,index+step);
 });
}
