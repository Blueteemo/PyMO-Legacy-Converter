from pathlib import Path
from tempfile import TemporaryDirectory
import shutil, zipapp, zipfile,sys,subprocess
root = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1]) if len(sys.argv) > 1 else root / 'dist'
out.mkdir(parents=True, exist_ok=True)
with TemporaryDirectory() as tmp:
    stage=Path(tmp)
    for n in ['rules','legacy_converter','soundbank','desktop']:
        shutil.copyfile(root/(n+'.py'), stage/(n+'.py'))
    (stage/'__main__.py').write_text('import sys\nif len(sys.argv) == 1:\n    from desktop import main\nelse:\n    from legacy_converter import main\nsys.exit(main())\n')
    app=stage.parent/(stage.name+'-converter.pyz')
    zipapp.create_archive(stage,app,interpreter='/usr/bin/env python3',compressed=True)
    subprocess.run([sys.executable,str(app),str(root/'example-mo2'),'--patch',str(stage/'example.zip')],stdout=subprocess.DEVNULL,check=True)
    assert (stage/'example.zip').is_file()
    for platform,extension in [('Windows','pyzw'),('Linux','pyz')]:
        target = out / f'PyMO-Legacy-Converter-{platform}-Python.zip'
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(app,'PyMO Legacy Converter.'+extension)
            line='安装自带 Tk 的 Python 3.9 或以上，双击 PyMO Legacy Converter.pyzw。' if platform=='Windows' else '安装 Python 3.9 或以上及 Tk，运行 python3 "PyMO Legacy Converter.pyz"。'
            z.writestr('使用说明.txt',line+'\n选择原游戏目录或 ZIP，选择游戏外的保存位置，点击「转换并导出补丁」。将补丁解压覆盖到游戏副本。\n')
    app.unlink()
