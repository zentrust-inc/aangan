"""Photo from phone: any phone on the clinic Wi-Fi sends photos of a paper straight to the clinic PC.

Add document on the PC asks for a code; the PC shows it as a QR code. A phone scans it with its ordinary camera,
opens a small page served by this PC, takes photos and sends them; they appear in Add document within a moment.
No app, no sign-in, no internet: the photos never leave the clinic.

The door this opens on the Wi-Fi is a second, separate listener that can do one thing only: take photos for a code
that is open. A code is random, belongs to one Add document panel, and closes when the panel closes or after 10
minutes. This listener never shows or reads anything from the register.
"""
from __future__ import annotations

import json
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import logs

OPEN_MINUTES = 10
MAX_PAGES = 40
MAX_BYTES = 15 * 1024 * 1024
LOCK = threading.Lock()
CODES: dict[str, dict] = {}
_SERVER: dict = {"httpd": None, "port": None}


def lan_ip() -> str | None:
    """This PC's address on the clinic network (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    return None if ip.startswith("127.") or ip.startswith("0.") else ip


def _alive(code: str) -> dict | None:
    c = CODES.get(code)
    if c and (c["closed"] or time.time() > c["expires"]):
        c["closed"] = True
    return c


def open_code(patient_key: str, port_hint: int) -> dict:
    ip = lan_ip()
    if not ip:
        return {"errors": ["This PC is not on a Wi-Fi or network now, so a phone cannot reach it."]}
    port = start(port_hint)
    if not port:
        return {"errors": ["Could not open the door for phone photos on this PC."]}
    code = secrets.token_urlsafe(18)
    with LOCK:
        for k in [k for k, c in CODES.items() if time.time() > c["expires"] + 3600]:
            CODES.pop(k)
        CODES[code] = {"key": patient_key, "expires": time.time() + OPEN_MINUTES * 60, "pages": [], "closed": False}
    url = f"http://{ip}:{port}/snap/{code}"
    return {"code": code, "url": url, "qr": qr_svg(url), "minutes": OPEN_MINUTES}


def received(code: str, since: int) -> dict:
    import base64

    with LOCK:
        c = _alive(code)
        if not c:
            return {"errors": ["not found"]}
        pages = c["pages"][since:]
        return {"pages": [base64.b64encode(p).decode() for p in pages], "open": not c["closed"], "total": len(c["pages"])}


def close(code: str) -> dict:
    with LOCK:
        c = CODES.get(code)
        if c:
            c["closed"] = True
            c["pages"] = []
    return {"ok": True}


def qr_svg(text: str, small: bool = False) -> str:
    """small: fewer squares for a long code shown on a screen (less error correction, still read from the screen)."""
    import io

    import qrcode
    import qrcode.constants
    import qrcode.image.svg

    level = qrcode.constants.ERROR_CORRECT_L if small else qrcode.constants.ERROR_CORRECT_M
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2, error_correction=level)
    buf = io.BytesIO()
    img.save(buf)
    svg = buf.getvalue().decode()
    return svg[svg.index("<svg"):]


def _is_image(b: bytes) -> bool:
    return b.startswith(b"\xff\xd8\xff") or b.startswith(b"\x89PNG\r\n\x1a\n") or (b[:4] == b"RIFF" and b[8:12] == b"WEBP")


class Door(BaseHTTPRequestHandler):
    """Everything the Wi-Fi can reach on this PC: the phone's page for an open code, and sending a photo to it."""

    def log_message(self, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                                    "img-src blob:; connect-src 'self'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _code(self) -> str | None:
        parts = [p for p in self.path.split("?")[0].split("/") if p]
        return parts[1] if len(parts) == 2 and parts[0] == "snap" else None

    def do_GET(self):
        code = self._code()
        with LOCK:
            c = _alive(code) if code else None
            ok = bool(c and not c["closed"])
        if not code:
            return self._send(404, b"not found", "text/plain")
        page = PHONE_PAGE if ok else CLOSED_PAGE
        return self._send(200 if ok else 410, page.encode(), "text/html; charset=utf-8")

    def do_POST(self):
        code = self._code()
        n = int(self.headers.get("Content-Length") or 0)
        if not code or n <= 0 or n > MAX_BYTES:
            return self._send(400, b'{"error":"no"}', "application/json")
        data = self.rfile.read(n)
        with LOCK:
            c = _alive(code)
            if not c or c["closed"]:
                return self._send(410, json.dumps({"error": "This code has closed. Press Photo from phone on the PC again."}).encode(),
                                  "application/json")
            if len(c["pages"]) >= MAX_PAGES:
                return self._send(400, json.dumps({"error": f"At most {MAX_PAGES} photos at a time."}).encode(), "application/json")
            if not _is_image(data):
                return self._send(400, json.dumps({"error": "Only photos can be sent."}).encode(), "application/json")
            c["pages"].append(data)
            total = len(c["pages"])
        return self._send(200, json.dumps({"ok": True, "total": total}).encode(), "application/json")


class PhoneDoor(logs.SafeErrors, ThreadingHTTPServer):
    """A failed request from a phone goes to aangan.log without patient details or the phone's address (D1)."""


def start(port_hint: int) -> int | None:
    """Open the door once (Windows asks the first time whether to allow it on private networks)."""
    with LOCK:
        if _SERVER["httpd"]:
            return _SERVER["port"]
        for port in (port_hint, 0):
            try:
                httpd = PhoneDoor(("0.0.0.0", port), Door)
            except OSError:
                continue
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            _SERVER.update(httpd=httpd, port=httpd.server_address[1])
            return _SERVER["port"]
    return None


CLOSED_PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Aangan</title><body style="font:18px/1.5 system-ui,sans-serif;padding:24px">
<h2>This code has closed</h2><p>On the clinic PC, press <b>Photo from phone</b> again and scan the new code.</p>"""

PHONE_PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Aangan · photos for the clinic PC</title>
<style>
body{font:18px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;padding:20px;background:#f7f4ea;color:#1b2419}
h1{font-size:22px;margin:0 0 4px;color:#1d5a24} .m{color:#6b7280;font-size:15px}
label.b{display:block;text-align:center;padding:18px;margin:14px 0;border-radius:12px;font-weight:600;font-size:20px;cursor:pointer}
.p{background:#1d5a24;color:#fff} .s{border:2px solid #1d5a24;color:#1d5a24;background:#fff}
input{display:none} #list{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
#list img{width:84px;height:108px;object-fit:cover;border-radius:6px;border:1px solid #c3c9cf}
#msg{margin-top:12px;font-weight:600} .err{color:#b4532a}
</style></head><body>
<h1>Photos for the clinic PC</h1>
<div class="m">Each photo goes straight to the Add document panel on the clinic PC, over the clinic Wi-Fi.
Lay the paper flat on a dark table, in good light.</div>
<label class="b p">Take a photo<input id="cam" type="file" accept="image/*" capture="environment"></label>
<label class="b s">Choose from this phone's photos<input id="pick" type="file" accept="image/*" multiple></label>
<div id="msg"></div><div id="list"></div>
<script>
"use strict";
const MAX = 2400, msg = document.getElementById("msg"), list = document.getElementById("list");
let sent = 0, busy = Promise.resolve();
async function shrink(f) {
  const bmp = await createImageBitmap(f), k = Math.min(1, MAX / Math.max(bmp.width, bmp.height));
  const c = document.createElement("canvas"); c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
  c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
  return new Promise((res) => c.toBlob(res, "image/jpeg", 0.88));
}
async function send(f) {
  msg.className = ""; msg.textContent = "Sending…";
  try {
    const b = await shrink(f);
    const r = await fetch(location.pathname, { method: "POST", headers: { "Content-Type": "image/jpeg" }, body: b });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "Not sent.");
    sent++;
    const img = document.createElement("img"); img.src = URL.createObjectURL(b); list.append(img);
    msg.textContent = `Sent: ${sent} photo${sent > 1 ? "s" : ""} ✓  Take the next page, or go back to the PC.`;
  } catch (e) { msg.className = "err"; msg.textContent = e.message === "Failed to fetch" ? "Not sent: is this phone on the clinic Wi-Fi?" : e.message; }
}
for (const id of ["cam", "pick"]) document.getElementById(id).addEventListener("change", (e) => {
  const files = [...e.target.files]; e.target.value = "";
  for (const f of files) busy = busy.then(() => send(f));
});
</script></body></html>"""
