"""Exercise the archived GUI executable and compare its patch with the source build."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from legacy_converter import VERSION, analyze

with TemporaryDirectory() as tmp:
    source = root / "example-mo2"
    report, files = analyze(source)
    subprocess.run([sys.argv[1], "--test-export", str(source), tmp], check=True, timeout=90)
    folder, = Path(tmp).iterdir()
    actual = json.loads((folder / "检查报告.json").read_text(encoding="utf8"))
    assert actual == report and actual["version"] == VERSION
    with ZipFile(folder / "PyMO补丁.zip") as archive:
        assert set(archive.namelist()) == set(files)
        assert all(archive.read(path) == content for path, content in files.items())
