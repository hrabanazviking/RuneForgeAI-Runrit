// Runrit media viewer + peek behaviour. Vanilla JS, no dependencies.
(function(){
'use strict';
var ZOOMS=['zoom-fit','zoom-actual','zoom-fill'];
function setZoom(root,mode){ZOOMS.forEach(function(z){root.classList.remove(z);});root.classList.add('zoom-'+mode);}
function walk(direction){var dir=direction==='prev'||direction===-1?-1:1;if(typeof window.runritWalk==='function'){window.runritWalk(dir);}document.dispatchEvent(new CustomEvent('runrit:walk',{detail:{direction:dir}}));}
function initViewer(root){
 root.querySelectorAll('[data-zoom]').forEach(function(b){b.addEventListener('click',function(){setZoom(root,b.getAttribute('data-zoom'));});});
 root.querySelectorAll('[data-walk]').forEach(function(b){b.addEventListener('click',function(){walk(b.getAttribute('data-walk'));});});
}
document.addEventListener('keydown',function(e){
 if(e.key==='ArrowLeft'){walk(-1);}
 else if(e.key==='ArrowRight'){walk(1);}
 else if(e.key==='Escape'){closePeek();}
});
// Peek: open/close, Escape closes, focus returns to the editor line / glyph.
var lastPeekTrigger=null;
function openPeek(panel,trigger){lastPeekTrigger=trigger||document.activeElement;panel.hidden=false;var c=panel.querySelector('[data-peek-close]');if(c)c.focus();}
function closePeek(){document.querySelectorAll('[data-peek-panel]').forEach(function(p){p.hidden=true;});if(lastPeekTrigger&&lastPeekTrigger.focus)lastPeekTrigger.focus();}
document.querySelectorAll('[data-peek-open]').forEach(function(b){b.addEventListener('click',function(){var panel=b.parentElement.querySelector('[data-peek-panel]')||document.querySelector('[data-peek-panel]');if(panel)openPeek(panel,b);});});
document.querySelectorAll('[data-peek-close]').forEach(function(b){b.addEventListener('click',closePeek);});
document.querySelectorAll('[data-runrit-viewer]').forEach(initViewer);
window.RunritViewer={setZoom:setZoom,walk:walk,openPeek:openPeek,closePeek:closePeek};
})();
