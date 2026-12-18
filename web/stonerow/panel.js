"use strict";
/* WS-8 Stone Row panel (W2). Dual export: Node module + browser global RunritPanel. Store shape: CONTRACT.md */
(function(g){
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
function pad(n){return String(n).padStart(2,"0");}
var MONTHS=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
function timeInWords(iso,now){var d=new Date(iso); if(isNaN(d)) return String(iso||""); var n=now?new Date(now):new Date(); var hm=pad(d.getHours())+":"+pad(d.getMinutes()); var same=function(a,b){return a.getFullYear()===b.getFullYear()&&a.getMonth()===b.getMonth()&&a.getDate()===b.getDate();}; if(same(d,n)) return "today, "+hm; var y=new Date(n); y.setDate(y.getDate()-1); if(same(d,y)) return "yesterday, "+hm; return d.getDate()+" "+MONTHS[d.getMonth()]+(d.getFullYear()!==n.getFullYear()?" "+d.getFullYear():"")+", "+hm;}
function changeInWords(s){var a=Number(s.words_added||0),r=Number(s.words_removed||0); var parts=[]; if(a) parts.push("+"+a+" words"); if(r) parts.push("\u2212"+r); return parts.length?parts.join(", "):"no words changed";}
var LIVING_ID="__living__";
function kindMark(k){return k==="agent"?"\u16b1 agent":"person";}
function cardHTML(s,livingId,opts){
 var named=!!s.name; var isLiving=s.id===livingId;
 var title=named?'<span class="sr-name-gold">'+esc(s.name)+'</span>':'<span>'+esc(timeInWords(s.carved_at,opts.now))+'</span>';
 var h='<article class="sr-card'+(named?' sr-named':'')+'" data-id="'+esc(s.id)+'">';
 h+='<div>'+title+'</div>';
 h+='<div><span class="sr-carver">'+esc(s.carver&&s.carver.name)+'</span> <span class="sr-kind">'+esc(kindMark(s.carver&&s.carver.kind))+' \u00b7 '+(s.carver?esc(s.carver.kind):"")+'</span></div>';
 if(named) h+='<div class="sr-time">'+esc(timeInWords(s.carved_at,opts.now))+'</div>';
 h+='<div class="sr-change">'+esc(changeInWords(s))+'</div>';
 if(s.folded) h+='<div class="sr-folded">carved over '+esc(s.folded.minutes)+' minute'+(Number(s.folded.minutes)===1?"":"s")+'</div>';
 if(isLiving) h+='<div class="sr-living">living \u00b7 the living stone</div>';
 h+='<label><input type="checkbox" class="sr-compare" value="'+esc(s.id)+'"> Compare</label>';
 h+='<div class="sr-actions"><button type="button" class="sr-btn sr-restore" data-id="'+esc(s.id)+'">Restore this stone</button>';
 if(opts.role==="steward") h+='<button type="button" class="sr-btn sr-name" data-id="'+esc(s.id)+'">Name this stone</button>';
 h+='</div></article>'; return h;}
function createPanel(container,store,fileId,options){
 options=options||{}; var doc=container.ownerDocument||(typeof document!=="undefined"?document:null);
 var selected=[]; var stonesById={}; var lastData=null;
 container.innerHTML='<div class="sr-scrim"></div><aside class="sr-panel" aria-label="Stones"><div class="sr-head"><div><h2>Stones</h2><div class="sr-file">'+esc(options.fileName||fileId||"")+'</div></div><button type="button" class="sr-close" aria-label="Close Stones">Close \u00d7</button></div><div class="sr-body"><div class="sr-skeleton" role="status">Loading stones\u2026</div></div><div class="sr-compare-bar"><button type="button" class="sr-btn sr-compare-btn" disabled>Compare</button></div></aside>';
 var scrim=container.querySelector(".sr-scrim"),panel=container.querySelector(".sr-panel"),body=container.querySelector(".sr-body"),cmpBtn=container.querySelector(".sr-compare-btn");
 function open(){scrim.classList.add("sr-open");panel.classList.add("sr-open");refresh();}
 function close(){scrim.classList.remove("sr-open");panel.classList.remove("sr-open");}
 scrim.addEventListener("click",close); container.querySelector(".sr-close").addEventListener("click",close);
 cmpBtn.addEventListener("click",function(){if(selected.length===2&&options.onCompare)options.onCompare(selected[0],selected[1]);});
 function updateCmp(){cmpBtn.disabled=selected.length!==2;}
 function bind(){
  container.querySelectorAll(".sr-compare").forEach(function(cb){cb.addEventListener("change",function(){selected=Array.prototype.map.call(container.querySelectorAll(".sr-compare:checked"),function(x){return x.value;});updateCmp();});});
  container.querySelectorAll(".sr-restore").forEach(function(b){b.addEventListener("click",function(){var s=stonesById[b.getAttribute("data-id")]; if(s&&options.onRestore)options.onRestore(s);});});
  container.querySelectorAll(".sr-name").forEach(function(b){b.addEventListener("click",function(){var s=stonesById[b.getAttribute("data-id")]; if(s&&options.onName)options.onName(s);});});
 }
 async function refresh(){
  body.innerHTML='<div class="sr-skeleton" role="status">Loading stones\u2026</div>';
  try{var data=await store.listStones(fileId); lastData=data; var stones=(data.stones||[]).slice().sort(function(a,b){return (b.seq||0)-(a.seq||0);}); stonesById={}; stones.forEach(function(s){stonesById[s.id]=s;});
   if(!stones.length){body.innerHTML='<p class="sr-empty">No stones yet \u2014 the first carving will stand here.</p>'; return;}
   var h='<article class="sr-card sr-living-entry"><div>Living file</div><div class="sr-living">living \u00b7 the living file</div><label><input type="checkbox" class="sr-compare" value="'+LIVING_ID+'"> Compare</label></article>';
   stones.forEach(function(s){h+=cardHTML(s,data.living_stone_id,options);}); body.innerHTML=h; bind();
  }catch(e){body.innerHTML='<p class="sr-empty">The stones could not be loaded.</p>';}
 }
 return {open:open,close:close,refresh:refresh,element:container,getSelected:function(){return selected.slice();}};
}
var api={createPanel:createPanel,timeInWords:timeInWords,changeInWords:changeInWords,escapeHtml:esc,LIVING_ID:LIVING_ID,cardHTML:cardHTML};
if(typeof module!=="undefined"&&module.exports)module.exports=api; g.RunritPanel=api;
})(typeof window!=="undefined"?window:globalThis);
