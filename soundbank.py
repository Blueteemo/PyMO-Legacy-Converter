"""Build finite MO2 sound repeats for the standard engine's one-shot SE channel."""
import struct
from pathlib import PurePosixPath
from zipfile import ZipFile

from rules import Review

ENTRY = struct.Struct("<32sII")


def repeat_wave(wave, seconds):
    if wave[:4] != b"RIFF" or wave[8:12] != b"WAVE":
        raise Review("限时音效需要 WAV")
    chunks = {}
    pos = 12
    while pos + 8 <= len(wave):
        kind, size = struct.unpack_from("<4sI", wave, pos)
        end = pos + 8 + size
        if end > len(wave) or kind in chunks:
            raise Review("WAV 数据块无效")
        chunks[kind] = wave[pos + 8:end]
        pos = end + (size & 1)
    fmt, data = chunks.get(b"fmt ", b""), chunks.get(b"data", b"")
    if len(fmt) < 16 or not data:
        raise Review("WAV 缺少格式或采样数据")
    codec, channels, rate, _, stride, _ = struct.unpack_from("<HHIIHH", fmt)
    if not rate or not stride or len(data) % stride:
        raise Review("WAV 采样块不完整")
    blocks = len(data) // stride
    if codec == 1:
        frames = blocks
    elif codec == 17 and len(fmt) >= 20 and channels == 1:
        per_block = struct.unpack_from("<H", fmt, 18)[0]
        if not per_block:
            raise Review("IMA ADPCM 块长度无效")
        frames = blocks * per_block
    else:
        raise Review("限时音效暂只支持 PCM 或单声道 IMA ADPCM")
    count = 1 if frames < 2 * rate else min(8, seconds * rate // frames)
    if count <= 1:
        return count, None
    # IMA blocks begin with independent predictor state, so whole blocks can
    # be repeated losslessly. Keep the original sample rate and compression.
    chunks[b"data"] = data * count
    if b"fact" in chunks:
        chunks[b"fact"] = struct.pack("<I", frames * count)
    payload = bytearray(b"WAVE")
    for kind, chunk in chunks.items():
        payload.extend(struct.pack("<4sI", kind, len(chunk)))
        payload.extend(chunk)
        if len(chunk) & 1:
            payload.append(0)
    return count, b"RIFF" + struct.pack("<I", len(payload)) + payload


class SoundBank:
    def __init__(self, source, password):
        self.source = source
        self.password = password
        self.entries = None
        self.variants = {}
        self.resolved = {}

    def load(self):
        if self.source.is_dir():
            path = self.source / "se" / "se.pak"
            if not path.is_file():
                raise Review("需要游戏原有的 se/se.pak 来计算限时音效")
            data = path.read_bytes()
        else:
            with ZipFile(self.source) as archive:
                config = next(PurePosixPath(p) for p in archive.namelist()
                              if "__MACOSX" not in PurePosixPath(p).parts
                              and PurePosixPath(p).name.lower() == "gameconfig.txt")
                expected = str(config.parent / "se" / "se.pak").casefold()
                path = next((p for p in archive.namelist() if p.casefold() == expected), None)
                if path is None:
                    raise Review("ZIP 中缺少用于限时音效的 se/se.pak")
                data = archive.read(path, pwd=self.password)
        count = int.from_bytes(data[:4], "little")
        header = 4 + ENTRY.size * count
        if len(data) < header:
            raise Review("SE 音效包索引不完整")
        entries = {}
        for i in range(count):
            name, offset, size = ENTRY.unpack_from(data, 4 + i * ENTRY.size)
            name = name.split(b"\0", 1)[0].upper()
            if name in entries or not name or offset < header or offset + size > len(data):
                raise Review("SE 音效包索引无效")
            entries[name] = memoryview(data)[offset:offset + size]
        self.entries = entries

    def command(self, name, seconds):
        key = name.upper(), seconds
        if key in self.resolved:
            return self.resolved[key]
        if self.entries is None:
            self.load()
        asset = self.entries.get(name.upper().encode("utf-8"))
        if asset is None:
            raise Review("音效包中缺少 " + name)
        count, audio = repeat_wave(bytes(asset), seconds)
        if audio:
            variant = f"MOSE{len(self.variants):06d}"
            while variant.encode() in self.entries or variant.encode() in self.variants:
                variant += "X"
                if len(variant) > 31:
                    raise Review("无法生成唯一音效名")
            self.variants[variant.encode()] = audio
            command = "#se " + variant
        else:
            command = "#se " + name + (",1" if count == 0 else "")
        self.resolved[key] = command
        return command

    def build(self):
        entries = {**self.entries, **self.variants}
        offset = 4 + ENTRY.size * len(entries)
        parts = [struct.pack("<I", len(entries))]
        for name, data in entries.items():
            parts.append(ENTRY.pack(name, offset, len(data)))
            offset += len(data)
        return b"".join([*parts, *entries.values()])
