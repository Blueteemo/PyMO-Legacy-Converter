import base64
import tempfile
import unittest
import zipfile
from pathlib import Path

from legacy_converter import ArchivePassword, analyze, run
from rules import compile_script


def convert(lines, mode="mo2"):
    return compile_script(lines, mode, {"1": "九月"}, "START")


class Translation(unittest.TestCase):
    def test_timing(self):
        self.assertEqual(convert("#WAIT 70")[0], "#wait 1000\n")
        self.assertEqual(convert("#wait 60", "mo1")[0], "#wait 1000\n")

    def test_calendar_and_exact_tokens(self):
        self.assertEqual(convert("#RSET F8,9\n#RSET F9,12\n#if F110!F11,goto A")[0],
                         "#set FMONTH,9\n#set FDATE,12\n#if F110!=FSEL,goto A\n")
        self.assertEqual(convert("#set F88,9\n#set F89,12\n#title 1", "mo1")[0],
                         "#set FMONTH,9\n#set FDATE,12\n#title 九月\n")

    def test_chara_layers_and_timing(self):
        self.assertEqual(convert("#CHR_DSPM A,25,1,B,75,2,20")[0],
                         "#chara 0,A,25,1,3,B,75,2,340\n")
        self.assertTrue(convert("#CHR_DSPM A,25,1")[1])

    def test_say_and_speaker_reset(self):
        self.assertEqual(convert("【铃】\n第一句。\n下一句。\n*\n旁白。", "mo1")[0],
                         "#say 铃,第一句。\n#say 铃,下一句。\n#say 旁白。\n")
        self.assertEqual(convert(r"铃『音符\yf%K』")[0], "#say 铃,『音符♪』\n")
        self.assertEqual(convert("hi,there")[0], "#say hi，there\n")

    def test_choices(self):
        code, issues, *_ = convert("#SELECT 2,HINT_NONE\n先走\n再说\n#WAIT 70")
        self.assertFalse(issues)
        self.assertEqual(code, "#sel 2\n先走\n再说\n#wait 1000\n")
        self.assertTrue(convert("#SELECT 2\n先走")[1])

    def test_special_commands(self):
        self.assertEqual(convert(";\tSE_PLY  BELL,SE_NEAR\n;\tVIB_DOKA\n;\t\tRET", "mo1")[0],
                         "#se BELL\n#quake\n#ret\n")
        self.assertEqual(convert("#add F3,1", "mo1")[0], "#if F3=F3,add F3,1\n")

    def test_selection_color(self):
        code, errors, *_ = convert("#select_text 2,A,B,1,2,3,4,16711680,0,HINT_NONE")
        self.assertFalse(errors)
        self.assertEqual(code.strip(), "#select_text 2,A,B,1,2,3,4,#FF0000,0")

    def test_review_has_line_numbers(self):
        errors = convert("#WAIT 70\n#WAIT nope\n#UNKNOWN 123")[1]
        self.assertEqual([e["line"] for e in errors], [2, 3])


class GameFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.game = self.base / "demo"
        script = self.game / "script"
        script.mkdir(parents=True)
        (self.game / "gameconfig.txt").write_text("scripttype,mo2\nstartscript,S\n", encoding="utf-8")
        (script / "S.txt").write_text("#RSET F11,2\n#if F11=2,goto YES\n#label YES\n测试对白。", encoding="utf-8")
        (script / "music_list.txt").write_bytes(b"A,B\r\n")

    def test_directory_and_wrapped_zip(self):
        original = (self.game / "gameconfig.txt").read_bytes()
        source = self.base / "sample.zip"
        with zipfile.ZipFile(source, "w") as z:
            for p in self.game.rglob("*"):
                if p.is_file():
                    z.write(p, str(p.relative_to(self.base)))
        a, patches = analyze(self.game)
        b, _ = analyze(source)
        self.assertEqual(a, b)
        self.assertEqual(a["status"], "static_checks_passed")
        target = self.base / "result.zip"
        run(source, patch_path=target)
        with zipfile.ZipFile(target) as z:
            self.assertEqual(z.read("script/music_list.txt"), b"A,B\r\n")
            self.assertIn("scripttype,pymo", z.read("gameconfig.txt").decode("utf-8-sig"))
            self.assertEqual(z.read("script/S.txt"), patches["script/S.txt"])
        self.assertEqual((self.game / "gameconfig.txt").read_bytes(), original)
        with self.assertRaises(ValueError):
            run(source, patch_path=target)

    def test_encrypted_zip(self):
        # Two original test files in traditional PKZIP format, password "test".
        archive = self.base / "encrypted.zip"
        archive.write_bytes(base64.b64decode(
            b"UEsDBBQACQAIABKXgl15JsKpKAAAAB0AAAAOAAAAZ2FtZWNvbmZpZy50eHSYLtBeS06M3uQSjOul"
            b"P9lt94XU2qCju551t3ifx99lm+e+Y2SIsB9NUEsHCHkmwqkoAAAAHQAAAFBLAwQKAAkAAAASl4Jd"
            b"s5+ruxUAAAAJAAAADAAAAHNjcmlwdC9TLnR4dIc/VktJxftw1Z8ZGMdLp2fq6HE5h1BLBwizn6u7"
            b"FQAAAAkAAABQSwECHgMUAAkACAASl4JdeSbCqSgAAAAdAAAADgAAAAAAAAABAAAApIEAAAAAZ2Ft"
            b"ZWNvbmZpZy50eHRQSwECHgMKAAkAAAASl4Jds5+ruxUAAAAJAAAADAAAAAAAAAABAAAApIFkAAAA"
            b"c2NyaXB0L1MudHh0UEsFBgAAAAACAAIAdgAAALMAAAAAAA=="
        ))
        for password in (None, b"incorrect"):
            with self.assertRaises(ArchivePassword):
                analyze(archive, password)
        report, patch = analyze(archive, b"test")
        self.assertFalse(report["issues"])
        self.assertEqual(patch["script/S.txt"].decode("utf-8-sig"), "#wait 1000\n")

    def test_no_patch_on_bad_targets(self):
        (self.game / "script/S.txt").write_text("#goto ABSENT\n#change Missing", encoding="utf-8")
        patch = self.base / "bad.zip"
        report = run(self.game, self.base / "issues.json", patch)
        self.assertEqual(len(report["issues"]), 2)
        self.assertFalse(patch.exists())

    def test_no_in_place_output(self):
        with self.assertRaises(ValueError):
            run(self.game, self.game / "report.json")

    def test_reject_standard_game(self):
        (self.game / "gameconfig.txt").write_text("scripttype,pymo", encoding="utf-8")
        with self.assertRaises(ValueError):
            analyze(self.game)


if __name__ == "__main__":
    unittest.main()
