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
function searchHint(){if(searchBox) searchBox.placeholder=innerWidth<=760?'Search workspace…':'Search people, jobs, payroll…'}
searchHint();
window.addEventListener('resize',searchHint);
document.querySelector('#close-panel')?.addEventListener('click',()=>{reveal(false);toggle.focus()});
window.addEventListener('resize',()=>{if(toggle&&!toggle.getClientRects().length)reveal(false)});
const photoField=document.querySelector('input[name=photo]');
const photoStatus=document.querySelector('#photo-status');
if(photoField&&photoStatus){
 const original=document.querySelector('.person-banner .avatar');
 const preview=document.createElement('img');
 preview.className='preview';preview.alt='Selected profile photo';preview.hidden=true;
 original.after(preview);
 let url;
 photoField.addEventListener('change',()=>{
  if(url)URL.revokeObjectURL(url);
  const file=photoField.files[0];
  original.hidden=false;preview.hidden=true;
  photoField.setCustomValidity('');photoStatus.textContent='';
  if(!file)return;
  if(file.size>3000000||!file.type.startsWith('image/')){
   photoStatus.textContent='Choose an image up to 3 MB.';
   photoField.setCustomValidity(photoStatus.textContent);return;
  }
  preview.onload=()=>{preview.hidden=false;original.hidden=true;photoStatus.textContent='Save to apply your new photo.'};
  preview.onerror=()=>{photoStatus.textContent='This image cannot be displayed.'};
  url=URL.createObjectURL(file);preview.src=url;
 });
}
document.querySelectorAll('.auth2-form input[type="password"]').forEach(input=>{
 const wrap=document.createElement('div');
 wrap.className='pw-wrap';
 input.parentNode.insertBefore(wrap,input);
 wrap.appendChild(input);
 const btn=document.createElement('button');
 btn.type='button';
 btn.className='pw-toggle';
 btn.setAttribute('aria-label','Show password');
 btn.innerHTML='<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>';
 btn.addEventListener('click',()=>{
  const show=input.type==='password';
  input.type=show?'text':'password';
  btn.setAttribute('aria-label',show?'Hide password':'Show password');
  btn.classList.toggle('is-shown',show);
 });
 wrap.appendChild(btn);
});
document.querySelectorAll('.lp3-drop a').forEach(a=>a.addEventListener('click',()=>{const d=a.closest('details');if(d)d.open=false}));
const aiFab=document.getElementById('ai-fab'),aiBox=document.getElementById('ai-box'),aiClose=document.getElementById('ai-close'),aiForm=document.getElementById('ai-form'),aiInput=document.getElementById('ai-input'),aiLog=document.getElementById('ai-log');
if(aiFab&&aiBox&&aiForm){
 const aiHistory=[];
 const toggleAi=open=>{
  aiBox.hidden=!open;
  aiFab.setAttribute('aria-expanded',String(open));
  if(open)aiInput.focus();
 };
 aiFab.addEventListener('click',()=>toggleAi(aiBox.hidden));
 aiClose?.addEventListener('click',()=>toggleAi(false));
 const renderAiText=(el,text)=>{
  el.textContent='';
  const re=/(\/(?:leave|time|payroll|people|hiring|reports|settings)\/(?:\?[^\s.,)]+|#[a-z-]+)?)/g;
  let last=0,m;
  while((m=re.exec(text))!==null){
   if(m.index>last)el.appendChild(document.createTextNode(text.slice(last,m.index)));
   const a=document.createElement('a');
   a.href=m[1];a.textContent=m[1];
   el.appendChild(a);
   last=re.lastIndex;
  }
  if(last<text.length)el.appendChild(document.createTextNode(text.slice(last)));
 };
 const addMsg=(text,cls)=>{
  const div=document.createElement('div');
  div.className='ai-msg '+cls;
  if(cls==='is-bot')renderAiText(div,text);
  else div.textContent=text;
  aiLog.appendChild(div);
  aiLog.scrollTop=aiLog.scrollHeight;
  return div;
 };
 const sendAi=async text=>{
  addMsg(text,'is-user');
  const wait=addMsg('Thinking…','is-bot');
  const token=aiForm.querySelector('[name=csrfmiddlewaretoken]')?.value||'';
  try{
   const res=await fetch('/ai-chat/',{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':token},body:JSON.stringify({message:text,history:aiHistory})});
   const data=await res.json();
   const reply=data.reply||data.error||'Unable to get a response.';
   renderAiText(wait,reply);
   aiLog.scrollTop=aiLog.scrollHeight;
   if(data.reply){aiHistory.push({role:'user',content:text},{role:'assistant',content:reply})}
  }catch{
   wait.textContent='Network error while contacting Veluno AI.';
  }
 };
 aiBox.querySelectorAll('[data-ai-q]').forEach(b=>b.addEventListener('click',()=>sendAi(b.dataset.aiQ)));
 aiForm.addEventListener('submit',e=>{
  e.preventDefault();
  const text=aiInput.value.trim();
  if(!text)return;
  aiInput.value='';
  sendAi(text);
 });
}
