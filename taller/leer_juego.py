"""Estudio: lee la lista oficial de coches (GlobalB.lzc, CarTypeInfos) y sus nombres (LANGUAGES/<idioma>.bin)."""
import struct, sys, json, collections

def bh(s):  # bStringHash del juego
    x = 0xFFFFFFFF
    for c in s.encode(): x = (x * 33 + c) & 0xFFFFFFFF
    return x

def textos(ruta):
    d = open(ruta, 'rb').read(); i = 0
    while i + 8 <= len(d):
        cid, sz = struct.unpack_from('<II', d, i)
        if cid == 0x39000:
            b = i + 8; _, n, eo, so = struct.unpack_from('<IIII', d, b)
            out = {}
            for k in range(n):
                h, off = struct.unpack_from('<II', d, b + eo + 8 * k)
                e = d.index(b'\0', b + so + off)
                out[h] = d[b + so + off:e].decode('latin1')
            return out
        i += 8 + sz
    return {}

def coches(ruta):
    d = open(ruta, 'rb').read(); i = 0
    while i + 8 <= len(d):
        cid, sz = struct.unpack_from('<II', d, i)
        if cid == 0x34600:
            b = i + 8
            while d[b] == 0x11: b += 1  # relleno de alineación
            res = []
            for k in range(sz // 0xD0):
                e = d[b + k * 0xD0: b + (k + 1) * 0xD0]
                if len(e) < 0xD0 or not e[0]: break
                s = lambda a, z: e[a:z].split(b'\0')[0].decode('latin1')
                res.append(dict(id=struct.unpack_from('<I', e, 144)[0], nombre=s(0, 16), base=s(16, 32),
                                geo=s(32, 64), marca=s(64, 80), uso=hex(struct.unpack_from('<I', e, 152)[0])))
            return res
        i += 8 + sz
    return []

if __name__ == '__main__':
    J = sys.argv[1]
    t = textos(J + '/LANGUAGES/Spanish.bin')
    cs = coches(J + '/GLOBAL/GlobalB.lzc')
    print(len(t), 'textos;', len(cs), 'tipos de coche;', collections.Counter(c['uso'] for c in cs))
    sin = []
    for c in cs:
        c['texto'] = t.get(bh('CARNAME_%s_%s' % (c['marca'], c['base'])))
        if c['uso'] == '0x79602673' and not c['texto']: sin.append(c['nombre'] + '/' + c['marca'])
    print('carreras sin nombre con CARNAME_MARCA_BASE:', len(sin), sin)
    print([ (c['nombre'], c['texto']) for c in cs if c['uso'] == '0x79602673'][:12])

def vlt(s, init=0xABCDEF00):  # hash de los nombres VLT (lookup2 de Bob Jenkins)
    M = 0xFFFFFFFF
    def mix(a, b, c):
        a = (a - b - c) & M; a ^= c >> 13; b = (b - c - a) & M; b ^= (a << 8) & M; c = (c - a - b) & M; c ^= b >> 13
        a = (a - b - c) & M; a ^= c >> 12; b = (b - c - a) & M; b ^= (a << 16) & M; c = (c - a - b) & M; c ^= b >> 5
        a = (a - b - c) & M; a ^= c >> 3; b = (b - c - a) & M; b ^= (a << 10) & M; c = (c - a - b) & M; c ^= b >> 15
        return a, b, c
    k = s.encode(); a = b = 0x9E3779B9; c = init; i = 0
    while len(k) - i >= 12:
        a = (a + int.from_bytes(k[i:i+4], 'little')) & M; b = (b + int.from_bytes(k[i+4:i+8], 'little')) & M
        c = (c + int.from_bytes(k[i+8:i+12], 'little')) & M; a, b, c = mix(a, b, c); i += 12
    c = (c + len(k)) & M; r = k[i:] + b'\0' * 12
    a = (a + int.from_bytes(r[0:4], 'little')) & M; b = (b + int.from_bytes(r[4:8], 'little')) & M
    c = (c + (int.from_bytes(r[8:11], 'little') << 8)) & M
    return mix(a, b, c)[2]

assert vlt('corolla_top') == 0xCDDF1355 and bh('CAR_LOT_NO_ROOM') == 0x41030A1B  # comprobados en el juego
