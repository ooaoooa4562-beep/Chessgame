"use strict";
const VoicePacks = (() => {
  const base = "/static/nex/audio/voice/";
  const prefix = (name) => "chess-voice-" + name + "-";
  const indexUrl = (name) => base + name + ".json";
  const cacheName = (pack) => prefix(pack.name) + pack.version;
  const memory = new Map();
  let download;

  async function request(url, timeout, signal) {
    const cancel = new AbortController();
    const abort = () => cancel.abort();
    if (signal?.aborted) throw Error("paused");
    signal?.addEventListener("abort", abort);
    const timer = setTimeout(abort, timeout);
    try {
      const response = await fetch(url, { cache: "no-cache", signal: cancel.signal });
      if (response.status !== 200) throw Error("unavailable");
      return await response.blob();
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", abort);
    }
  }
  async function versions(name) {
    return (await caches.keys()).filter((k) => k.startsWith(prefix(name)));
  }
  async function open(name) {
    const url = indexUrl(name);
    try {
      const body = await request(url, 3000);
      return { ...JSON.parse(await body.text()), name };
    } catch {
      const old = (await versions(name)).reverse();
      // If an update was paused, prefer the previous complete offline version.
      for (const key of old) {
        if (await caches.match(url + "?complete", { cacheName: key })) {
          const ready = await caches.match(url, { cacheName: key });
          if (ready) return await ready.json();
        }
      }
      for (const key of old) {
        const response = await caches.match(url, { cacheName: key });
        if (response) return await response.json();
      }
      throw Error("unavailable");
    }
  }
  async function read(pack, id, signal, saving = false) {
    const [file, size] = pack.files[id],
      url = base + file;
    if (memory.has(url)) return memory.get(url);
    let saved;
    try {
      saved = await caches.match(url, { cacheName: cacheName(pack) });
    } catch {}
    const data = saved ? await saved.blob() : await request(url, saving ? 30000 : 2000, signal);
    let intact = data.size === size;
    if (intact && file.endsWith(".bin") && globalThis.crypto?.subtle) {
      const hash = await crypto.subtle.digest("SHA-256", await data.arrayBuffer());
      const short = [...new Uint8Array(hash).slice(0, 10)]
        .map((v) => v.toString(16).padStart(2, "0"))
        .join("");
      intact = file === "packs/" + short + ".bin";
    }
    if (!intact) {
      if (saved) await (await caches.open(cacheName(pack))).delete(url);
      throw Error("size");
    }
    if (!saving) {
      memory.set(url, data);
      if (memory.size > 5) memory.delete(memory.keys().next().value);
    }
    return data;
  }
  async function clips(pack, texts, signal) {
    if (!pack || !texts.every((x) => Object.hasOwn(pack.clips, x))) return null;
    const result = [];
    for (const text of texts) {
      if (signal?.aborted) throw Error("cancelled");
      const [id, start, len] = pack.clips[text];
      const data = await read(pack, id, signal);
      result.push(data.slice(start, start + len, "audio/mpeg"));
    }
    return result;
  }
  async function status(pack) {
    const names = await versions(pack.name),
      key = cacheName(pack);
    const keys = names.includes(key) ? await (await caches.open(key)).keys() : [];
    const urls = new Set(keys.map((r) => new URL(r.url).pathname));
    let size = 0,
      done = 0;
    const missing = [];
    pack.files.forEach(([file, bytes], id) => {
      size += bytes;
      if (urls.has(base + file)) done += bytes;
      else missing.push(id);
    });
    return { size, done, missing, exists: names.length > 0, old: names.some((k) => k !== key) };
  }
  async function save(pack, progress) {
    if (download) return;
    const controller = (download = new AbortController());
    const signal = controller.signal;
    try {
      const info = await status(pack);
      const space = await navigator.storage?.estimate?.().catch(() => null);
      if (space && space.quota - space.usage < info.size - info.done) throw Error("quota");
      const key = cacheName(pack),
        cache = await caches.open(key);
      await cache.put(indexUrl(pack.name), new Response(JSON.stringify(pack)));
      for (const id of info.missing) {
        if (signal.aborted) return;
        const body = await read(pack, id, signal, true);
        if (signal.aborted) return;
        await cache.put(base + pack.files[id][0], new Response(body));
        progress((info.done += body.size), info.size);
      }
      if (!signal.aborted) await cache.put(indexUrl(pack.name) + "?complete", new Response("1"));
      if (!signal.aborted)
        for (const old of await versions(pack.name)) if (old !== key) await caches.delete(old);
    } catch (e) {
      if (!signal.aborted) throw e;
    } finally {
      download = null;
    }
  }
  async function remove(name) {
    memory.clear();
    for (const key of await versions(name)) await caches.delete(key);
  }
  return { open, clips, status, save, remove, pause: () => download?.abort() };
})();
