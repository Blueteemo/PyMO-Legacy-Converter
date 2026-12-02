"""PyMO Legacy Converter desktop interface."""
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, simpledialog, ttk
from tkinter import font as tkfont

from legacy_converter import ArchivePassword, VERSION, run


class ConverterWindow:
    def __init__(self, root):
        self.root = root
        root.title(f"PyMO Legacy Converter {VERSION}")
        root.geometry("780x510")
        root.minsize(660, 455)
        self.source = tk.StringVar()
        self.output = tk.StringVar()
        self.status = tk.StringVar(value="请选择游戏目录或游戏 ZIP。")
        self.summary = tk.StringVar()
        self.events = queue.Queue()
        self.busy = False
        self.last_folder = None

        base = ttk.Frame(root, padding=(22, 18))
        base.pack(fill="both", expand=True)
        base.columnconfigure(0, weight=1)
        base.rowconfigure(6, weight=1)
        self.heading = tkfont.nametofont("TkDefaultFont").copy()
        self.heading.configure(size=18, weight="bold")
        ttk.Label(base, text="PyMO 旧版剧本转换", font=self.heading).grid(row=0, column=0, sticky="w")
        ttk.Label(base, text="将 MO1、MO2 游戏脚本转换为标准 PyMO 格式。").grid(row=1, column=0, sticky="w", pady=(4,14))
        source_row = ttk.LabelFrame(base, text="游戏来源", padding=9)
        source_row.grid(row=2, column=0, sticky="ew")
        source_row.columnconfigure(0, weight=1)
        ttk.Entry(source_row, textvariable=self.source, state="readonly").grid(row=0, column=0, sticky="ew")
        self.folder_button = ttk.Button(source_row, text="选文件夹…", command=self.pick_folder)
        self.zip_button = ttk.Button(source_row, text="选 ZIP…", command=self.pick_zip)
        self.folder_button.grid(row=0, column=1, padx=(8,4))
        self.zip_button.grid(row=0, column=2)
        output_row = ttk.LabelFrame(base, text="保存位置", padding=9)
        output_row.grid(row=3, column=0, sticky="ew", pady=(8,0))
        output_row.columnconfigure(0, weight=1)
        ttk.Entry(output_row, textvariable=self.output, state="readonly").grid(row=0,column=0,sticky="ew")
        self.output_button = ttk.Button(output_row, text="选择位置…", command=self.pick_output)
        self.output_button.grid(row=0,column=1,padx=(8,0))
        commands = ttk.Frame(base)
        commands.grid(row=4,column=0,sticky="ew",pady=(12,7))
        self.convert_button = ttk.Button(commands, text="转换并导出补丁", command=lambda: self.start(True))
        self.check_button = ttk.Button(commands, text="仅检查", command=lambda: self.start(False))
        self.open_button = ttk.Button(commands, text="打开结果文件夹", command=self.open_result)
        self.convert_button.pack(side="left")
        self.check_button.pack(side="left",padx=6)
        self.open_button.pack(side="right")
        ttk.Label(base,textvariable=self.summary,wraplength=650).grid(row=5,column=0,sticky="w",pady=(1,5))
        panel = ttk.Frame(base)
        panel.grid(row=6,column=0,sticky="nsew")
        panel.rowconfigure(0,weight=1)
        panel.columnconfigure(0,weight=1)
        self.table = ttk.Treeview(panel, columns=("file","line","command","reason"),show="headings",height=5)
        for key, title, width in [("file","剧本",130),("line","行",46),("command","指令",110),("reason","需要核对的原因",280)]:
            self.table.heading(key,text=title)
            self.table.column(key,width=width,minwidth=36,stretch=key in ("file","reason"))
        scroll = ttk.Scrollbar(panel,orient="vertical",command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.grid(row=0,column=0,sticky="nsew")
        scroll.grid(row=0,column=1,sticky="ns")
        ttk.Label(base,textvariable=self.status,wraplength=640).grid(row=7,column=0,sticky="w",pady=(9,0))
        self.refresh()

    def refresh(self):
        for widget in (self.folder_button, self.zip_button, self.output_button):
            widget.state(["disabled" if self.busy else "!disabled"])
        ready = self.source.get() and self.output.get() and not self.busy
        for widget in (self.convert_button,self.check_button):
            widget.state(["!disabled" if ready else "disabled"])
        self.open_button.state(["!disabled" if self.last_folder and not self.busy else "disabled"])

    def select(self, value):
        if not value:
            return
        path = Path(value)
        self.source.set(str(path))
        if not self.output.get():
            self.output.set(str(path.parent))
        self.last_folder = None
        self.summary.set("")
        self.table.delete(*self.table.get_children())
        self.status.set("准备就绪。结果将保存到一个新的子文件夹。")
        self.refresh()

    def pick_folder(self):
        self.select(filedialog.askdirectory(parent=self.root,title="选择包含 gameconfig.txt 的游戏目录"))

    def pick_zip(self):
        self.select(filedialog.askopenfilename(parent=self.root,title="选择游戏 ZIP",filetypes=[("ZIP","*.zip"),("全部文件","*")]))

    def pick_output(self):
        value = filedialog.askdirectory(parent=self.root,title="选择结果保存位置")
        if value:
            self.output.set(value)
            self.refresh()

    def start(self, export, password=None):
        if self.busy or not self.source.get():
            return
        source = Path(self.source.get())
        parent = Path(self.output.get())
        self.busy = True
        self.last_folder = None
        self.summary.set("")
        self.table.delete(*self.table.get_children())
        self.status.set("正在读取并检查脚本…")
        self.refresh()

        def worker():
            folder = None
            try:
                if source.is_dir() and (source.resolve() == parent.resolve() or source.resolve() in parent.resolve().parents):
                    raise ValueError("请选择游戏目录以外的保存位置。")
                stem = source.stem if source.is_file() else source.name
                base = stem + "-PyMO"
                index = 1
                while True:
                    dest = parent / (base if index == 1 else f"{base}-{index}")
                    try:
                        dest.mkdir()
                        folder = dest
                        break
                    except FileExistsError:
                        index += 1
                report = run(source, folder / "检查报告.json", folder / "PyMO补丁.zip" if export else None, password=password)
                self.events.put((report, folder, export, None))
            except Exception as exc:
                if folder is not None and not any(folder.iterdir()):
                    folder.rmdir()
                    folder = None
                self.events.put((None, folder, export, exc))

        threading.Thread(target=worker,daemon=True).start()
        self.root.after(65,self.poll)

    def poll(self):
        try:
            report, folder, export, error = self.events.get_nowait()
        except queue.Empty:
            self.root.after(65,self.poll)
            return
        self.busy = False
        self.last_folder = folder
        if isinstance(error, ArchivePassword):
            self.status.set(str(error))
            self.refresh()
            answer = simpledialog.askstring("ZIP 解压密码", str(error), show="*", parent=self.root)
            if answer:
                self.start(export, answer.encode("utf-8"))
            else:
                self.status.set("已取消读取加密 ZIP。")
            return
        if error:
            self.status.set(str(error))
        else:
            issues = report["issues"]
            title = report["title"].split("\\n")[0] or "未命名游戏"
            self.summary.set(f"{title}  ·  {report['dialect'].upper()}  ·  {report['script_files']} 个剧本  ·  入口 {report['startscript']}")
            for item in issues[:500]:
                self.table.insert("", "end", values=(item["file"],item["line"] or "—",item["command"],item["reason"]))
            if issues:
                self.status.set(f"有 {len(issues)} 处待核对。完整记录见「检查报告.json」。")
            elif export:
                self.status.set("补丁已生成。打开结果文件夹，将「PyMO补丁.zip」解压到游戏副本。")
            else:
                self.status.set("静态检查通过。报告已保存，可以导出补丁。")
        self.refresh()

    def open_result(self):
        if self.last_folder:
            if sys.platform == "win32":
                os.startfile(str(self.last_folder))
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open",str(self.last_folder)])


def main():
    root = tk.Tk()
    gui = ConverterWindow(root)
    if len(sys.argv) == 4 and sys.argv[1] == "--test-export":
        import time
        source, destination = map(Path, sys.argv[2:])
        gui.select(str(source.resolve()))
        gui.output.set(str(destination.resolve()))
        gui.convert_button.invoke()
        deadline = time.monotonic() + 60
        while gui.busy and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        root.destroy()
        if gui.busy or not gui.last_folder or not (gui.last_folder / "PyMO补丁.zip").is_file():
            raise SystemExit(1)
        return
    root.mainloop()


if __name__ == "__main__":
    main()
