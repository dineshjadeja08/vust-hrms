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
