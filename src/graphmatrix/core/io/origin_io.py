"""Read OriginLab ``.opj`` / ``.opju`` projects without external libraries.

The reader builds GraphMatrix workbooks and graphs from the data stored in an
Origin project: worksheet columns, their labels and designations, and the
graphs' references to those columns. Legacy ``.opj``/``.ogw``/``.ogg``/``.ogm``
files use the classic record framing; ``.opju``/``.oggu``/``.ogwu``/``.ogmu``
files use the token/LZ4 framing plus FPC-compressed column blobs. The format
details follow the public documentation of the Origin file format (the
exodus-opj specification).
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ..model import (
    ColumnType,
    Graph,
    Layer,
    PlotSpec,
    PlotStyle,
    Workbook,
    Worksheet,
)

#: File extensions that hold an Origin project or Origin window.
ORIGIN_EXTENSIONS = (
    ".opj",
    ".opju",
    ".ogw",
    ".ogwu",
    ".ogg",
    ".oggu",
    ".ogm",
    ".ogmu",
)

_MISSING = -1.23456789e-300
_MAX_EXPANDED = 1 << 26
_LIST_END = b"\x00\x00\x00\x00\x00\n"
_TRAILER_LEN = 24
_NAME_OFF = 0x58
_ROWS_OFF = 0x19
_VALUE_SIZE_OFF = 0x3D
_DTYPE_OFF = 0x16

_DESIGNATIONS = {
    0: ColumnType.Y,
    1: ColumnType.DISREGARD,
    2: ColumnType.YERR,
    3: ColumnType.X,
    4: ColumnType.LABEL,
    5: ColumnType.Z,
    6: ColumnType.XERR,
}

_PLOT_STYLES = {
    200: PlotStyle.LINE,
    201: PlotStyle.SCATTER,
    202: PlotStyle.LINE_SYMBOL,
    203: PlotStyle.BAR,
    204: PlotStyle.AREA,
    213: PlotStyle.BAR,
    214: PlotStyle.AREA,
    215: PlotStyle.BAR,
    231: PlotStyle.ERRORBAR,
    233: PlotStyle.ERRORBAR,
    254: PlotStyle.ERRORBAR,
    105: PlotStyle.HEATMAP,
    220: PlotStyle.HEATMAP,
    226: PlotStyle.CONTOUR,
}

_CP1252_HIGH = (
    "\u20ac\u0081\u201a\u0192\u201e\u2026\u2020\u2021"
    "\u02c6\u2030\u0160\u2039\u0152\u008d\u017d\u008f"
    "\u0090\u2018\u2019\u201c\u201d\u2022\u2013\u2014"
    "\u02dc\u2122\u0161\u203a\u0153\u009d\u017e\u0178"
)


class OriginReadError(ValueError):
    """The file is not a readable Origin project."""


# ---------------------------------------------------------------------------
# Shared byte helpers


def _varint(buf: bytes, pos: int) -> tuple[int, int] | None:
    value = 0
    for i in range(10):
        if pos + i >= len(buf):
            return None
        byte = buf[pos + i]
        part = byte & 0x7F
        if i == 9 and part > 1:
            return None
        value |= part << (7 * i)
        if not byte & 0x80:
            return value, pos + i + 1
    return None


def _tokens(src: bytes) -> bytes:
    out = bytearray()
    pos = 0
    while pos < len(src):
        op = src[pos]
        pos += 1
        if op <= 0x7F:
            if pos + op > len(src) or len(out) + op > _MAX_EXPANDED:
                raise OriginReadError("corrupt token record")
            out += src[pos : pos + op]
            pos += op
        elif op <= 0xBF:
            n = (op & 0x3F) + 3
            if len(out) + n > _MAX_EXPANDED:
                raise OriginReadError("corrupt token record")
            out += b"\0" * n
        else:
            if pos >= len(src):
                raise OriginReadError("corrupt token record")
            byte = src[pos]
            pos += 1
            n = (op & 0x3F) + 3
            if len(out) + n > _MAX_EXPANDED:
                raise OriginReadError("corrupt token record")
            out += bytes([byte]) * n
    return bytes(out)


def _lz4(src: bytes, want: int) -> bytes:
    if want > _MAX_EXPANDED or want > len(src) * 255 + 16:
        raise OriginReadError("corrupt LZ4 block")
    out = bytearray()
    pos = 0

    def length(n: int) -> int:
        nonlocal pos
        if n == 15:
            while True:
                if pos >= len(src):
                    raise OriginReadError("corrupt LZ4 block")
                byte = src[pos]
                pos += 1
                n += byte
                if byte != 255:
                    break
        return n

    while len(out) < want:
        if pos >= len(src):
            raise OriginReadError("corrupt LZ4 block")
        tok = src[pos]
        pos += 1
        lit = length(tok >> 4)
        if len(out) + lit > want or pos + lit > len(src):
            raise OriginReadError("corrupt LZ4 block")
        out += src[pos : pos + lit]
        pos += lit
        if len(out) == want:
            break
        if pos + 2 > len(src):
            raise OriginReadError("corrupt LZ4 block")
        offset = src[pos] | (src[pos + 1] << 8)
        pos += 2
        match = length(tok & 15) + 4
        if offset == 0 or offset > len(out) or len(out) + match > want:
            raise OriginReadError("corrupt LZ4 block")
        for _ in range(match):
            out.append(out[-offset])
    return bytes(out)


def _decode_cp1252(data: bytes) -> str:
    return "".join(
        _CP1252_HIGH[b - 0x80] if 0x80 <= b <= 0x9F else chr(b) for b in data
    )


def _decode_utf8(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def _decode_bytes(data: bytes, *, utf8: bool) -> str:
    return _decode_utf8(data) if utf8 else _decode_cp1252(data)


def _cstr(data: bytes, *, utf8: bool) -> str:
    end = data.find(b"\0")
    if end >= 0:
        data = data[:end]
    return _decode_bytes(data, utf8=utf8)


# ---------------------------------------------------------------------------
# OPJU framing


@dataclass
class _Rec:
    offset: int
    frame: str
    payload: bytes
    end: int


@dataclass
class _DatasetNode:
    header: bytes
    blob: bytes
    extras: list[bytes]


@dataclass
class _CurveNode:
    header: bytes
    data: bytes
    frame: str
    extra: bytes = b""


@dataclass
class _LayerNode:
    header: bytes
    name: bytes
    curves: list[_CurveNode]


@dataclass
class _WindowNode:
    header: bytes
    label: bytes
    layers: list[_LayerNode]


@dataclass
class _ParsedOrigin:
    utf8: bool
    datasets: list[_DatasetNode]
    windows: list[_WindowNode]


class _OpjuWalker:
    def __init__(self, data: bytes, pos: int = 0) -> None:
        self.data = data
        self.pos = pos

    def byte(self) -> int:
        if self.pos >= len(self.data):
            raise OriginReadError("truncated record")
        byte = self.data[self.pos]
        self.pos += 1
        return byte

    def varint(self) -> int:
        result = _varint(self.data, self.pos)
        if result is None:
            raise OriginReadError("truncated varint")
        value, self.pos = result
        return value

    def newline(self) -> None:
        if self.byte() != 10:
            raise OriginReadError("missing record delimiter")

    def classic(self) -> tuple[int, bytes] | None:
        pos = self.pos
        if pos + 5 > len(self.data) or self.data[pos + 4] != 10:
            return None
        size = int.from_bytes(self.data[pos : pos + 4], "little")
        if size == 0:
            return 5, b""
        if size > len(self.data) - pos - 5:
            return None
        if self.data[pos + 5 + size] != 10:
            return None
        return size + 6, self.data[pos + 5 : pos + 5 + size]

    def raw_or_classic(self, allow_classic: bool) -> _Rec:
        offset = self.pos
        if allow_classic:
            found = self.classic()
            if found is not None:
                used, payload = found
                self.pos += used
                return _Rec(offset, "classic", payload, self.pos)
        n = self.varint()
        if n == 0:
            return _Rec(offset, "empty", b"", self.pos)
        if n > len(self.data) - self.pos:
            raise OriginReadError("truncated record payload")
        payload = self.data[self.pos : self.pos + n]
        self.pos += n
        self.newline()
        return _Rec(offset, "raw", payload, self.pos)

    def raw(self) -> _Rec:
        return self.raw_or_classic(True)

    def plain(self) -> _Rec:
        return self.raw_or_classic(False)

    def framed(self) -> _Rec:
        offset = self.pos
        if self.classic() is not None:
            return self.raw()
        first = self.byte()
        if first == 0x80:
            n = self.varint()
            if n > len(self.data) - self.pos:
                raise OriginReadError("truncated token record")
            payload = _tokens(self.data[self.pos : self.pos + n])
            self.pos += n
            return _Rec(offset, "token", payload, self.pos)
        if first == 0x81:
            dlen = self.varint()
            clen = self.varint()
            if clen > len(self.data) - self.pos:
                raise OriginReadError("truncated LZ4 record")
            src = self.data[self.pos : self.pos + clen]
            self.pos += clen
            if dlen == clen:
                return _Rec(offset, "stored", src, self.pos)
            return _Rec(offset, "lz4", _lz4(src, dlen), self.pos)
        self.pos -= 1
        return self.raw()

    def any(self) -> _Rec:
        start = self.pos
        try:
            return self.framed()
        except OriginReadError:
            if start < len(self.data) and self.data[start] in (0x80, 0x81):
                self.pos = start
                return self.raw()
            raise

    def head(self, what: str = "record") -> _Rec:
        rec = self.any()
        if rec.frame != "token":
            raise OriginReadError(f"{what}: expected a token record")
        return rec

    def string(self) -> bytes:
        n = self.varint()
        if n == 0 and (self.pos >= len(self.data) or self.data[self.pos] != 10):
            return b""
        if n > len(self.data) - self.pos:
            raise OriginReadError("truncated string")
        value = self.data[self.pos : self.pos + n]
        self.pos += n
        self.newline()
        return value

    def at_list_end(self) -> bool:
        return self.data[self.pos : self.pos + 6] == _LIST_END

    def list_end(self) -> None:
        if not self.at_list_end():
            raise OriginReadError("missing list end record")
        self.pos += 6

    def raw_end(self, pos: int) -> int | None:
        if pos + 5 <= len(self.data) and self.data[pos + 4] == 10:
            n = int.from_bytes(self.data[pos : pos + 4], "little")
            if n == 0:
                return pos + 5
            if n <= len(self.data) - pos - 5 and self.data[pos + 5 + n] == 10:
                return pos + 6 + n
        result = _varint(self.data, pos)
        if result is None:
            return None
        n, nxt = result
        if n == 0:
            return nxt
        end = nxt + n
        if end < len(self.data) and self.data[end] == 10:
            return end + 1
        return None

    def is_dataset_head(self, pos: int) -> bool:
        if pos >= len(self.data) or self.data[pos] != 0x80:
            return False
        result = _varint(self.data, pos + 1)
        if result is None:
            return False
        n, start = result
        end = start + n
        if end > len(self.data):
            return False
        try:
            header = _tokens(self.data[start:end])
        except OriginReadError:
            return False
        if len(header) < _NAME_OFF + 25:
            return False
        name = header[_NAME_OFF : _NAME_OFF + 25].split(b"\0", 1)[0]
        if not name or not all(32 <= b < 127 for b in name):
            return False
        tail = self.data[end : end + 9]
        if not tail:
            return False
        if tail[0] == 0:
            return True
        return tail[0] == _TRAILER_LEN and tail[1:9] == (24).to_bytes(8, "little")

    def blob_len(self, header: bytes) -> int:
        if len(header) < _ROWS_OFF + 4:
            raise OriginReadError("dataset header too short")
        rows = int.from_bytes(header[_ROWS_OFF : _ROWS_OFF + 4], "little")
        try:
            layout = _layout_of_header(header)
            return _blob_length(self.data[self.pos :], rows, layout)
        except OriginReadError:
            pass
        limit = min(len(self.data), self.pos + 4096)
        best: tuple[int, int] | None = None
        pos = self.pos
        while pos < limit:
            if best is not None and pos >= best[1]:
                break
            q: int | None = pos
            for _ in range(4):
                q = self.raw_end(q) if q is not None else None
                if q is None:
                    break
            if q is not None:
                list_end = self.data[q : q + 8] == b"\x00\x00\x00\x00\x00\n\x00\x80"
                if (self.is_dataset_head(q) or list_end) and (
                    best is None or q <= best[1]
                ):
                    best = (pos, q)
            pos += 1
        if best is None:
            raise OriginReadError("cannot locate dataset value blob end")
        return best[0] - self.pos

    def dataset(self) -> _DatasetNode:
        header = self.head("dataset header")
        data = self.any()
        if data.frame == "raw" and len(data.payload) == _TRAILER_LEN:
            length = int.from_bytes(data.payload[8:16], "little")
            if length == 0x2222222222222222:
                length = self.blob_len(header.payload)
            elif length > len(self.data) - self.pos:
                raise OriginReadError("dataset value blob runs past the file")
        elif data.frame == "empty" and not data.payload:
            length = self.blob_len(header.payload)
        else:
            raise OriginReadError("unexpected dataset value record")
        blob = self.data[self.pos : self.pos + length]
        self.pos += length
        extras = [self.raw().payload for _ in range(4)]
        return _DatasetNode(header.payload, blob, extras)

    def window(self) -> _WindowNode:
        header = self.head("window header")
        label = self.string()
        self.plain()
        self.plain()
        layers: list[_LayerNode] = []
        while not self.at_list_end():
            layers.append(self.layer())
        self.list_end()
        self.plain()
        return _WindowNode(header.payload, label, layers)

    def layer(self) -> _LayerNode:
        header = self.head("layer header")
        name = self.string()
        self.plain()
        self.plain()
        while not self.at_list_end():
            self.annotation()
        self.list_end()
        curves: list[_CurveNode] = []
        while not self.at_list_end():
            curve_header = self.head("curve header")
            self.plain()
            data = self.plain()
            extra = self.plain()
            curves.append(
                _CurveNode(
                    curve_header.payload, data.payload, data.frame, extra.payload
                )
            )
        self.list_end()
        for _ in range(4):
            while not self.at_list_end():
                self.any()
            self.list_end()
        self.any()
        return _LayerNode(header.payload, name, curves)

    def annotation(self) -> None:
        self.head("annotation header")
        self.raw()
        block1 = self.any()
        if block1.frame == "token" and len(block1.payload) in (0x5E, 0x0A):
            raise OriginReadError("grouped annotations are not supported")
        self.any()
        self.raw()
        for _ in range(3 if block1.frame == "empty" else 2):
            self.raw()

    def all(self) -> tuple[list[_DatasetNode], list[_WindowNode]]:
        datasets: list[_DatasetNode] = []
        while not self.at_list_end():
            datasets.append(self.dataset())
        self.list_end()
        if self.any().frame != "empty":
            raise OriginReadError("missing separator before windows")
        windows: list[_WindowNode] = []
        while not self.at_list_end():
            windows.append(self.window())
        self.list_end()
        return datasets, windows


def _read_opju(data: bytes) -> _ParsedOrigin:
    newline = data.find(b"\n")
    if newline < 0:
        raise OriginReadError("not an Origin project (no version line)")
    version = data[:newline]
    if not version.startswith(b"CPYUA") or version.endswith(b"#"):
        raise OriginReadError("not an OPJU project")
    pos = newline + 1
    if pos >= len(data):
        raise OriginReadError("truncated OPJU preamble")
    preamble = data[pos]
    pos += 1 + preamble + 1
    if pos + 16 > len(data) or data[pos : pos + 8] != b"PrvwOPJU":
        raise OriginReadError("no PrvwOPJU block")
    size = int.from_bytes(data[pos + 8 : pos + 16], "little")
    start = pos + 16
    if size == 0 or size > len(data) - start:
        size = len(data) - start
    block = data[start : start + size]
    if len(block) < 10 or block[4] != 10:
        raise OriginReadError("corrupt OPJU global header")
    global_size = int.from_bytes(block[:4], "little")
    p = 5 + global_size
    if p >= len(block) or block[p] != 10:
        raise OriginReadError("corrupt OPJU global header")
    p += 1
    if p + 5 > len(block) or block[p : p + 4] != b"\0\0\0\0" or block[p + 4] != 10:
        raise OriginReadError("corrupt OPJU global header")
    walker = _OpjuWalker(block, p + 5)
    datasets, windows = walker.all()
    return _ParsedOrigin(True, datasets, windows)


# ---------------------------------------------------------------------------
# Legacy OPJ record framing


def _opj_size(data: bytes, pos: int) -> tuple[int, int]:
    if pos + 5 > len(data):
        raise OriginReadError("truncated OPJ record")
    if data[pos + 4] != 10:
        raise OriginReadError("bad OPJ record delimiter")
    return int.from_bytes(data[pos : pos + 4], "little"), pos + 5


def _opj_body(data: bytes, pos: int, size: int) -> tuple[bytes, int]:
    if pos + size + 1 > len(data) or data[pos + size] != 10:
        raise OriginReadError("truncated OPJ record payload")
    return data[pos : pos + size], pos + size + 1


class _OpjReader:
    def __init__(self, data: bytes, pos: int) -> None:
        self.data = data
        self.pos = pos

    def record(self) -> bytes:
        size, nxt = _opj_size(self.data, self.pos)
        if size == 0:
            self.pos = nxt
            return b""
        payload, nxt = _opj_body(self.data, nxt, size)
        self.pos = nxt
        return payload

    def item(self) -> bytes | None:
        payload = self.record()
        return payload or None

    def end_mark(self) -> None:
        if self.record():
            raise OriginReadError("expected list end record")

    def count_record(self) -> int:
        size, nxt = _opj_size(self.data, self.pos)
        self.pos = nxt
        return size

    def annotations(self, depth: int = 0) -> None:
        if depth > 64:
            raise OriginReadError("annotation nesting too deep")
        while self.item() is not None:
            block1 = self.record()
            size2, at2 = _opj_size(self.data, self.pos)
            self.pos = at2
            if (len(block1) in (0x5E, 0x0A)) and size2 == 4:
                self.annotations(depth + 1)
            elif size2:
                _, self.pos = _opj_body(self.data, self.pos, size2)
            self.record()

    def records_until_empty(self) -> None:
        while self.item() is not None:
            pass

    def layer(self) -> _LayerNode:
        header = self.record()
        self.annotations()
        curves: list[_CurveNode] = []
        while True:
            curve_header = self.item()
            if curve_header is None:
                break
            data = self.record()
            curves.append(_CurveNode(curve_header, data, "opj"))
        for _ in range(4):
            self.records_until_empty()
        return _LayerNode(header, b"", curves)

    def read(self) -> _ParsedOrigin:
        data = self.data
        newline = data.find(b"\n")
        if newline < 0:
            raise OriginReadError("not an Origin project")
        self.pos = newline + 1
        if not self.record():
            raise OriginReadError("empty global header")
        self.end_mark()
        datasets: list[_DatasetNode] = []
        while True:
            header = self.item()
            if header is None:
                break
            payload = self.record()
            _mask = self.record()
            datasets.append(_DatasetNode(header, payload, []))
        windows: list[_WindowNode] = []
        while True:
            header = self.item()
            if header is None:
                break
            layers: list[_LayerNode] = []
            while True:
                layer_header = self.item()
                if layer_header is None:
                    break
                self.annotations()
                curves: list[_CurveNode] = []
                while True:
                    curve_header = self.item()
                    if curve_header is None:
                        break
                    curve_data = self.record()
                    curves.append(_CurveNode(curve_header, curve_data, "opj"))
                for _ in range(4):
                    self.records_until_empty()
                layers.append(_LayerNode(layer_header, b"", curves))
            label = header[0xC3:]
            if b"\0" in label:
                label = label.split(b"\0", 1)[0]
            windows.append(_WindowNode(header, label, layers))
        return _ParsedOrigin(False, datasets, windows)


def _read_opj(data: bytes) -> _ParsedOrigin:
    newline = data.find(b"\n")
    if newline < 0:
        raise OriginReadError("not an Origin project")
    first = data[:newline]
    if not first.startswith((b"CPYA", b"CPYUA")):
        raise OriginReadError("not an OPJ project")
    if first.startswith(b"CPYUA") and first.endswith(b"#"):
        pass  # a Unicode .opj still uses the classic framing
    return _OpjReader(data, newline + 1).read()


# ---------------------------------------------------------------------------
# Column value decoding


def _layout_of_header(header: bytes) -> tuple[str, int, int]:
    if len(header) <= _VALUE_SIZE_OFF:
        raise OriginReadError("dataset header too short")
    dtype = int.from_bytes(header[_DTYPE_OFF : _DTYPE_OFF + 2], "little")
    size = header[_VALUE_SIZE_OFF]
    if dtype & 0x80:
        raise OriginReadError("computed dataset has no stored values")
    if dtype & 0x100:
        return "items", dtype, size
    if size == 8:
        return "numbers", dtype, size
    if size == 16:
        return "complex", dtype, size
    if size > 16:
        return "texts", dtype, size
    raise OriginReadError(f"unsupported dataset layout 0x{dtype:04x}/{size}")


def _read_value(blob: bytes, pos: int) -> tuple[float, int]:
    if pos >= len(blob):
        raise OriginReadError("truncated value")
    code = blob[pos]
    if code == 0x64:
        return 0.0, pos + 1
    if code == 0x65:
        return _MISSING, pos + 1
    if code >= 17 and (code - 8) % 9 == 0 and code <= 80:
        n = (code - 8) // 9
        top = blob[pos + 1 : pos + 1 + n]
        if len(top) < n:
            raise OriginReadError("truncated value")
        return struct.unpack("<d", bytes(8 - n) + top)[0], pos + 1 + n
    raise OriginReadError(f"unknown value code 0x{code:02x}")


def _read_text(
    blob: bytes, pos: int, string_set: bytes | None = None
) -> tuple[bytes, int]:
    result = _varint(blob, pos)
    if result is None:
        raise OriginReadError("truncated text length")
    size, nxt = result
    if string_set is not None:
        if size == 0:
            return b"", nxt
        offset = size - 1
        if offset >= len(string_set) or (offset > 0 and string_set[offset - 1] != 0):
            raise OriginReadError("bad string-set index")
        end = string_set.find(b"\0", offset)
        if end < 0:
            raise OriginReadError("bad string-set entry")
        return string_set[offset:end], nxt
    if size > len(blob) - nxt:
        raise OriginReadError("truncated text")
    return blob[nxt : nxt + size], nxt + size


_FPC_NBYTES = (0, 1, 2, 3, 5, 6, 7, 8)


def _fpc_decode(
    data: bytes, pos: int, count: int, level: int
) -> tuple[list[float], int]:
    if not 1 <= level <= 24:
        raise OriginReadError("bad FPC level")
    if (count + 1) // 2 > len(data) - pos:
        raise OriginReadError("FPC stream too short")
    mask = (1 << level) - 1
    fcm = [0] * (1 << level) if level <= 16 else {}
    dfcm = [0] * (1 << level) if level <= 16 else {}
    fhash = dhash = last = p = 0
    out: list[float] = []
    p = pos
    while len(out) < count:
        if p >= len(data):
            raise OriginReadError("truncated FPC stream")
        head = data[p]
        p += 1
        for code in (head & 0xF, head >> 4):
            if len(out) == count:
                break
            n = _FPC_NBYTES[code & 7]
            if p + n > len(data):
                raise OriginReadError("truncated FPC residual")
            resid = int.from_bytes(data[p : p + n], "little")
            p += n
            pred = (last + dfcm[dhash]) & 0xFFFFFFFFFFFFFFFF if code & 8 else fcm[fhash]
            value = resid ^ pred
            fcm[fhash] = value
            fhash = ((fhash << 6) ^ (value >> 48)) & mask
            stride = (value - last) & 0xFFFFFFFFFFFFFFFF
            dfcm[dhash] = stride
            dhash = ((dhash << 2) ^ (stride >> 40)) & mask
            last = value
            out.append(struct.unpack("<d", value.to_bytes(8, "little"))[0])
    return out, p


def _decode_opju_blob(
    blob: bytes,
    rows: int,
    layout: tuple[str, int, int],
    string_set: bytes | None,
) -> list[tuple[str, Any]]:
    if not blob:
        raise OriginReadError("empty value blob")
    codec = blob[0]
    if codec == 0x05:
        strings = None
    elif codec == 0x04 and string_set is not None:
        strings = string_set
    else:
        raise OriginReadError(f"unsupported value codec {codec}")
    result = _varint(blob, 1)
    if result is None:
        raise OriginReadError("truncated value blob")
    blob_rows, pos = result
    if blob_rows != rows:
        raise OriginReadError("row count differs from the column header")
    cells: list[tuple[str, Any]] = []

    def add_number(value: float, times: int = 1) -> None:
        cells.extend([("n", value)] * times)

    def add_text(value: bytes, times: int = 1) -> None:
        cells.extend([("t", value)] * times)

    def runs(start: int, count: int, kind: int, per_cell: int = 1) -> int:
        left = count
        pos = start
        while left > 0:
            result = _varint(blob, pos)
            if result is None:
                raise OriginReadError("truncated run")
            code, pos = result
            stored = code % 2 == 1
            amount = code // 2 + 1 if stored else code // 2
            if amount == 0 or amount > left:
                raise OriginReadError("bad run length")
            if kind == 0 and stored and amount >= 2:
                if pos >= len(blob):
                    raise OriginReadError("truncated FPC level")
                level = blob[pos]
                vals, pos = _fpc_decode(blob, pos + 1, amount * per_cell, level)
                if per_cell == 1:
                    for val in vals:
                        add_number(val)
                else:
                    add_number(_MISSING, amount)
            elif kind == 0:
                value = 0.0
                for _ in range(per_cell):
                    value, pos = _read_value(blob, pos)
                add_number(value, amount)
            elif stored:
                for _ in range(amount):
                    text, pos = _read_text(blob, pos, strings)
                    add_text(text)
            else:
                text, pos = _read_text(blob, pos, strings)
                add_text(text, amount)
            left -= amount
        return pos

    kind = layout[0]
    if kind == "items":
        while len(cells) < rows:
            if pos + 2 > len(blob):
                raise OriginReadError("truncated item")
            tag = blob[pos : pos + 2]
            if tag == b"\x00\x00":
                value, pos = _read_value(blob, pos + 2)
                add_number(value)
            elif tag == b"\x01\x00":
                text, pos = _read_text(blob, pos + 2, strings)
                add_text(text)
            elif tag == b"\xff\xff":
                result = _varint(blob, pos + 2)
                if result is None or result[1] >= len(blob):
                    raise OriginReadError("truncated segment")
                count, pos = result
                seg_kind = blob[pos]
                pos += 1
                if count == 0 or count > rows - len(cells) or seg_kind not in (0, 1, 3):
                    raise OriginReadError("bad segment")
                pos = runs(pos, count, 0 if seg_kind == 3 else seg_kind)
            else:
                raise OriginReadError("unknown value item")
        if blob[pos : pos + 2] != b"\xce\xfa":
            raise OriginReadError("missing value blob end marker")
    elif kind == "numbers":
        if rows:
            runs(pos, rows, 0)
    elif kind == "texts":
        for _ in range(rows):
            text, pos = _read_text(blob, pos, strings)
            add_text(text)
    else:
        raise OriginReadError("complex columns are not supported")
    return cells


def _blob_length(blob: bytes, rows: int, layout: tuple[str, int, int]) -> int:
    if not blob:
        raise OriginReadError("empty value blob")
    codec = blob[0]
    if codec == 0x05:
        unresolved = False
    elif codec == 0x04:
        unresolved = True
    else:
        raise OriginReadError(f"unsupported value codec {codec}")
    result = _varint(blob, 1)
    if result is None:
        raise OriginReadError("truncated value blob")
    blob_rows, pos = result
    if blob_rows != rows:
        raise OriginReadError("row count differs")
    kind = layout[0]

    def skip_text(p: int) -> int:
        r = _varint(blob, p)
        if r is None:
            raise OriginReadError("truncated text")
        length, nxt = r
        if unresolved:
            return nxt
        if length > len(blob) - nxt:
            raise OriginReadError("truncated text")
        return nxt + length

    def runs(start: int, count: int, k: int) -> int:
        left = count
        p = start
        while left > 0:
            r = _varint(blob, p)
            if r is None:
                raise OriginReadError("truncated run")
            code, p = r
            stored = code % 2 == 1
            amount = code // 2 + 1 if stored else code // 2
            if amount == 0 or amount > left:
                raise OriginReadError("bad run")
            if k == 0 and stored and amount >= 2:
                level = blob[p]
                _, p = _fpc_decode(blob, p + 1, amount, level)
            elif k == 0:
                _, p = _read_value(blob, p)
            elif stored:
                for _ in range(amount):
                    p = skip_text(p)
            else:
                p = skip_text(p)
            left -= amount
        return p

    count = 0
    if kind == "items":
        while count < rows:
            tag = blob[pos : pos + 2]
            if tag == b"\x00\x00":
                _, pos = _read_value(blob, pos + 2)
                count += 1
            elif tag == b"\x01\x00":
                pos = skip_text(pos + 2)
                count += 1
            elif tag == b"\xff\xff":
                r = _varint(blob, pos + 2)
                if r is None:
                    raise OriginReadError("truncated segment")
                n, pos = r
                if pos >= len(blob):
                    raise OriginReadError("truncated segment")
                seg_kind = blob[pos]
                pos += 1
                pos = runs(pos, n, 0 if seg_kind == 3 else seg_kind)
                count += n
            else:
                raise OriginReadError("unknown value item")
        if blob[pos : pos + 2] != b"\xce\xfa":
            raise OriginReadError("missing end marker")
        return pos + 2
    if kind == "numbers":
        return runs(pos, rows, 0)
    if kind == "texts":
        for _ in range(rows):
            pos = skip_text(pos)
        return pos
    raise OriginReadError("complex columns are not supported")


def _string_set(extras: list[bytes]) -> bytes | None:
    name = b"_MSER_STRINGS_PSET"
    for record in extras:
        at = record.find(name)
        if at < 0:
            continue
        at += len(name)
        if record[at : at + 2] != b"\x05\x01":
            continue
        result = _varint(record, at + 2)
        if result is None:
            continue
        count, q = result
        head = record[q : q + 5]
        if len(head) < 5 or head[0] != 0:
            continue
        size = int.from_bytes(head[1:5], "little")
        count -= 4
        src = record[q + 5 : q + 5 + count]
        try:
            out = _lz4(src, size)
        except OriginReadError:
            continue
        length = int.from_bytes(out[16:20], "little")
        strings = out[24 : 24 + length]
        if strings is None:
            continue
        return strings
    return None


def _finish_cells(cells: list[tuple[str, Any]], *, utf8: bool) -> np.ndarray:
    if not cells:
        return np.array([], dtype=float)
    texts = [value for kind, value in cells if kind == "t"]
    if texts and all(not value for value in texts):
        values = []
        for kind, value in cells:
            if kind == "n":
                values.append(np.nan if value == _MISSING else float(value))
            else:
                values.append(np.nan)
        return np.asarray(values, dtype=float)
    if all(kind == "t" for kind, _ in cells):
        return np.asarray(
            [_decode_bytes(value, utf8=utf8) for _, value in cells], dtype=object
        )
    values = []
    for kind, value in cells:
        if kind == "n":
            values.append(np.nan if value == _MISSING else float(value))
        else:
            values.append(np.nan)
    return np.asarray(values, dtype=float)


def _decode_opj_data(header: bytes, data: bytes, *, text_numeric: bool) -> np.ndarray:
    if len(header) < _VALUE_SIZE_OFF + 1:
        raise OriginReadError("dataset header too short")
    dtype = int.from_bytes(header[_DTYPE_OFF : _DTYPE_OFF + 2], "little")
    dtype_u = header[0x3F] if len(header) > 0x3F else 0
    size = header[_VALUE_SIZE_OFF] or 8
    if len(data) % size:
        raise OriginReadError("column data length is not a multiple of value size")
    rows = len(data) // size
    if size == 8:
        values = np.frombuffer(data, dtype="<f8").astype(float, copy=True)
        values[values == _MISSING] = np.nan
        return values
    text = (dtype & 0x820) == 0x020
    if size < 8 and not text:
        unsigned = dtype_u == 8
        formats = {
            (0x6001, 8): "<f8",
            (0x6003, 4): "<f4",
            (0x6801, 4): "<I" if unsigned else "<i",
            (0x6803, 2): "<H" if unsigned else "<h",
            (0x6821, 1): "<B" if unsigned else "<b",
        }
        fmt = formats.get((dtype, size))
        if fmt is None:
            raise OriginReadError(f"unsupported matrix data type 0x{dtype:04x}")
        return np.frombuffer(data, dtype=fmt).astype(float)
    if dtype & 0x100:
        if size < 10:
            raise OriginReadError("text/numeric cell width too small")
        cells: list[tuple[str, Any]] = []
        for i in range(rows):
            chunk = data[i * size : (i + 1) * size]
            if chunk[0] == 1:
                end = chunk.find(b"\0", 2)
                text_bytes = chunk[2 : end if end >= 0 else len(chunk)]
                cells.append(("t", text_bytes))
            else:
                cells.append(("n", struct.unpack("<d", chunk[2:10])[0]))
        if not text_numeric and all(kind == "t" for kind, _ in cells):
            return np.asarray([_decode_cp1252(v) for _, v in cells], dtype=object)
        return _finish_cells(cells, utf8=False)
    cells = []
    for i in range(rows):
        chunk = data[i * size : (i + 1) * size]
        end = chunk.find(b"\0")
        cells.append(("t", chunk[: end if end >= 0 else len(chunk)]))
    return _finish_cells(cells, utf8=False)


def _decode_dataset(dataset: _DatasetNode, parsed: _ParsedOrigin) -> np.ndarray | None:
    header = dataset.header
    if parsed.utf8:
        try:
            layout = _layout_of_header(header)
            rows = int.from_bytes(header[_ROWS_OFF : _ROWS_OFF + 4], "little")
            string_set = (
                _string_set(dataset.extras) if dataset.blob[:1] == b"\x04" else None
            )
            cells = _decode_opju_blob(dataset.blob, rows, layout, string_set)
            return _finish_cells(cells, utf8=True)
        except (OriginReadError, IndexError, struct.error):
            return None
    try:
        return _decode_opj_data(header, dataset.blob, text_numeric=False)
    except (OriginReadError, IndexError, struct.error):
        return None


# ---------------------------------------------------------------------------
# Model construction


def _u16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 2], "little")


def _dataset_name(header: bytes, *, utf8: bool) -> str:
    return _cstr(header[_NAME_OFF : _NAME_OFF + 25], utf8=utf8)


def _column_label(data: bytes, *, utf8: bool) -> tuple[str, str, str]:
    sigil = data.find(b"@${")
    nul = data.find(b"\0")
    cut = min(sigil if sigil >= 0 else len(data), nul if nul >= 0 else len(data))
    block = data[:cut]
    parts = block.split(b"\n", 2)
    values = []
    for part in parts:
        if part.endswith(b"\r"):
            part = part[:-1]
        values.append(_decode_bytes(part, utf8=utf8))
    while len(values) < 3:
        values.append("")
    return values[0], values[1], values[2]


def _opju_column_label(data: bytes, frame: str, *, utf8: bool) -> tuple[str, str, str]:
    if frame == "empty":
        return "", "", ""
    try:
        payload = _tokens(data)
    except OriginReadError:
        payload = data
    return _column_label(payload, utf8=utf8)


def _labels_from_extras(extras: list[bytes]) -> tuple[str, str, str]:
    marker = b"\x0bSYSTEM\x03\x00\x8e\x02\x01"
    for record in extras:
        at = record.find(marker)
        if at < 0:
            continue
        pos = at + len(marker)
        long_name = units = comments = ""
        while True:
            result = _varint(record, pos)
            if result is None:
                break
            tag, pos = result
            if tag == 0 or pos >= len(record):
                break
            kind = record[pos]
            pos += 1
            if kind == 3:
                r = _varint(record, pos)
                if r is None:
                    break
                length, pos = r
                text = _decode_utf8(record[pos : pos + length])
                pos += length
                if tag == 0x126:
                    long_name = text
                elif tag == 0x128:
                    units = text
                elif tag == 0x12A:
                    comments = text
            elif kind == 6:
                r = _varint(record, pos)
                if r is None:
                    break
                count, pos = r
                for _ in range(count):
                    r = _varint(record, pos)
                    if r is None:
                        break
                    length, pos = r
                    pos += length
            else:
                break
        if long_name or units or comments:
            return long_name, units, comments
    return "", "", ""


def _origin_column(
    *,
    name: str,
    long_name: str,
    units: str,
    comments: str,
    designation: int,
    values: np.ndarray | None,
    fallback_index: int = 0,
) -> tuple[str, ColumnType, np.ndarray, str, str]:
    column_name = long_name.strip() or name.strip() or f"C{fallback_index + 1}"
    col_type = _DESIGNATIONS.get(designation, ColumnType.Y)
    if values is None:
        values = np.array([], dtype=float)
    if values.dtype.kind in "OUS":
        col_type = ColumnType.TEXT
    return column_name, col_type, values, units, comments


def _build_workbooks_and_graphs(
    parsed: _ParsedOrigin,
) -> tuple[list[Workbook], list[Graph]]:
    utf8 = parsed.utf8
    decoded: list[np.ndarray | None] = [
        _decode_dataset(dataset, parsed) for dataset in parsed.datasets
    ]
    dataset_names = [_dataset_name(d.header, utf8=utf8) for d in parsed.datasets]
    books = {name.rsplit("_", 1)[0].lower() for name in dataset_names if "_" in name}
    window_names = [_cstr(window.header[2:27], utf8=utf8) for window in parsed.windows]
    used_datasets: dict[int, str] = {}
    workbooks: list[Workbook] = []
    column_sources: dict[int, tuple[str, str, str]] = {}

    for window, window_name in zip(parsed.windows, window_names, strict=False):
        if window_name.lower() not in books:
            continue
        book = Workbook(window_name)
        sheets: list[tuple[int, Worksheet]] = []
        for pos, layer in enumerate(window.layers):
            sheet_index = layer.header[0x12D] if len(layer.header) > 0x12D else pos
            sheet_name = (
                _cstr(layer.name, utf8=utf8)
                if layer.name
                else _cstr(layer.header[0xD2:0xF2], utf8=utf8)
            )[:31]
            sheet = Worksheet(sheet_name or f"Sheet{pos + 1}")
            for curve in layer.curves:
                if len(curve.header) < 6:
                    continue
                dataset_id = _u16(curve.header, 4) - 1
                if not 0 <= dataset_id < len(parsed.datasets):
                    continue
                dataset = parsed.datasets[dataset_id]
                info = _dataset_name(dataset.header, utf8=utf8)
                book_part = info.rsplit("_", 1)[0].lower() if "_" in info else ""
                if book_part != window_name.lower():
                    continue
                values = decoded[dataset_id]
                if values is None:
                    continue
                name = _cstr(curve.header[0x12:0x1E], utf8=utf8)
                if "_" in info:
                    full = info.rsplit("_", 1)[1].split("@", 1)[0]
                    if (
                        len(name) == 11
                        and len(full) > len(name)
                        and full.startswith(name)
                    ):
                        name = full
                if not name:
                    name = info.rsplit("_", 1)[-1]
                if utf8:
                    long_name, units, comments = _opju_column_label(
                        curve.data, curve.frame, utf8=True
                    )
                else:
                    long_name, units, comments = _column_label(curve.data, utf8=False)
                designation = curve.header[0x11] if len(curve.header) > 0x11 else 0
                col_name, col_type, col_values, units, comments = _origin_column(
                    name=name,
                    long_name=long_name,
                    units=units,
                    comments=comments,
                    designation=designation,
                    values=values,
                    fallback_index=len(sheet.columns),
                )
                col_name = sheet.unique_column_name(col_name)
                sheet.add_column(
                    col_name,
                    col_type,
                    col_values,
                    units=units,
                    comment=comments,
                )
                used_datasets[dataset_id] = col_name
                column_sources[dataset_id] = (book.name, sheet.name, col_name)
            sheets.append((sheet_index, sheet))
        sheets.sort(key=lambda item: item[0])
        for _, sheet in sheets:
            book.add_sheet(sheet)
        workbooks.append(book)

    by_name = {book.name.lower(): book for book in workbooks}
    # Loose datasets (no worksheet window) carry no designation; recover X
    # columns from the graph curves that reference them.
    x_datasets = {
        x_id
        for window, window_name in zip(parsed.windows, window_names, strict=False)
        if window_name.lower() not in books
        for layer in window.layers
        for curve in layer.curves
        if len(curve.header) > 0x24
        for x_id in (_u16(curve.header, 0x23) - 1,)
        if 0 <= x_id < len(parsed.datasets)
    }
    for dataset_id, dataset in enumerate(parsed.datasets):
        if dataset_id in used_datasets:
            continue
        name = dataset_names[dataset_id]
        values = decoded[dataset_id]
        if "_" not in name or values is None:
            continue
        book_name, column_part = name.rsplit("_", 1)
        sheet_no = 0
        if "@" in column_part:
            column_part, _, suffix = column_part.partition("@")
            if suffix.isdigit() and int(suffix) >= 1:
                sheet_no = int(suffix) - 1
        book = by_name.get(book_name.lower())
        if book is None:
            book = Workbook(book_name)
            workbooks.append(book)
            by_name[book_name.lower()] = book
        while len(book.sheets) <= sheet_no:
            book.add_sheet(Worksheet(f"Sheet{len(book.sheets) + 1}"))
        sheet = book.sheets[sheet_no]
        if utf8:
            long_name, units, comments = _labels_from_extras(dataset.extras)
        else:
            long_name = units = comments = ""
        col_name, col_type, col_values, units, comments = _origin_column(
            name=column_part,
            long_name=long_name,
            units=units,
            comments=comments,
            designation=3 if dataset_id in x_datasets else 0,
            values=values,
            fallback_index=len(sheet.columns),
        )
        col_name = sheet.unique_column_name(col_name)
        sheet.add_column(col_name, col_type, col_values, units=units, comment=comments)
        used_datasets[dataset_id] = col_name
        column_sources[dataset_id] = (book.name, sheet.name, col_name)

    graphs: list[Graph] = []
    for window, window_name in zip(parsed.windows, window_names, strict=False):
        if window_name.lower() in books:
            continue
        label = _cstr(window.label, utf8=utf8)
        title = label.split("\r\n", 1)[0].strip()
        graph = Graph(window_name or "Graph", title)
        layers: list[Layer] = []
        for layer_index, layer_node in enumerate(window.layers):
            layer = Layer(f"Layer {layer_index + 1}")
            plots: list[PlotSpec] = []
            for curve in layer_node.curves:
                if len(curve.header) < 0x4D:
                    continue
                if len(curve.header) > 0x26 and not (curve.header[0x26] & 0x40):
                    continue
                y_dataset = _u16(curve.header, 4) - 1
                x_dataset = _u16(curve.header, 0x23) - 1
                curve_type = curve.header[0x4C]
                style = _PLOT_STYLES.get(curve_type)
                if style is None or y_dataset not in column_sources:
                    continue
                book_name, sheet_name, y_col = column_sources[y_dataset]
                source = f"{book_name}/{sheet_name}"
                if x_dataset in column_sources:
                    x_book, x_sheet, x_col = column_sources[x_dataset]
                    if x_book == book_name and x_sheet == sheet_name:
                        source_x = x_col
                    else:
                        source_x = ""
                else:
                    source_x = ""
                if not source_x:
                    sheet = next(
                        (
                            s
                            for b in workbooks
                            if b.name == book_name
                            for s in b.sheets
                            if s.name == sheet_name
                        ),
                        None,
                    )
                    if sheet is not None:
                        x_col_obj = next(
                            (
                                c
                                for c in sheet.columns
                                if c.col_type == ColumnType.X and c.name != y_col
                            ),
                            None,
                        )
                        if x_col_obj is None:
                            x_col_obj = next(
                                (c for c in sheet.columns if c.name != y_col), None
                            )
                        source_x = x_col_obj.name if x_col_obj is not None else ""
                if not source_x:
                    continue
                sheet = next(
                    (
                        s
                        for b in workbooks
                        if b.name == book_name
                        for s in b.sheets
                        if s.name == sheet_name
                    ),
                    None,
                )
                y_col_obj = sheet.column(y_col) if sheet is not None else None
                legend = y_col_obj.name if y_col_obj is not None else y_col
                spec = PlotSpec(
                    source=source,
                    x=source_x,
                    y=y_col,
                    style=style,
                    legend=legend,
                    line_width=(
                        max(0.5, min(20.0, _u16(curve.header, 0x15) / 500.0))
                        if len(curve.header) > 0x17 and _u16(curve.header, 0x15)
                        else 2.0
                    ),
                )
                if curve_type in (231, 233, 254):
                    yerr = next(
                        (
                            c.name
                            for c in (sheet.columns if sheet else [])
                            if c.col_type == ColumnType.YERR
                        ),
                        None,
                    )
                    if yerr:
                        spec.yerr = yerr
                plots.append(spec)
            layer.plots = plots
            layers.append(layer)
        if layers:
            graph.layers = layers
        if len(layers) > 1:
            graph.graph_type = "stack"
            graph.sync_layout()
        graphs.append(graph)

    if not graphs and workbooks:
        graph = _auto_graph(workbooks)
        if graph is not None:
            graphs.append(graph)
    return workbooks, graphs


def _auto_graph(workbooks: list[Workbook]) -> Graph | None:
    for book in workbooks:
        for sheet in book.sheets:
            x_col = next((c for c in sheet.columns if c.col_type == ColumnType.X), None)
            y_col = next(
                (
                    c
                    for c in sheet.columns
                    if c.col_type == ColumnType.Y and c is not x_col
                ),
                None,
            )
            if x_col is None or y_col is None:
                continue
            graph = Graph("Graph1")
            graph.layers[0].add_plot(
                PlotSpec(
                    source=f"{book.name}/{sheet.name}",
                    x=x_col.name,
                    y=y_col.name,
                    style=PlotStyle.LINE,
                    legend=y_col.name,
                )
            )
            return graph
    return None


@dataclass
class OriginImport:
    """Everything read from an Origin file."""

    workbooks: list[Workbook] = field(default_factory=list)
    graphs: list[Graph] = field(default_factory=list)


def read_origin(path: str | Path) -> OriginImport:
    """Read an Origin project or window file into workbooks and graphs."""
    path = Path(path)
    data = path.read_bytes()
    newline = data.find(b"\n")
    if newline < 0:
        raise OriginReadError(f"{path.name} is not an Origin file")
    first = data[:newline]
    try:
        if first.startswith(b"CPYUA") and not first.endswith(b"#"):
            parsed = _read_opju(data)
        elif first.startswith((b"CPYA", b"CPYUA")):
            parsed = _read_opj(data)
        else:
            raise OriginReadError(
                f"{path.name} is not an Origin project (unknown header)"
            )
    except OriginReadError:
        raise
    except (IndexError, struct.error, ValueError) as exc:
        raise OriginReadError(f"{path.name}: corrupt Origin file ({exc})") from exc
    workbooks, graphs = _build_workbooks_and_graphs(parsed)
    if not workbooks and not graphs:
        raise OriginReadError(f"{path.name} contains no readable Origin data")
    return OriginImport(workbooks=workbooks, graphs=graphs)


def read_workbook(path: str | Path) -> Workbook:
    """Return a single Workbook containing every sheet of the Origin file.

    Multiple Origin workbooks are flattened into one GraphMatrix workbook with
    unique sheet names; ``read_origin`` keeps the workbook boundaries and the
    graphs.
    """
    result = read_origin(path)
    book = Workbook(Path(path).stem)
    used: set[str] = set()
    for source in result.workbooks:
        for sheet in source.sheets:
            name = sheet.name
            if name in used and len(result.workbooks) > 1:
                name = f"{source.name} - {sheet.name}"
            suffix = 1
            base = name
            while name in used:
                suffix += 1
                name = f"{base} {suffix}"
            used.add(name)
            sheet.name = name
            book.add_sheet(sheet)
    if not book.sheets:
        book.add_sheet(Worksheet("Sheet1"))
    return book


def _unique_name(base: str, existing: set[str]) -> str:
    name = base or "Imported"
    if name not in existing:
        return name
    index = 1
    while f"{name}{index}" in existing:
        index += 1
    return f"{name}{index}"


def origin_import_commands(
    project: Any,
    path: str | Path,
    *,
    book_name: str | None = None,
    taken: set[str] | None = None,
) -> tuple[list[Any], list[Workbook], list[Graph]]:
    """Read an Origin file and return undoable commands adding its content."""
    from ..commands import AddGraphCommand, AddWorkbookCommand

    result = read_origin(path)
    existing = (
        set(taken)
        if taken is not None
        else {b.name for b in project.workbooks} | {g.name for g in project.graphs}
    )
    commands: list[Any] = []
    renamed: dict[str, str] = {}
    for index, book in enumerate(result.workbooks):
        old_name = book.name
        if index == 0 and book_name:
            book.name = book_name
        book.name = _unique_name(book.name, existing)
        existing.add(book.name)
        if book.name != old_name:
            renamed[old_name] = book.name
        commands.append(AddWorkbookCommand(project, book))
    for graph in result.graphs:
        if renamed:
            for layer in graph.layers:
                for spec in layer.plots:
                    if "/" in spec.source:
                        source_book, sheet_name = spec.source.split("/", 1)
                        if source_book in renamed:
                            spec.source = f"{renamed[source_book]}/{sheet_name}"
        graph.name = _unique_name(graph.name, existing)
        existing.add(graph.name)
        commands.append(AddGraphCommand(project, graph))
    if taken is not None:
        taken.clear()
        taken.update(existing)
    return commands, result.workbooks, result.graphs


def import_origin_into(
    project: Any, commands: Any, path: str | Path, *, book_name: str | None = None
) -> tuple[list[Workbook], list[Graph]]:
    """Read an Origin file and add its workbooks and graphs to a project."""
    built, books, graphs = origin_import_commands(project, path, book_name=book_name)
    for command in built:
        if commands is not None:
            commands.push(command)
        else:
            command.execute()
    return books, graphs


__all__ = [
    "ORIGIN_EXTENSIONS",
    "OriginImport",
    "OriginReadError",
    "import_origin_into",
    "origin_import_commands",
    "read_origin",
    "read_workbook",
]


# ---------------------------------------------------------------------------
# OPJ / OPJU writers


class OriginWriteError(ValueError):
    """The project could not be represented in an Origin archive."""


_ORIGIN_STYLE_CODES: dict[PlotStyle, int] = {}
for _code, _style in _PLOT_STYLES.items():
    _ORIGIN_STYLE_CODES.setdefault(_style, _code)


_OPJ_EMPTY = struct.pack("<I", 0) + b"\n"


def _opj_record(payload: bytes) -> bytes:
    if not payload:
        return _OPJ_EMPTY
    return struct.pack("<I", len(payload)) + b"\n" + payload + b"\n"


def _fixed_name(text: str, width: int, *, utf8: bool = False) -> bytes:
    raw = text.encode("utf-8" if utf8 else "cp1252", errors="replace")
    return raw[:width].ljust(width, b"\0")


def _ensure_text_width(text: str) -> int:
    raw = text.encode("cp1252", errors="replace")
    return max(16, min(255, len(raw) + 1))


def _origin_dataset_header(
    name: str, rows: int, *, values: np.ndarray
) -> tuple[bytes, bytes]:
    is_text = values.dtype.kind in "OUS"
    header = bytearray(0x80)
    header[_DTYPE_OFF : _DTYPE_OFF + 2] = struct.pack(
        "<H", 0x020 if is_text else 0x6001
    )
    header[_ROWS_OFF : _ROWS_OFF + 4] = struct.pack("<I", max(0, rows))
    if is_text:
        values_list = [str(v) if v is not None else "" for v in values.tolist()]
        width = max([_ensure_text_width(v) for v in values_list] or [16])
        header[_VALUE_SIZE_OFF] = width
        blob = b"".join(
            v.encode("cp1252", errors="replace")[: width - 1].ljust(width, b"\0")
            for v in values_list
        )
    else:
        header[_VALUE_SIZE_OFF] = 8
        arr = np.asarray(values, dtype="<f8")
        header[_ROWS_OFF : _ROWS_OFF + 4] = struct.pack("<I", arr.size)
        arr = np.where(np.isfinite(arr), arr, _MISSING)
        blob = arr.astype("<f8", copy=False).tobytes()
    header[_NAME_OFF : _NAME_OFF + 25] = _fixed_name(name, 25)
    return bytes(header), blob


def _origin_curve_data(column: Any) -> bytes:
    lines = [
        str(getattr(column, "name", "") or ""),
        str(getattr(column, "units", "") or ""),
        str(getattr(column, "comment", "") or ""),
    ]
    return "\n".join(lines).encode("cp1252", errors="replace")


def _designation_of(col_type: ColumnType) -> int:
    return {
        ColumnType.Y: 0,
        ColumnType.DISREGARD: 1,
        ColumnType.YERR: 2,
        ColumnType.X: 3,
        ColumnType.LABEL: 4,
        ColumnType.Z: 5,
        ColumnType.XERR: 6,
        ColumnType.TEXT: 0,
        ColumnType.DATE: 0,
        ColumnType.GROUP: 0,
    }.get(col_type, 0)


def _book_sheet_columns(project: Any) -> list[tuple[Any, Any, Any]]:
    out: list[tuple[Any, Any, Any]] = []
    for book in getattr(project, "workbooks", []):
        for sheet in getattr(book, "sheets", []):
            for column in getattr(sheet, "columns", []):
                out.append((book, sheet, column))
    return out


def _opj_bytes(project: Any) -> bytes:
    """Serialize a project as a classic Origin ``.opj`` archive."""
    workbooks = list(getattr(project, "workbooks", []) or [])
    graphs = list(getattr(project, "graphs", []) or [])
    parts: list[bytes] = []
    parts.append(b"CPYA1.0\n")
    # Global header record followed by list-end marker.
    parts.append(_opj_record(b"GraphMatrix Origin export"))
    parts.append(_OPJ_EMPTY)

    # Dataset table. Each column becomes one dataset plus mask record.
    dataset_ids: dict[int, int] = {}
    for dataset_index, (book, _sheet, column) in enumerate(
        _book_sheet_columns(project)
    ):
        data = np.asarray(column.data)
        if data.dtype.kind in "OUS":
            values = data.astype(object)
        else:
            values = data.astype(float, copy=False)
        name = f"{book.name}_{column.name}"
        header, blob = _origin_dataset_header(name, len(values), values=values)
        parts.append(_opj_record(header))
        parts.append(_opj_record(blob))
        parts.append(_OPJ_EMPTY)  # mask
        dataset_ids[id(column)] = dataset_index
    parts.append(_OPJ_EMPTY)  # end datasets

    # Workbook windows (one window per workbook, one layer per sheet).
    for book in workbooks:
        if not getattr(book, "sheets", []):
            continue
        window_header = bytearray(0x140)
        window_header[2:27] = _fixed_name(book.name, 25)
        parts.append(_opj_record(bytes(window_header)))
        for sheet_index, sheet in enumerate(book.sheets):
            layer_header = bytearray(0x140)
            layer_header[0xD2:0xF2] = _fixed_name(sheet.name, 32)
            if len(layer_header) > 0x12D:
                layer_header[0x12D] = sheet_index % 256
            parts.append(_opj_record(bytes(layer_header)))
            parts.append(_OPJ_EMPTY)  # end annotations
            for column in sheet.columns:
                curve_header = bytearray(0x40)
                ds = dataset_ids.get(id(column), 0)
                curve_header[4:6] = struct.pack("<H", ds + 1)
                curve_header[0x11] = _designation_of(column.col_type) & 0xFF
                name = str(column.name or f"C{sheet.columns.index(column) + 1}")
                if len(name) >= 11:
                    curve_header[0x12:0x1E] = _fixed_name(name[:11], 12)
                else:
                    curve_header[0x12:0x1E] = _fixed_name(name, 12)
                parts.append(_opj_record(bytes(curve_header)))
                parts.append(_opj_record(_origin_curve_data(column)))
            parts.append(_OPJ_EMPTY)  # end curves
            for _ in range(4):
                parts.append(_OPJ_EMPTY)
        parts.append(_OPJ_EMPTY)  # end layers
    # Graph windows follow workbook windows in the same window list.
    sources: dict[tuple[str, str, str], int] = {}
    for book, sheet, column in _book_sheet_columns(project):
        sources[(book.name, sheet.name, str(column.name))] = dataset_ids[id(column)]
    for graph in graphs:
        if graph.name and any(
            book.name.lower() == graph.name.lower() for book in workbooks
        ):
            # Workbook window names must not collide with graph windows.
            graph_name = _unique_name(graph.name, {b.name for b in workbooks})
        else:
            graph_name = graph.name or "Graph1"
        window_header = bytearray(0x140)
        window_header[2:27] = _fixed_name(graph_name, 25)
        label = str(getattr(graph, "title", "") or graph.name or "Graph")
        encoded_label = label.encode("cp1252", errors="replace")
        window_header[
            0xC3 : 0xC3 + min(len(encoded_label), len(window_header) - 0xC3)
        ] = encoded_label[: len(window_header) - 0xC3]
        parts.append(_opj_record(bytes(window_header)))
        layers = list(getattr(graph, "layers", []) or [])
        if not layers:
            layers = []
        for layer in layers:
            layer_header = bytearray(0x140)
            parts.append(_opj_record(bytes(layer_header)))
            parts.append(_OPJ_EMPTY)  # annotations
            for plot in getattr(layer, "plots", []):
                source = str(getattr(plot, "source", ""))
                if "/" not in source:
                    continue
                book_name, sheet_name = source.split("/", 1)
                y_ds = sources.get((book_name, sheet_name, str(plot.y)))
                x_ds = sources.get((book_name, sheet_name, str(plot.x)))
                if y_ds is None or x_ds is None:
                    continue
                style = getattr(plot, "style", PlotStyle.LINE)
                if isinstance(style, str):
                    try:
                        style = PlotStyle(style)
                    except ValueError:
                        style = PlotStyle.LINE
                code = _ORIGIN_STYLE_CODES.get(style, 200)
                curve_header = bytearray(0x50)
                curve_header[4:6] = struct.pack("<H", y_ds + 1)
                curve_header[0x15:0x17] = struct.pack(
                    "<H",
                    max(
                        0,
                        min(
                            65535,
                            round(float(getattr(plot, "line_width", 2.0) or 2.0) * 500),
                        ),
                    ),
                )
                curve_header[0x23:0x25] = struct.pack("<H", x_ds + 1)
                curve_header[0x26] = 0x40
                curve_header[0x4C] = code & 0xFF
                parts.append(_opj_record(bytes(curve_header)))
                parts.append(_opj_record(b""))
            parts.append(_OPJ_EMPTY)  # end curves
            for _ in range(4):
                parts.append(_OPJ_EMPTY)
        parts.append(_OPJ_EMPTY)  # end layers
    parts.append(_OPJ_EMPTY)  # end windows
    return b"".join(parts)


def _opju_varint(value: int) -> bytes:
    out = bytearray()
    n = int(value)
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            break
    return bytes(out)


def _opju_tokens(payload: bytes) -> bytes:
    """Encode bytes as literal token runs (valid, uncompressed)."""
    out = bytearray()
    pos = 0
    while pos < len(payload):
        chunk = payload[pos : pos + 0x7F]
        out.append(len(chunk))
        out += chunk
        pos += len(chunk)
    return bytes(out)


def _opju_head(payload: bytes) -> bytes:
    encoded = _opju_tokens(payload)
    return b"\x80" + _opju_varint(len(encoded)) + encoded


def _opju_raw(payload: bytes) -> bytes:
    return _opju_varint(len(payload)) + payload + (b"\n" if payload else b"")


def _opju_string(text: str) -> bytes:
    raw = text.encode("utf-8", errors="replace")
    return _opju_varint(len(raw)) + raw + b"\n"


def _opju_empty() -> bytes:
    # ``walker.list_end`` consumes the 6-byte sentinel; raw empty record is a
    # single zero byte (walker.raw_or_classic(varint=0) -> frame "empty").
    return b"\x00"


_OPJU_LIST_END = b"\x00\x00\x00\x00\x00\n"


def _opju_items_blob(values: list[Any]) -> bytes:
    """OPJU value blob for an item/text column (codec 0x05)."""
    out = bytearray([0x05])
    out += _opju_varint(len(values))
    for value in values:
        if isinstance(value, str):
            raw = value.encode("utf-8")
            out += b"\x01\x00" + _opju_varint(len(raw)) + raw
        else:
            out += b"\x00\x00\x50" + struct.pack("<d", float(value))
    out += b"\xce\xfa"
    return bytes(out)


def _opju_numbers_blob(values: np.ndarray) -> bytes:
    out = bytearray([0x05])
    arr = np.asarray(values, dtype=float).ravel()
    out += _opju_varint(arr.size)
    for value in arr:
        f = float(value)
        if not np.isfinite(f):
            out += b"\x02\x65"
        else:
            out += b"\x02\x50" + struct.pack("<d", f)
    return bytes(out)


def write_origin(project: Any, path: str | Path) -> Path:
    """Write a project as a classic Origin ``.opj`` archive.

    The writer covers workbooks, sheets, columns (values, designation,
    long name, units, comments) and graph windows (layers, plots, styles and
    source references) that the pure-Python importer can read back. Origin
    features outside GraphMatrix's model are not written.

    ``.opju`` is written with the classic OPJ framing and a Unicode header
    marker, which the importer accepts; full Origin token/LZ4 compression is
    intentionally not emitted.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".opj", ".opju"):
        raise OriginWriteError(f"unsupported Origin export extension: {suffix!r}")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _opj_bytes(project)
    if suffix == ".opju":
        newline = payload.find(b"\n")
        header = b"CPYUA1.0#\n"
        payload = header + payload[newline + 1 :]
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(payload)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return path


__all__ += ["OriginWriteError", "write_origin"]
