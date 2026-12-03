// Offline shell: after one visit the app, the forecast pack and the AI runtime work with no signal.
// (The AI model weights are cached separately by WebLLM in the browser's Cache Storage.)
const CACHE = "fsa-v34";
const FILES = ["./", "index.html", "ground.html", "api.js", "rowengine.js", "rules.js", "agent.js", "margin_text.js", "fmt.js", "details.js", "cards.js", "refine.js", "tower.js", "avatars.js", "slider.js", "orders.js", "photo.js", "work_orders_sample.csv", "crew_sample.json", "pack.json", "packs/index.json", "packs/major_corrective_1.json", "packs/major_corrective_2.json", "packs/crane_1.json", "packs/crane_2.json", "packs/site_access_1.json", "packs/site_access_2.json", "packs/blade_delamination_1.json", "packs/blade_delamination_2.json", "packs/blade_replacement_1.json", "packs/blade_replacement_2.json", "packs/inspection_1.json", "packs/inspection_2.json", "manifest.webmanifest", "vendor/web-llm.js",
  "fonts/barlow-latin-400-normal.woff2", "fonts/barlow-latin-600-normal.woff2", "fonts/barlow-condensed-latin-700-normal.woff2", "fonts/JetBrainsMono-Regular.woff2", "fonts/JetBrainsMono-Bold.woff2", "icons/icon-192.png", "icons/icon-512.png"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE && k.startsWith("fsa-")).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || u.pathname.includes("/api/")) return;
  // network first (fresh forecast when there is signal), cache when there is none
  e.respondWith(fetch(e.request).then((r) => { if (r.ok) { const c = r.clone(); caches.open(CACHE).then((x) => x.put(e.request, c)); } return r; })
    .catch(() => caches.match(e.request, { ignoreSearch: true }).then((r) => r || caches.match("index.html"))));
});
