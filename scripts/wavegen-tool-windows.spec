from importlib.metadata import Distribution, distribution
from pathlib import Path
import sys
import sysconfig
import tomllib

from packaging.requirements import Requirement

from PyInstaller.building.api import COLLECT, EXE, PYZ
from PyInstaller.building.build_main import Analysis
from PyInstaller.utils.hooks import collect_submodules, copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable,
    VarFileInfo, VarStruct, VSVersionInfo,
)

root = Path(SPECPATH).parent.resolve()
icon = root / "desktop/assets/wavegen-icon.ico"
project_version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]

# SPECPATH is not necessarily on sys.path when PyInstaller executes a spec.
sys.path.insert(0, str(root / "scripts"))
try:
    from release_artifacts import installed_project_metadata
finally:
    sys.path.pop(0)

project_metadata = installed_project_metadata(Path(sysconfig.get_path("purelib")), project_version)
version_fields = tuple(map(int, project_version.split("."))) + (0,)

# Collect the installed backend implementation PyVISA imports by name.
visa_imports = collect_submodules(
    "pyvisa_py", filter=lambda name: "testsuite" not in name.split(".")
) + ["pyvisa.ctwrapper", "psutil", "ifaddr"] + collect_submodules("zeroconf", filter=lambda name: "tests" not in name.split("."))
server_imports = [
    "uvicorn.logging", "uvicorn.loops.auto", "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.auto", "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on",
]
# The snapshot may already contain setuptools-generated src/*.egg-info.
# Do not let importlib.metadata's search order choose that instead of the
# installed distribution's dist-info. Preserve recursive dependency metadata.
metadata = [(str(project_metadata), project_metadata.name)]
for raw in Distribution.at(project_metadata).requires or ():
    requirement = Requirement(raw)
    if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
        metadata.extend(copy_metadata(requirement.name, recursive=True))
for dependency in ("fastapi", "uvicorn", "pyinstaller"):
    metadata.extend(copy_metadata(dependency, recursive=dependency != "pyinstaller"))

# Preserve the bootloader exception alongside the frozen executables.
pyinstaller = distribution("pyinstaller")
for entry in pyinstaller.files:
    if entry.name == "COPYING.txt":
        metadata.append((str(pyinstaller.locate_file(entry)), "third_party/PyInstaller"))
        break
else:
    raise SystemExit("The installed PyInstaller license is missing.")

python_license = next(
    (Path(sys.base_prefix) / name for name in ("LICENSE.txt", "LICENSE")
     if (Path(sys.base_prefix) / name).is_file()),
    None,
)
if python_license is None:
    raise SystemExit("Missing license from the installed Python runtime.")
metadata.append((str(python_license), "third_party/Python"))

# Read product resources from the same source tree as the entry scripts.
def source_data(package, directories):
    base = root / "src" / package
    data = []
    for directory in directories:
        for file in sorted((base / directory).iterdir()):
            if file.is_file() and file.name not in {"wavegen-icon.ico", "wavegen-icon.png"}:
                data.append((str(file), f"{package}/{directory}"))
    return data


static = source_data("wavegen_tool_webui", ("static", "static/help"))
static.extend((str(icon.with_suffix(suffix)), "wavegen_tool_webui/static")
              for suffix in (".ico", ".png"))
cli_help = source_data("wavegen_tool_cli", ("help",))

def executable(role, name, imports, data, *, hide_console=None):
    analysis = Analysis(
        [str(root / "scripts" / "windows_entries" / f"{role}.py")],
        pathex=[str(root / "src")],
        hiddenimports=imports,
        module_collection_mode={"zeroconf": "py"},
        datas=data,
    )
    info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=version_fields, prodvers=version_fields),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("FileDescription", "Wavegen Tool"),
                StringStruct("FileVersion", project_version),
                StringStruct("OriginalFilename", name + ".exe"),
                StringStruct("ProductName", "Wavegen Tool"),
                StringStruct("ProductVersion", project_version),
            ])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )
    icon_options = {"icon": str(icon)} if role in {"cli", "launcher"} else {}
    exe = EXE(
        PYZ(analysis.pure), analysis.scripts,
        exclude_binaries=True, name=name, contents_directory="_internal",
        console=True, hide_console=hide_console, version=info, **icon_options,
    )
    return exe, analysis


cli, cli_data = executable("cli", "wavegen-tool", visa_imports, cli_help + metadata)
launcher, launcher_data = executable(
    "launcher", "wavegen-tool-webui-launcher", [], static, hide_console="hide-early"
)
host, host_data = executable(
    "host", "wavegen-tool-webui-host", visa_imports + server_imports, static + metadata
)

COLLECT(
    cli, launcher, host,
    cli_data.binaries, cli_data.datas,
    launcher_data.binaries, launcher_data.datas,
    host_data.binaries, host_data.datas,
    name="wavegen-tool", upx=False,
)
