import io
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from soundbank import ENTRY, SoundBank, repeat_wave
from rules import Review, compile_script


class SoundTests(unittest.TestCase):
    def pcm(self, frames):
        output = io.BytesIO()
        with wave.open(output, "wb") as w:
            w.setparams((1, 1, 4, 0, "NONE", ""))
            w.writeframes(bytes(range(frames)))
        return output.getvalue()

    def test_limits(self):
        self.assertEqual(repeat_wave(self.pcm(7), 60), (1, None))
        self.assertEqual(repeat_wave(self.pcm(12), 1), (0, None))
        count, audio = repeat_wave(self.pcm(8), 60)
        self.assertEqual(count, 8)
        with wave.open(io.BytesIO(audio)) as stream:
            self.assertEqual(stream.readframes(64), bytes(range(8)) * 8)
        with self.assertRaises(Review):
            repeat_wave(b"invalid", 1)

    def test_bank_round_trip(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t)
            (path / "se").mkdir()
            wav = self.pcm(8)
            (path / "se/se.pak").write_bytes(struct.pack("<I", 1) + ENTRY.pack(b"BELL", 44, len(wav)) + wav)
            bank = SoundBank(path, None)
            cmd = bank.command("bell", 5)
            self.assertEqual(bank.command("BELL", 5), cmd)
            packed = bank.build()
            self.assertEqual(int.from_bytes(packed[:4], "little"), 2)
            original, offset, length = ENTRY.unpack_from(packed, 4)
            self.assertEqual(packed[offset:offset + length], wav)
            name, offset, length = ENTRY.unpack_from(packed, 44)
            self.assertEqual(name.rstrip(b"\0").decode(), cmd.split()[1])
            with wave.open(io.BytesIO(packed[offset:offset + length])) as stream:
                self.assertEqual(stream.getnframes(), 16)

    def test_menu_flash_and_missing_sprite(self):
        src = "#select_img 2,buttons,10,20,1,20,50,0,0\n#FLUSH BLUE\n#config\n#CHR_DSPM A,75,1, ,25,2,18"
        script, errors, *_ = compile_script(src, "mo2", {}, "START")
        self.assertFalse(errors)
        self.assertEqual(script, "#select_img 2,buttons,10,20,1,20,50,0,0\n#flash #0000FF,300\n#config\n#chara 0,A,75,1,3,NULL,25,2,306\n")
