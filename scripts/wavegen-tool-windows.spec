from importlib.metadata import distribution, version
from pathlib import Path
import sys

from PyInstaller.building.api import COLLECT, EXE, PYZ
from PyInstaller.building.build_main import Analysis
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable,
    VarFileInfo, VarStruct, VSVersionInfo,
)

root = Path(SPECPATH).parent.resolve()
icon = root / "desktop/assets/wavegen-icon.ico"
project_version = version("wavegen-tool")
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
metadata = copy_metadata("wavegen-tool", recursive=True)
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

static = collect_data_files(
    "wavegen_tool_webui", includes=["static/*", "static/help/*"],
    excludes=["static/wavegen-icon.ico", "static/wavegen-icon.png"],
)
static.extend((str(icon.with_suffix(suffix)), "wavegen_tool_webui/static")
              for suffix in (".ico", ".png"))
cli_help = collect_data_files("wavegen_tool_cli", includes=["help/**"])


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
