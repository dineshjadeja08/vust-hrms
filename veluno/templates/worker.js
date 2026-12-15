// Network only. Never cache employee data, downloads or authenticated pages.
self.addEventListener('fetch',event=>{
 if(event.request.mode==='navigate' && event.request.method==='GET'){
  event.respondWith(fetch(event.request).catch(()=>new Response('<h1>Veluno is offline</h1><p>Reconnect and reload to view your workspace.</p>',{headers:{'Content-Type':'text/html','Cache-Control':'no-store'}})));
 }
});
