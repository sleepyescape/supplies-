// Only static assets are cacheable. Invitations, cookies and API data never enter Cache Storage.
const CACHE = "snab-shell-v3";
const SHELL = ["/", "/static/style.css", "/static/app.js", "/static/icon.svg", "/manifest.webmanifest"];
self.addEventListener("install", e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL)).then(()=>self.skipWaiting())));
self.addEventListener("activate", e=>e.waitUntil(caches.keys().then(keys=>Promise.all(
  keys.filter(k=>k==="shell-v1" || (k.startsWith("snab-shell-") && k!==CACHE)).map(k=>caches.delete(k))
)).then(()=>self.clients.claim())));
self.addEventListener("fetch", e=>{
  const u=new URL(e.request.url);
  if(e.request.method!=="GET" || u.origin!==location.origin || u.search ||
     !SHELL.some(path=>new URL(path,self.registration.scope).href===u.href)) return;
  e.respondWith(fetch(e.request).catch(()=>caches.match(e.request)));
});
