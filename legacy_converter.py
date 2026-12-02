"""Inspect a legacy game folder or ZIP and export a standard PyMO script patch."""
import argparse
from collections import Counter
from hashlib import sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from tempfile import TemporaryDirectory
import zipfile

from rules import compile_script
from soundbank import SoundBank

TABLES = {"title_list.txt", "music_list.txt", "song_titles.txt", "album_list.txt", "omake_list.txt"}


VERSION = "0.1.0"


class ArchivePassword(ValueError):
    """The source ZIP requires a password or rejected the supplied one."""


def read_inputs(path, password=None):
    """Read config and script only. Archive members are never extracted."""
    if path.is_dir():
        config = path / "gameconfig.txt"
        script = path / "script"
        if not config.is_file() or not script.is_dir():
            raise ValueError("请选择直接包含 gameconfig.txt 和 script 的目录")
        files = {p.name: p.read_bytes() for p in script.iterdir() if p.is_file() and not p.name.startswith(".")}
        return config.read_bytes(), files
    with zipfile.ZipFile(path) as archive:
        if password:
            archive.setpassword(password)
        def read_member(name):
            if archive.getinfo(name).flag_bits & 1 and not password:
                raise ArchivePassword("这个 ZIP 需要解压密码。")
            try:
                return archive.read(name)
            except RuntimeError as exc:
                if str(exc).startswith("Bad password"):
                    raise ArchivePassword("ZIP 解压密码不正确。") from exc
                raise
        paths = [p for p in archive.namelist() if "__MACOSX" not in p.split("/") and not p.endswith("/")]
        configs = [p for p in paths if PurePosixPath(p).name.casefold() == "gameconfig.txt"]
        if len(configs) != 1:
            raise ValueError(f"ZIP 中找到 {len(configs)} 个 gameconfig.txt，请选择单个游戏")
        prefix = configs[0][:-len("gameconfig.txt")] + "script/"
        files = {}
        for p in paths:
            if not p.casefold().startswith(prefix.casefold()):
                continue
            name = p[len(prefix):]
            if "/" in name or name.startswith("."):
                continue
            if name in files:
                raise ValueError("ZIP 剧本重名 " + name)
            files[name] = read_member(p)
        return read_member(configs[0]), files


def read_text(data):
    return data.decode("utf-8-sig")


def analyze(source, password=None):
    config, files = read_inputs(source, password)
    text = read_text(config)
    config_lines = text.splitlines()
    settings = {}
    for index, line in enumerate(config_lines):
        key, sep, value = line.partition(",")
        if sep:
            if key in {"scripttype", "startscript"} and key in settings:
                raise ValueError("配置重复 " + key)
            settings[key] = value.strip()
            if key == "scripttype":
                config_lines[index] = "scripttype,pymo"
    mode = settings.get("scripttype")
    if mode not in ("mo1", "mo2"):
        raise ValueError("需要旧版 MO1 或 MO2 底包，当前脚本类型为 " + str(mode))
    width = int(settings.get("imagesize", "320,240").split(",")[0])
    if width <= 0:
        raise ValueError("游戏宽度必须为正数")
    names = {}
    for name in files:
        if not re.fullmatch(r'[^/\\:\x00-\x1f]+', name):
            raise ValueError("剧本文件名无法跨平台使用 " + repr(name))
        if name.casefold() in names:
            raise ValueError("按大小写折叠后文件重名 " + name)
        names[name.casefold()] = name
    scripts = {name[:-4]: name for name in files if name.lower().endswith(".txt") and name.lower() not in TABLES}
    if not scripts:
        raise ValueError("script 中未找到剧本 TXT")
    start = settings.get("startscript", "")
    titles = {}
    if "title_list.txt" in names:
        for row in read_text(files[names["title_list.txt"]]).splitlines():
            key, sep, value = row.partition(",")
            if sep:
                titles.setdefault(key, value.split(",")[0])
    sound = SoundBank(source, password)
    total, issues = Counter(), []
    patches = {"gameconfig.txt": ("\n".join(config_lines) + "\n").encode("utf-8-sig")}
    def issue(file, line, command, reason):
        issues.append(dict(file=file, line=line, command=command, reason=reason))
    if start not in scripts:
        issue("gameconfig.txt", None, "startscript", "入口剧本不存在或大小写不一致 " + start)
    for name, data in sorted(files.items()):
        if name.lower() in TABLES or not name.lower().endswith(".txt"):
            patches["script/" + name] = data
            continue
        # In this distribution MO17 jumps to an absent label. The old parser
        # scans around and resumes at the following line when lookup fails.
        if mode == "mo1" and name == "MO17.txt" and sha256(data).hexdigest() == "c5c72042c26a80f60e6b10b7e2484c4406fb48cb51d2aed01247b5fbde5f553a":
            data = data.replace(b"#goto _END", b"; Missing source label: resume on next line")
        try:
            code, errors, counts, labels, links = compile_script(read_text(data), mode, titles, start, sound.command, width)
        except UnicodeDecodeError:
            issue(name, None, "encoding", "剧本不是合法 UTF-8")
            continue
        patches["script/" + name[:-4] + ".txt"] = code.encode("utf-8-sig")
        total.update(counts)
        issues.extend(dict(file=name, **entry) for entry in errors)
        for line, cmd, target in links:
            available = labels if cmd in {"if", "goto"} else scripts
            if target not in available:
                issue(name, line, cmd, "跳转目标不存在或大小写不一致 " + target)
    if sound.variants and not issues:
        patches["se/se.pak"] = sound.build()
    digest = sha256()
    for path, data in sorted([("gameconfig.txt", config)] + [("script/" + n, d) for n, d in files.items()]):
        digest.update(path.encode("utf-8") + b"\0" + sha256(data).digest())
    report = dict(tool="PyMO Legacy Converter", version=VERSION, title=settings.get("gametitle", ""),
                  platform=settings.get("platform", ""), dialect=mode, startscript=start,
                  script_files=len(scripts), script_set_sha256=digest.hexdigest(),
                  command_counts=dict(sorted(total.items())), issues=issues,
                  status="needs_review" if issues else "static_checks_passed")
    return report, patches


def save_new(path, data):
    # Stage all bytes before publishing. Hard-link creation refuses any existing
    # destination, including one created by a concurrent invocation.
    with TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder) / "completed"
        temp.write_bytes(data)
        os.link(temp, path)


def run(source, report_path=None, patch_path=None, *, password=None):
    for dest in (report_path, patch_path):
        if dest and (dest.exists() or (source.is_dir() and source.resolve() in dest.resolve().parents)):
            raise ValueError("输出须位于原游戏外，且文件名未被占用 " + str(dest))
    if report_path and patch_path and report_path.resolve() == patch_path.resolve():
        raise ValueError("报告与补丁需要不同的输出路径")
    report, patches = analyze(source, password)
    if report_path:
        save_new(report_path, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode())
    if patch_path and not report["issues"]:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for path, data in patches.items():
                archive.writestr(path, data)
        save_new(patch_path, buffer.getvalue())
    return report


def main():
    parser = argparse.ArgumentParser(description="PyMO Legacy Converter · 旧版 MO 剧本转换")
    parser.add_argument("source", type=Path, help="游戏目录或包含一个游戏的 ZIP")
    parser.add_argument("--report", type=Path, help="另存 JSON 核对报告")
    parser.add_argument("--patch", type=Path, help="全部静态检查通过后导出剧本补丁 ZIP")
    parser.add_argument("--ask-password", action="store_true", help="提示输入 ZIP 解压密码")
    args = parser.parse_args()
    try:
        import getpass
        password = getpass.getpass("ZIP 解压密码：").encode() if args.ask_password else None
        report = run(args.source, args.report, args.patch, password=password)
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
