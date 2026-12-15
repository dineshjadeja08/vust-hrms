if('serviceWorker' in navigator && window.isSecureContext)navigator.serviceWorker.register('/worker.js');
const gps=document.querySelector('#gps');
gps?.addEventListener('click',()=>{
 const note=document.querySelector('#geo');
 const fail=()=>{note.textContent='Location unavailable. You can still clock in.';gps.disabled=false};
 if(!navigator.geolocation){fail();return}
 gps.disabled=true;note.textContent='Finding your location…';
 navigator.geolocation.getCurrentPosition(({coords})=>{
  if(coords.accuracy>10000){fail();return}
  for(const k of ['latitude','longitude','accuracy']){
   const field=document.createElement('input');field.name=k;field.value=coords[k];field.type='hidden';gps.form.append(field)
  }
  note.textContent='Attached for this punch. Reload to remove.';
 },fail,{timeout:10000,maximumAge:0});
});
const inbox=document.querySelector('#unread');
if(inbox)setInterval(async()=>{
 if(document.hidden)return;
 try{
  const res=await fetch('/feed/',{cache:'no-store'});
  if(res.ok&&!res.redirected)inbox.textContent=(await res.json()).count;
 }catch{}
},30000);
let moving=null;
document.querySelectorAll('[data-candidate]').forEach(item=>{
 item.ondragstart=e=>{moving=item;e.dataTransfer.setData('text/plain',item.dataset.candidate)};
 item.ondragend=()=>{moving=null};
});
document.querySelectorAll('[data-stage]').forEach(stage=>{
 stage.ondragover=e=>{if(moving)e.preventDefault()};
 stage.ondrop=e=>{
  e.preventDefault();
  if(!moving||stage.contains(moving))return;
  const form=document.querySelector('#moveCandidate');
  if(confirm('Move '+moving.querySelector('a').textContent+' to '+stage.dataset.stage+'?')){
   form.setAttribute('action','/hiring/'+moving.dataset.candidate+'/');form.elements.stage.value=stage.dataset.stage;form.requestSubmit();
  }
 };
});
document.addEventListener('submit',e=>{
 if(e.submitter?.name==='csv'||e.submitter?.formMethod==='dialog'||e.target.method==='dialog'||e.target.getAttribute('action')?.startsWith('/reports/'))return;
 setTimeout(()=>document.body.classList.add('loading'),250)
});
window.addEventListener('pageshow',()=>document.body.classList.remove('loading'));
document.querySelectorAll('[data-dialog]').forEach(b=>b.onclick=()=>document.getElementById(b.dataset.dialog).showModal());
document.querySelector('dialog[data-invalid]')?.showModal();
const master=document.querySelector('#everyone');
if(master){
 const choices=Array.from(document.querySelectorAll('#selection [name=member]'));
 const refresh=()=>{
  const total=choices.filter(c=>c.checked).length;
  master.indeterminate=total>0&&total<choices.length;
  master.checked=total===choices.length&&total>0;
  document.querySelector('#batch').hidden=!total;
  document.querySelector('#selectedCount').textContent=total+' selected';
 };
 master.onchange=()=>{choices.forEach(c=>c.checked=master.checked);refresh()};
 choices.forEach(c=>c.onchange=refresh);
 master.form.onreset=()=>setTimeout(refresh,0);
 window.addEventListener('pageshow',refresh);
}
const issuePanel=document.querySelector('#exceptions');
document.querySelector('a[href="#exceptions"]')?.addEventListener('click',()=>{issuePanel.open=true});
