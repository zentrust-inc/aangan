"""Pictures pasted into a workbook (the patient's photo on the Health Data sheet).

.xlsx keeps them as files under xl/media/. .xls (BIFF8) keeps them in the Workbook stream as an Office drawing
"blip store": MSODRAWINGGROUP records continued by CONTINUE records. The record payloads are joined and every
JPEG/PNG blip is cut out by its own length. Nothing is written back to the workbook.
"""
from __future__ import annotations

import io
import struct
import zipfile

JPEG_INST = {0x46A: 17, 0x6E2: 17, 0x46B: 33, 0x6E3: 33}  # header bytes after the record header (UIDs + tag)
PNG_INST = {0x6E0: 17, 0x6E1: 33}


def _xls_images(path: str) -> list[tuple[bytes, str]]:
    from xlrd import compdoc

    with open(path, "rb") as f:
        doc = compdoc.CompDoc(f.read(), logfile=io.StringIO())
    stream = doc.get_named_stream("Workbook") or doc.get_named_stream("Book")
    if not stream:
        return []
    # join MSODRAWINGGROUP (0x00EB) and the CONTINUE (0x003C) records that follow it
    data, pos, in_group = bytearray(), 0, False
    while pos + 4 <= len(stream):
        rtype, rlen = struct.unpack_from("<HH", stream, pos)
        body = stream[pos + 4: pos + 4 + rlen]
        if rtype == 0x00EB:
            data += body
            in_group = True
        elif rtype == 0x003C and in_group:
            data += body
        else:
            in_group = False
        pos += 4 + rlen
    return _blips(bytes(data))


def _blips(data: bytes) -> list[tuple[bytes, str]]:
    out, i = [], 0
    while i + 8 <= len(data):
        verinst, rtype, rlen = struct.unpack_from("<HHI", data, i)
        inst = verinst >> 4
        if rtype in (0xF01D, 0xF01E) and 0 < rlen <= len(data) - i - 8:
            skip = (JPEG_INST if rtype == 0xF01D else PNG_INST).get(inst)
            if skip:
                img = data[i + 8 + skip: i + 8 + rlen]
                if img[:3] == b"\xff\xd8\xff":
                    out.append((img, "jpg"))
                elif img[:8] == b"\x89PNG\r\n\x1a\n":
                    out.append((img, "png"))
                i += 8 + rlen
                continue
        i += 1
    return out


def images(path: str) -> list[tuple[bytes, str]]:
    """Every JPEG/PNG pasted into the workbook, largest first. Errors give an empty list."""
    try:
        if path.lower().endswith(".xlsx"):
            with zipfile.ZipFile(path) as z:
                imgs = []
                for n in z.namelist():
                    low = n.lower()
                    if low.startswith("xl/media/") and low.endswith((".jpg", ".jpeg", ".png")):
                        imgs.append((z.read(n), "png" if low.endswith(".png") else "jpg"))
        else:
            imgs = _xls_images(path)
    except Exception:
        return []
    return sorted(imgs, key=lambda t: -len(t[0]))
