/* Aangan on a phone or notebook: what the enrol page, the screens' helper and the service worker share.
 * Storage on this device, the clinic key kept locked with the PIN, and unlocking the synced copy.
 * The same format as register/mirror.py on the clinic PC: "AAN1" + 12-byte nonce + AES-256-GCM, a label bound in.
 */
"use strict";
var AL = (function () {
  const te = new TextEncoder();
  const PBKDF2_ROUNDS = 310000, MAX_TRIES = 10;

  const store = {
    db: null,
    open() {
      if (this.db) return Promise.resolve(this.db);
      return new Promise((res, rej) => {
        const r = indexedDB.open("aangan", 1);
        r.onupgradeneeded = () => r.result.createObjectStore("kv");
        r.onsuccess = () => { this.db = r.result; res(this.db); };
        r.onerror = () => rej(r.error);
      });
    },
    async tx(mode, fn) {
      const db = await this.open();
      return new Promise((res, rej) => {
        const t = db.transaction("kv", mode), r = fn(t.objectStore("kv"));
        t.oncomplete = () => res(r && r.result); t.onerror = () => rej(t.error);
      });
    },
    get(k) { return this.tx("readonly", (s) => s.get(k)); },
    put(k, v) { return this.tx("readwrite", (s) => s.put(v, k)); },
    del(k) { return this.tx("readwrite", (s) => s.delete(k)); },
    keys() { return this.tx("readonly", (s) => s.getAllKeys()); },
    clear() { return this.tx("readwrite", (s) => s.clear()); },
  };

  function b64urlToBytes(s) {
    s = s.replace(/-/g, "+").replace(/_/g, "/"); s += "=".repeat((4 - s.length % 4) % 4);
    return Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  }
  function base32ToBytes(s) {
    const A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"; let bits = 0, val = 0; const out = [];
    for (const ch of s.toUpperCase().replace(/[^A-Z2-7]/g, "")) {
      val = (val << 5) | A.indexOf(ch); bits += 5;
      if (bits >= 8) { out.push((val >>> (bits - 8)) & 255); bits -= 8; }
    }
    return new Uint8Array(out);
  }
  // the code on the clinic PC ("aangan:1:…"), or the printed recovery key (13 groups of 4)
  function keyFromText(t) {
    t = (t || "").trim();
    const raw = t.startsWith("aangan:1:") ? b64urlToBytes(t.slice(9)) : base32ToBytes(t);
    if (raw.length !== 32) throw new Error("That is not an Aangan key.");
    return raw;
  }
  const rand = (n) => crypto.getRandomValues(new Uint8Array(n));
  const aes = (raw) => crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"]);

  async function unseal(key, buf, label) {
    const b = new Uint8Array(buf);
    if (b[0] !== 65 || b[1] !== 65 || b[2] !== 78 || b[3] !== 49) throw new Error("not an Aangan file");  // "AAN1"
    return crypto.subtle.decrypt({ name: "AES-GCM", iv: b.slice(4, 16), additionalData: te.encode(label) }, key, b.slice(16));
  }
  // the same lock the clinic PC uses, for what this device sends it (the outbox)
  async function seal(key, bytes, label) {
    const iv = rand(12);
    const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: te.encode(label) }, key, bytes));
    const out = new Uint8Array(16 + ct.length);
    out.set([65, 65, 78, 49]); out.set(iv, 4); out.set(ct, 16);
    return out.buffer;
  }
  async function gzip(bytes) {
    return new Response(new Blob([bytes]).stream().pipeThrough(new CompressionStream("gzip"))).arrayBuffer();
  }
  async function gunzip(buf) {
    return new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
  }
  async function openJson(key, sealed, label) {
    return JSON.parse(new TextDecoder().decode(await gunzip(await unseal(key, sealed, label))));
  }
  async function pinKey(pin, salt) {
    const base = await crypto.subtle.importKey("raw", te.encode(pin), "PBKDF2", false, ["deriveKey"]);
    return crypto.subtle.deriveKey({ name: "PBKDF2", salt, iterations: PBKDF2_ROUNDS, hash: "SHA-256" }, base,
      { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
  }
  // the clinic key is kept locked twice: with the PIN, and with a key this browser made and never lets out
  async function keepKey(raw, pin) {
    const device = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
    const salt = rand(16), iv1 = rand(12), iv2 = rand(12);
    const inner = await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv1 }, await pinKey(pin, salt), raw);
    const outer = await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv2 }, device, inner);
    await store.put("wrap", { device, salt, iv1, iv2, outer, tries: 0 });
    const key = await aes(raw);
    raw.fill(0);
    return key;
  }
  async function unlock(pin) {
    const w = await store.get("wrap");
    const inner = await crypto.subtle.decrypt({ name: "AES-GCM", iv: w.iv2 }, w.device, w.outer);
    let raw;
    try {
      raw = new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: w.iv1 }, await pinKey(pin, w.salt), inner));
    } catch (e) {
      w.tries = (w.tries || 0) + 1;
      if (w.tries >= MAX_TRIES) { await store.clear(); throw new Error("Too many wrong PINs: the key was removed from this device. Scan the code on the clinic PC again."); }
      await store.put("wrap", w);
      throw new Error(`Wrong PIN. ${MAX_TRIES - w.tries} tries left before the key is removed from this device.`);
    }
    if (w.tries) { w.tries = 0; await store.put("wrap", w); }
    const key = await aes(raw);
    raw.fill(0);
    return key;
  }
  return { store, keyFromText, seal, gzip, unseal, gunzip, openJson, keepKey, unlock, MAX_TRIES };
})();
if (typeof self !== "undefined") self.AL = AL;
