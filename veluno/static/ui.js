document.querySelector('#open')?.addEventListener('click',()=>document.querySelector('dialog').showModal());
document.addEventListener('submit',e=>{
 if(e.submitter?.name==='csv'||e.submitter?.formMethod==='dialog')return;
 if(e.target.method!=='dialog' && (!/^\/(export|reports\/\d+)\//.test(e.target.getAttribute('action')||'') || e.submitter?.name==='stop')) document.querySelector('#progress').textContent='Working…';
});
window.addEventListener('pageshow',()=>document.querySelector('#progress').textContent='');
document.addEventListener('keydown',e=>{
 if(e.key==='Escape')document.querySelectorAll('details[open]').forEach(d=>{
 if(true){if(d.contains(document.activeElement))d.querySelector('summary').focus();d.open=false;}
 });
});
const panel=document.querySelector('#panel'),toggle=document.querySelector('#toggle');
function reveal(show){
 panel?.classList.toggle('visible',show);
 toggle?.setAttribute('aria-expanded',String(show));
}
toggle?.addEventListener('click',()=>{const show=!panel.classList.contains('visible');reveal(show);if(show)panel.querySelector('summary').focus()});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape' && panel?.classList.contains('visible')){reveal(false);toggle.focus()}
 if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'&&document.querySelector('#global')){e.preventDefault();document.querySelector('#global').focus()}
});
document.addEventListener('click',e=>{
 document.querySelectorAll('.pop[open]').forEach(d=>{if(!d.contains(e.target))d.open=false});
 if(panel&&!panel.contains(e.target)&&!toggle.contains(e.target))reveal(false)
});
document.addEventListener('focusin',e=>{
 if(panel&&!panel.contains(e.target)&&e.target!==toggle)reveal(false)
});
const searchBox=document.getElementById('global');
function searchHint(){if(searchBox) searchBox.placeholder=innerWidth<=760?'Search workspace…':'Search people, applicants or payroll…'}
searchHint();
window.addEventListener('resize',searchHint);
