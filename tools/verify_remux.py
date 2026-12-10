#!/usr/bin/env python3
"""FLV -> MPEG-TS 封装逻辑自检（与 flv_ts_muxer.dart 等价）

用法:
    python3 tools/verify_remux.py input.flv output.ts
    ffprobe output.ts
    ffmpeg -v error -i output.ts -f null -   # 无输出即解码正常
"""
import sys

VIDEO_PID = 0x100
AUDIO_PID = 0x101
PMT_PID = 0x1000
PAT_PID = 0


def _build_crc():
    t = []
    for i in range(256):
        c = (i << 24) & 0xFFFFFFFF
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if (c & 0x80000000) else (c << 1) & 0xFFFFFFFF
        t.append(c)
    return t


CRC = _build_crc()


def crc32(data):
    crc = 0xFFFFFFFF
    for b in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ CRC[((crc >> 24) ^ b) & 0xFF]
    return crc


class M:
    def __init__(self):
        self.sps = b''
        self.pps = b''
        self.nal = 4
        self.ccP = self.ccM = self.ccV = self.ccA = 0
        self.lastVdts = -1
        self.lastApts = -1
        self.wrote = False
        self.last = 0
        self.out = bytearray()
        self.aot = 2
        self.freq = 4
        self.ch = 2

    def pts_bytes(self, flag, v):
        v &= 0x1FFFFFFFF
        return bytes([(flag << 4) | (((v >> 30) & 7) << 1) | 1, (v >> 22) & 0xFF,
                      (((v >> 15) & 0x7F) << 1) | 1, (v >> 7) & 0xFF, ((v & 0x7F) << 1) | 1])

    def write_ts(self, pid, payload, cc, pcr=None):
        off = 0
        first = True
        while off < len(payload):
            rem = len(payload) - off
            need = first and pcr is not None
            if need:
                take = min(rem, 176)
                af = 183 - take
            elif rem < 184:
                take = rem
                af = 183 - take
            else:
                take = 184
                af = -1
            pkt = bytearray(b'\xff' * 188)
            pkt[0] = 0x47
            pkt[1] = ((pid >> 8) & 0x1F) | (0x40 if first else 0)
            pkt[2] = pid & 0xFF
            if af >= 0:
                pkt[3] = 0x30 | (cc & 0x0F)
                pkt[4] = af
                if af > 0:
                    if need:
                        pkt[5] = 0x10
                        base = pcr & 0x1FFFFFFFF
                        pkt[6] = (base >> 25) & 0xFF
                        pkt[7] = (base >> 17) & 0xFF
                        pkt[8] = (base >> 9) & 0xFF
                        pkt[9] = (base >> 1) & 0xFF
                        pkt[10] = ((base & 1) << 7) | 0x7E
                        pkt[11] = 0
                        for i in range(12, 4 + af + 1):
                            pkt[i] = 0xFF
                    else:
                        pkt[5] = 0
                        for i in range(6, 4 + af + 1):
                            pkt[i] = 0xFF
                p = 5 + af
            else:
                pkt[3] = 0x10 | (cc & 0x0F)
                p = 4
            pkt[p:p + take] = payload[off:off + take]
            off += take
            first = False
            cc = (cc + 1) & 0x0F
            self.out += pkt
        return cc

    def patpmt(self, ms):
        if self.wrote and abs(ms - self.last) < 500:
            return
        self.wrote = True
        self.last = ms
        pat = bytearray([0x00, 0xB0, 0x0D, 0x00, 0x01, 0xC1, 0x00, 0x00, 0x00, 0x01,
                         0xE0 | ((PMT_PID >> 8) & 0x1F), PMT_PID & 0xFF])
        pat += crc32(pat).to_bytes(4, 'big')
        self.ccP = self.write_ts(PAT_PID, bytes([0x00]) + bytes(pat), self.ccP)
        pmt = bytearray([0x02, 0xB0, 0x17, 0x00, 0x01, 0xC1, 0x00, 0x00,
                         0xE0 | ((VIDEO_PID >> 8) & 0x1F), VIDEO_PID & 0xFF, 0xF0, 0x00,
                         0x1B, 0xE0 | ((VIDEO_PID >> 8) & 0x1F), VIDEO_PID & 0xFF, 0xF0, 0x00,
                         0x0F, 0xE0 | ((AUDIO_PID >> 8) & 0x1F), AUDIO_PID & 0xFF, 0xF0, 0x00])
        pmt += crc32(pmt).to_bytes(4, 'big')
        self.ccM = self.write_ts(PMT_PID, bytes([0x00]) + bytes(pmt), self.ccM)

    def video(self, pts, dts, es):
        dtsT = (dts * 90) & 0x1FFFFFFFF
        if self.lastVdts >= 0 and dtsT <= self.lastVdts:
            dtsT = (self.lastVdts + 1) & 0x1FFFFFFFF
        self.lastVdts = dtsT
        ptsT = (pts * 90) & 0x1FFFFFFFF
        if ptsT < dtsT:
            ptsT = dtsT
        self.patpmt(dts)
        pes = bytearray(b'\x00\x00\x01\xE0\x00\x00\x80\xC0\x0A')
        pes += self.pts_bytes(0x3, ptsT) + self.pts_bytes(0x1, dtsT) + es
        self.ccV = self.write_ts(VIDEO_PID, bytes(pes), self.ccV, pcr=dtsT)

    def audio(self, pts, frame):
        plen = 8 + len(frame)
        ptsT = (pts * 90) & 0x1FFFFFFFF
        if self.lastApts >= 0 and ptsT <= self.lastApts:
            ptsT = (self.lastApts + 1) & 0x1FFFFFFFF
        self.lastApts = ptsT
        self.patpmt(pts)
        pes = bytearray(b'\x00\x00\x01\xC0') + bytes([(plen >> 8) & 0xFF, plen & 0xFF, 0x80, 0x80, 0x05])
        pes += self.pts_bytes(0x2, ptsT) + frame
        self.ccA = self.write_ts(AUDIO_PID, bytes(pes), self.ccA)


def adts(m, n):
    fl = n + 7
    prof = (m.aot - 1) & 3
    ch = m.ch & 7
    return bytes([0xFF, 0xF1, (prof << 6) | ((m.freq & 0xF) << 2) | ((ch >> 2) & 1),
                  ((ch & 3) << 6) | ((fl >> 11) & 3), (fl >> 3) & 0xFF, ((fl & 7) << 5) | 0x1F, 0xFC])


def main(src, dst):
    data = open(src, 'rb').read()
    m = M()
    assert data[0:3] == b'FLV'
    hs = (data[5] << 24) | (data[6] << 16) | (data[7] << 8) | data[8]
    pos = hs + 4
    nv = na = 0
    while pos + 11 <= len(data):
        t = data[pos] & 0x1F
        size = (data[pos + 1] << 16) | (data[pos + 2] << 8) | data[pos + 3]
        ts = (data[pos + 4] << 16) | (data[pos + 5] << 8) | data[pos + 6] | (data[pos + 7] << 24)
        if pos + 11 + size + 4 > len(data):
            break
        d = data[pos + 11:pos + 11 + size]
        pos += 11 + size + 4
        if t == 9 and len(d) >= 5:
            ft = d[0] >> 4
            if (d[0] & 0x0F) != 7:
                continue
            pt = d[1]
            if pt == 0:
                cfg = d[5:]
                m.nal = (cfg[4] & 3) + 1
                idx = 5
                ns = cfg[idx] & 0x1F
                idx += 1
                for i in range(ns):
                    ln = (cfg[idx] << 8) | cfg[idx + 1]
                    idx += 2
                    if i == 0:
                        m.sps = cfg[idx:idx + ln]
                    idx += ln
                np_ = cfg[idx]
                idx += 1
                for i in range(np_):
                    ln = (cfg[idx] << 8) | cfg[idx + 1]
                    idx += 2
                    if i == 0:
                        m.pps = cfg[idx:idx + ln]
                    idx += ln
                continue
            if pt != 1:
                continue
            cts = (d[2] << 16) | (d[3] << 8) | d[4]
            if cts & 0x800000:
                cts -= 0x1000000
            es = bytearray()
            if ft == 1:
                for n in (m.sps, m.pps):
                    if n:
                        es += b'\x00\x00\x00\x01' + n
            i = 5
            while i + m.nal <= len(d):
                ln = 0
                for k in range(m.nal):
                    ln = (ln << 8) | d[i + k]
                i += m.nal
                if ln <= 0 or i + ln > len(d):
                    break
                es += b'\x00\x00\x00\x01' + d[i:i + ln]
                i += ln
            if es:
                m.video(ts + cts, ts, bytes(es))
                nv += 1
        elif t == 8 and len(d) >= 2:
            if (d[0] >> 4) != 10:
                continue
            if d[1] == 0:
                asc = d[2:]
                m.aot = (asc[0] >> 3) & 0x1F
                m.freq = ((asc[0] & 7) << 1) | ((asc[1] >> 7) & 1)
                m.ch = (asc[1] >> 3) & 0x0F
                continue
            raw = d[2:]
            if not raw:
                continue
            m.audio(ts, adts(m, len(raw)) + raw)
            na += 1
    open(dst, 'wb').write(bytes(m.out))
    print('video tags', nv, 'audio tags', na, 'ts bytes', len(m.out))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
