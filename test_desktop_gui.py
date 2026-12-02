"""Display-dependent GUI acceptance check, run as a script on each desktop OS."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import zipfile


def main():
    from desktop import ConverterWindow, tk
    root = tk.Tk()
    try:
        with TemporaryDirectory() as temp:
            gui = ConverterWindow(root)
            gui.select(str(Path(__file__).with_name("example-mo2").absolute()))
            gui.output.set(temp)
            gui.convert_button.invoke()
            deadline = time.monotonic() + 30
            while gui.busy and time.monotonic() < deadline:
                root.update()
                time.sleep(0.02)
            assert not gui.busy and gui.last_folder, gui.status.get()
            with zipfile.ZipFile(gui.last_folder / "PyMO补丁.zip") as patch:
                assert patch.testzip() is None and "gameconfig.txt" in patch.namelist()
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
