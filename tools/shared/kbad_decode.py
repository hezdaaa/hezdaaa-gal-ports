# -*- coding: utf-8 -*-
"""KBAD100 立绘规则解码（LLJ patch 版 PBD）。

文件头为 `KBAD100\\0`，其后是自描述的变长二进制：一个根值 + 若干行图层表。
根值是一个 map（含 width/height 等），后面每行也是一个 map。
值的标签与 msgpack 接近：0x80-0x8f 小 map、0x90-0x9f 小数组、
0xa0-0xbf 短 UTF-16LE 字符串、0xc4/0xd9…0xdb 带长度的 UTF-16LE 字符串、
0xcc…0xd3 整数。解析规则与 xp3-brute 的 yakimochi/kbad.rs 一致。
"""
import struct

MAGIC = b"KBAD100\0"


class _Reader:
    def __init__(self, buf):
        self.buf = buf
        self.pos = 0

    def take(self, n):
        if self.pos + n > len(self.buf):
            raise ValueError("truncated KBAD100 value")
        out = self.buf[self.pos:self.pos + n]
        self.pos += n
        return out

    def u8(self):
        return self.take(1)[0]

    def u16(self):
        return struct.unpack("<H", self.take(2))[0]

    def u32(self):
        return struct.unpack("<I", self.take(4))[0]

    def u64(self):
        return struct.unpack("<Q", self.take(8))[0]

    def text(self, n):
        raw = self.take(n * 2)
        return raw.decode("utf-16-le", "replace").replace("\x00", "")

    def value(self, depth=0):
        if depth > 128:
            raise ValueError("KBAD100 nesting too deep")
        tag = self.u8()
        if tag <= 0x7F or tag >= 0xE0:
            return tag if tag < 0x80 else tag - 0x100
        if 0x80 <= tag <= 0x8F:
            return {self.value(depth + 1): self.value(depth + 1) for _ in range(tag & 15)}
        if 0x90 <= tag <= 0x9F:
            return [self.value(depth + 1) for _ in range(tag & 15)]
        if 0xA0 <= tag <= 0xBF:
            return self.text(tag & 31)
        if tag in (0xC0, 0xC1, 0xC2, 0xC3):
            return None
        if tag in (0xC4, 0xD9):
            return self.text(self.u8())
        if tag in (0xC5, 0xDA):
            return self.text(self.u16())
        if tag in (0xC6, 0xDB):
            return self.text(self.u32())
        if tag == 0xCA:
            self.take(4)
            return None
        if tag == 0xCB:
            self.take(8)
            return None
        if tag == 0xCC:
            return self.u8()
        if tag == 0xCD:
            return self.u16()
        if tag == 0xCE:
            return self.u32()
        if tag == 0xCF:
            return self.u64()
        if tag == 0xD0:
            return struct.unpack("<b", self.take(1))[0]
        if tag == 0xD1:
            return struct.unpack("<h", self.take(2))[0]
        if tag == 0xD2:
            return struct.unpack("<i", self.take(4))[0]
        if tag == 0xD3:
            return struct.unpack("<q", self.take(8))[0]
        if tag == 0xDC:
            return [self.value(depth + 1) for _ in range(self.u16())]
        if tag == 0xDD:
            return [self.value(depth + 1) for _ in range(self.u32())]
        if tag == 0xDE:
            return {self.value(depth + 1): self.value(depth + 1) for _ in range(self.u16())}
        if tag == 0xDF:
            return {self.value(depth + 1): self.value(depth + 1) for _ in range(self.u32())}
        raise ValueError("unsupported KBAD100 tag 0x%02x" % tag)


def is_kbad(buf):
    return buf.startswith(MAGIC)


def decode_kbad_bytes(buf):
    """KBAD100 字节 -> [根 map, 行 map, ...]（与 TJS/4s0 解码结果同构）。"""
    if not is_kbad(buf):
        raise ValueError("not a KBAD100 file")
    reader = _Reader(buf[len(MAGIC):])
    root = reader.value()
    if reader.pos != len(reader.buf):
        raise ValueError("trailing KBAD100 data")
    if not isinstance(root, list):
        raise ValueError("KBAD100 root is not an array")
    return root


def decode_kbad(path):
    with open(path, "rb") as fh:
        return decode_kbad_bytes(fh.read())
