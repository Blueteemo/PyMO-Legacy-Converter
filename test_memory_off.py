import unittest
from rules import compile_script


class MemoriesOff(unittest.TestCase):
    def test_duplicate_local_labels_are_preserved(self):
        text = "#goto END\n#label END\n#goto END\n#label END"
        compiled, issues, *_ = compile_script(text, "mo1", {}, "OINI")
        self.assertEqual(compiled, text + "\n")
        self.assertFalse(issues)

    def test_music_cues_are_relative_to_the_track(self):
        src = "#bgmonce MUSIC\n#bgtime TITLE,1000\n#csptime 1,STAFF,CHR_CENTER,2500"
        compiled, issues, *_ = compile_script(src, "mo1", {}, "OINI")
        self.assertFalse(issues)
        self.assertEqual(compiled, "#bgm MUSIC,0\n#wait 1000\n#bg TITLE,BG_ALPHA,500\n#wait 1000\n#chara 1,STAFF,50,1,300\n")

    def test_ending_target_and_duration_field(self):
        compiled, issues, _, _, links = compile_script(
            "#SE_STA SKIP,,8\n#SE_STA SAMPLE,57,8\n#GOTO_ENDING STAFF,EPILOGUE", "mo2", {}, "OINI",
            lambda name, sec: f"#se {name}{sec}")
        self.assertFalse(issues)
        self.assertEqual(compiled, "#se SAMPLE57\n#wait 1000\n#fade_in 0\n#change EPILOGUE\n")
        self.assertIn((3, "GOTO_ENDING", "EPILOGUE"), links)
