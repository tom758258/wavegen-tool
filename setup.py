"""Copy the canonical desktop icons into non-editable Python builds."""
from pathlib import Path
from shutil import copyfile

from setuptools import setup
from setuptools.command.build_py import build_py


class BuildPy(build_py):
    def run(self):
        super().run()
        if not self.editable_mode:
            source = Path(__file__).resolve().parent / "desktop" / "assets"
            target = Path(self.build_lib) / "wavegen_tool_webui" / "static"
            target.mkdir(parents=True, exist_ok=True)
            for name in ("wavegen-icon.ico", "wavegen-icon.png"):
                copyfile(source / name, target / name)


setup(cmdclass={"build_py": BuildPy})
