# -*- coding: utf-8 -*-
"""KiriKiri TJS/4s0 (.pbd) 解码器（纯 Python）。

格式参考 xp3-brute 的 pbd.rs：
  header magic(8) + seed(u32) + crypt(u16) + iv_len(u16) + iv
  crypt=1..6: Blake2s-256(seed key, iv message) 派生 key
              XXH32(iv, seed) = nonce_lo, seed = nonce_hi
              ChaCha8/12/20 生成 64B，再按 PackinOne 规则扩展到 16/8/4 块
  之后是 u16 分帧的 LZ4（带 64KB 字典）→ TJS Variant 流。
"""
import struct
import hashlib

MASK32 = 0xFFFFFFFF


# ------------------------------------------------------------------ XXH32
def xxh32(data, seed=0):
    P1, P2, P3, P4, P5 = (2654435761, 2246822519, 3266489917, 668265263, 374761393)
    n = len(data)
    i = 0

    def rotl(x, r):
        return ((x << r) | (x >> (32 - r))) & MASK32

    if n >= 16:
        v1 = (seed + P1 + P2) & MASK32
        v2 = (seed + P2) & MASK32
        v3 = seed & MASK32
        v4 = (seed - P1) & MASK32

        def rnd(v, x):
            v = (v + x * P2) & MASK32
            v = rotl(v, 13)
            return (v * P1) & MASK32

        while i + 16 <= n:
            v1 = rnd(v1, struct.unpack_from("<I", data, i)[0]); i += 4
            v2 = rnd(v2, struct.unpack_from("<I", data, i)[0]); i += 4
            v3 = rnd(v3, struct.unpack_from("<I", data, i)[0]); i += 4
            v4 = rnd(v4, struct.unpack_from("<I", data, i)[0]); i += 4
        h = (rotl(v1, 1) + rotl(v2, 7) + rotl(v3, 12) + rotl(v4, 18)) & MASK32
    else:
        h = (seed + P5) & MASK32
    h = (h + n) & MASK32
    while i + 4 <= n:
        h = (h + struct.unpack_from("<I", data, i)[0] * P3) & MASK32
        h = (rotl(h, 17) * P4) & MASK32
        i += 4
    while i < n:
        h = (h + data[i] * P5) & MASK32
        h = (rotl(h, 11) * P1) & MASK32
        i += 1
    h ^= h >> 15
    h = (h * P2) & MASK32
    h ^= h >> 13
    h = (h * P3) & MASK32
    h ^= h >> 16
    return h & MASK32


# ------------------------------------------------------------------ ChaCha
def _qround(s, a, b, c, d):
    s[a] = (s[a] + s[b]) & MASK32; s[d] ^= s[a]; s[d] = ((s[d] << 16) | (s[d] >> 16)) & MASK32
    s[c] = (s[c] + s[d]) & MASK32; s[b] ^= s[c]; s[b] = ((s[b] << 12) | (s[b] >> 20)) & MASK32
    s[a] = (s[a] + s[b]) & MASK32; s[d] ^= s[a]; s[d] = ((s[d] << 8) | (s[d] >> 24)) & MASK32
    s[c] = (s[c] + s[d]) & MASK32; s[b] ^= s[c]; s[b] = ((s[b] << 7) | (s[b] >> 25)) & MASK32


def chacha_block(key, counter, nonce_lo, nonce_hi, rounds):
    const = b"expand 32-byte k"
    st = list(struct.unpack("<4I", const)) + list(struct.unpack("<8I", key))
    st += [counter & MASK32, (counter >> 32) & MASK32, nonce_lo & MASK32, nonce_hi & MASK32]
    orig = list(st)
    for _ in range(rounds // 2):
        _qround(st, 0, 4, 8, 12); _qround(st, 1, 5, 9, 13)
        _qround(st, 2, 6, 10, 14); _qround(st, 3, 7, 11, 15)
        _qround(st, 0, 5, 10, 15); _qround(st, 1, 6, 11, 12)
        _qround(st, 2, 7, 8, 13); _qround(st, 3, 4, 9, 14)
    for i in range(16):
        st[i] = (st[i] + orig[i]) & MASK32
    return struct.pack("<16I", *st)


def xorshift32(x, fallback):
    x ^= (x << 13) & MASK32
    x ^= x >> 17
    x ^= (x << 5) & MASK32
    x &= MASK32
    return fallback if x == 0 else x


def expand_stream_block(base, blocks, fallback):
    if blocks <= 1:
        return base
    words = list(struct.unpack("<16I", base))
    src_i = 0
    extra_groups = blocks * 4 - 4
    for _ in range(extra_groups):
        for _ in range(4):
            source = words[src_i]
            src_i += 1
            words.append(xorshift32(source, fallback))
    return struct.pack("<%dI" % len(words), *words)


def crypt_4s0(data, seed, crypt, iv):
    params = {0: None, 1: (8, 0x10), 2: (12, 8), 3: (20, 4),
              4: (8, 1), 5: (12, 1), 6: (20, 1)}.get(crypt)
    if not params:
        return data
    rounds, blocks = params
    key = hashlib.blake2s(iv, key=struct.pack("<I", seed), digest_size=32).digest()
    nonce_lo = xxh32(iv, seed)
    nonce_hi = seed
    fallback = nonce_hi ^ nonce_lo
    if fallback == 0:
        fallback = seed
    if fallback == 0:
        fallback = 0xFFFFFFFF
    out = bytearray(data)
    counter = 0
    off = 0
    while off < len(out):
        base = chacha_block(key, counter, nonce_lo, nonce_hi, rounds)
        counter += 1
        stream = expand_stream_block(base, blocks, fallback)
        take = min(len(stream), len(out) - off)
        for i in range(take):
            out[off + i] ^= stream[i]
        off += take
    return bytes(out)


# ------------------------------------------------------------------ LZ4 block
def lz4_block_decompress(src, dict_bytes=b""):
    """LZ4 block，允许 offset 落在 dict_bytes（64KB 字典）里。"""
    out = bytearray()
    p = 0
    n = len(src)
    while p < n:
        token = src[p]; p += 1
        litlen = token >> 4
        if litlen == 15:
            while True:
                b = src[p]; p += 1
                litlen += b
                if b != 255:
                    break
        out += src[p:p + litlen]
        p += litlen
        if p >= n:
            break
        offset = src[p] | (src[p + 1] << 8); p += 2
        matchlen = (token & 0xF) + 4
        if (token & 0xF) == 15:
            while True:
                b = src[p]; p += 1
                matchlen += b
                if b != 255:
                    break
        start = len(out) - offset
        for i in range(matchlen):
            idx = start + i
            if idx < 0:
                out.append(dict_bytes[len(dict_bytes) + idx])
            else:
                out.append(out[idx])
    return bytes(out)


def decompress_4s0_frames(data):
    pos = 0
    out = bytearray()
    terminated = False
    while pos < len(data):
        if len(data) - pos < 2:
            raise ValueError("4s0 LZ4 frame truncated")
        size = struct.unpack_from("<H", data, pos)[0]; pos += 2
        if size == 0:
            terminated = True
            break
        block = lz4_block_decompress(data[pos:pos + size], bytes(out[-65536:]))
        out += block
        pos += size
    return bytes(out), terminated


# ------------------------------------------------------------------ TJS Variant
class FourS0Checker:
    def __init__(self, seed):
        self.b0 = ((seed >> 24) & 0xFF) ^ (seed & 0xFF)
        self.b1 = (seed >> 8) & 0xFF
        self.b2 = (seed >> 16) & 0xFF

    def byte_for_type(self, t):
        if t == 0:
            return self.b2
        x = (self.b0 ^ ((self.b0 << 1) & 0xFF)) & 0xFF
        self.b0, self.b1 = self.b1, self.b2
        self.b2 = (self.b2 ^ (self.b2 >> 3) ^ x ^ (x >> 5)) & 0xFF
        return self.b2


class Reader:
    def __init__(self, data):
        self.d = data
        self.p = 0

    def u8(self):
        v = self.d[self.p]; self.p += 1
        return v

    def u32(self):
        v = struct.unpack_from("<I", self.d, self.p)[0]; self.p += 4
        return v

    def i64(self):
        v = struct.unpack_from("<q", self.d, self.p)[0]; self.p += 8
        return v

    def u64(self):
        v = struct.unpack_from("<Q", self.d, self.p)[0]; self.p += 8
        return v

    def raw(self, n):
        v = self.d[self.p:self.p + n]; self.p += n
        return v

    def string(self):
        units = self.u32()
        raw = self.raw(units * 2)
        return raw.decode("utf-16-le", "replace")


def parse_value(r, chk, depth=0):
    t = r.u8()
    check = r.u8()
    exp = chk.byte_for_type(t)
    if check != exp:
        raise ValueError("type check mismatch at %d: t=%02x stored=%02x exp=%02x"
                         % (r.p - 1, t, check, exp))
    if t == 0:
        return None
    if t == 2:
        return r.string()
    if t == 4:
        return r.i64()
    if t == 5:
        return struct.unpack("<d", struct.pack("<Q", r.u64()))[0]
    if t == 0x81:
        n = r.u32()
        return [parse_value(r, chk, depth + 1) for _ in range(n)]
    if t == 0xC1:
        n = r.u32()
        d = {}
        for _ in range(n):
            k = r.string()
            d[k] = parse_value(r, chk, depth + 1)
        return d
    raise ValueError("unsupported type %02x" % t)


def decode_pbd(path):
    data = open(path, "rb").read()
    magic = data[:8]
    if magic not in (b"TJS/4s0\x00", b"TJS/ns0\x00"):
        raise ValueError("not a pbd")
    seed = struct.unpack_from("<I", data, 8)[0]
    crypt = struct.unpack_from("<H", data, 12)[0]
    iv_len = struct.unpack_from("<H", data, 14)[0]
    p = 16
    iv = data[p:p + iv_len]; p += iv_len
    body = data[p:]
    if crypt:
        body = crypt_4s0(body, seed, crypt, iv)
    plain, _ = decompress_4s0_frames(body)
    r = Reader(plain)
    root = parse_value(r, FourS0Checker(seed))
    trailer = r.u32()
    return root


if __name__ == "__main__":
    import sys
    import json
    root = decode_pbd(sys.argv[1])
    print(json.dumps(root, ensure_ascii=False, indent=1)[:4000])
