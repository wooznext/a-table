// À table — cache hors ligne (app + recettes + photos)
const V = "atable-v21";
const SHELL = ["./", "index.html", "manifest.webmanifest", "icons/icon-192.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(V).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith("atable-") && k !== V && k !== "atable-img").map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.hostname === "automation.edkwarter.fr") return; // API : toujours réseau
  if (url.origin === location.origin) {
    // réseau d'abord (pour avoir la dernière version), cache si hors ligne
    e.respondWith(fetch(req).then(res => { if (res.ok) { const cp = res.clone(); caches.open(V).then(c => c.put(req, cp)); } return res; })
      .catch(() => caches.match(req).then(r => r || caches.match("index.html"))));
    return;
  }
  if (req.destination === "image") {
    e.respondWith(caches.open("atable-img").then(async c => {
      const hit = await c.match(req); if (hit) return hit;
      try { const res = await fetch(req); if (res.ok || res.type === "opaque") { c.put(req, res.clone()); trim(c); } return res; }
      catch (err) { return Response.error(); }
    }));
  }
});
async function trim(c) { const ks = await c.keys(); if (ks.length > 400) for (const k of ks.slice(0, ks.length - 400)) await c.delete(k); }
