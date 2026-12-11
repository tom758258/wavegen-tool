# Windows 桌面版與打包

[English](windows-packaging.md)

## 在 Windows 執行

將 Windows x64 ZIP 完整解壓縮至同一個資料夾，再開啟 **Wavegen Tool.exe**。
解壓縮後的程式可直接在 Windows 執行，無需另裝 Python 或 Node.js。套件也包含
命令列工具 `wavegen-tool.exe`，以及可用系統瀏覽器開啟 WebUI 的
`wavegen-tool-webui-launcher.exe`。請將 `wavegen-tool-webui-host.exe` 和共用的
`_internal` 資料夾與這些程式留在一起。每個桌面程式或啟動器工作階段各自管理
自己的本機 WebUI Host。

桌面版優先嘗試連接埠 8030，再依序嘗試至 8129。若要指定固定連接埠，請在
PowerShell 執行 `& './Wavegen Tool.exe' --port 8031`。瀏覽器啟動器也可在視窗內
選擇連接埠。桌面版的 Wavegen Tool 選單可以重新開啟視窗、在離開時中斷後返回
操作，或重試關閉。在 Windows 上，若顯示程序意外關閉，可用 Wavegen 系統匣
圖示執行這些動作。離開儀器前請先確認所有輸出警告。若啟動時未能驗證 Host 身分，請重試安全關閉後重新啟動；未驗證的 Host 不允許返回操作。

Dry-run 和 Sim 可在無儀器時使用。若要操作實體儀器，請明確選取資源並遵循
[WebUI 使用指南](webui/USER_GUIDE.zh-TW.md)。使用系統 VISA 時，需另行安裝供應商
的執行環境。隨附的 `@py` 後端支援已開放的 TCPIP/LAN 連線，實機 USB 操作須使用
系統 VISA。英文與繁體中文說明可離線閱讀。

## 從原始碼建置

在 Windows x64 安裝含 Tcl/Tk 的 64 位元 Python 3.13、Node.js 22.12 或更新的 22.x
版本，以及 uv。從儲存庫根目錄執行：

```powershell
uv sync --python 3.13 --all-extras --locked --link-mode=copy
npm --prefix desktop ci
npm --prefix desktop start
```

從原始碼啟動桌面版時預設使用 `.venv` 的 Python。若要使用已安裝此工作副本及
`webui` 選用依賴的其他直譯器，請將 `WAVEGEN_DESKTOP_PYTHON` 設為該直譯器的
完整路徑。若要指定連接埠，請執行 `npm --prefix desktop start -- --port 8031`。

| 從儲存庫根目錄執行 | 輸出 |
| --- | --- |
| `./scripts/build_windows_bundle.ps1` | `dist/wavegen-tool/`，包含三個 Python 執行檔及共用的 `_internal` |
| `./scripts/build_desktop.ps1` | `dist/desktop/win-unpacked/`，包含 Electron 與共用的 Windows 套件 |
| `./scripts/build_release.ps1` | `release/<version>/`，包含 Windows x64 ZIP、wheel、原始碼套件及 `checksums.txt` |
| `./scripts/release-acceptance.ps1` | 發行檔案及 `.tmp_tests/packaging-acceptance.json` |

每次建置發行檔案都使用新的 `release/<version>/` 目錄，ZIP 解壓縮後的根目錄為
`wavegen-tool-<version>/`。完整驗收從乾淨且已提交的工作
副本開始，一次完成建置，在各自隔離的環境中安裝 wheel 與原始碼套件，從含空格與
非 ASCII 字元的路徑測試解壓縮的 Windows 執行檔，並執行無硬體測試。
隨 Windows 程式保留聲明與授權檔案，並以 `checksums.txt` 的 SHA-256 核對交付檔案。

## 在 Windows 實機檢查

使用同一提交的套件，開啟解壓縮的 Electron 桌面版和瀏覽器啟動器。檢查視窗與
工作列圖示在一般和較高顯示縮放下的效果，調整視窗大小，切換外觀與語言，並
開啟兩種語言的離線說明。執行一次 Dry-run 和一次 Sim 操作。開啟模擬輸出以
檢查離開警告，返回操作後再關閉模擬輸出並離開。確認自有 Host 的連接埠已關閉。
以已被佔用的固定連接埠啟動，確認程式顯示失敗。請在 Sim 或 Dry-run 模式下
執行這些檢查，並保持實體儀器未連線。

GitHub Actions 的 **Build Windows** 可手動執行。選擇 `build_mode`（`bundle`、
`desktop`、`release` 或 `release-acceptance`），預設為 `release`。
`create_draft` 預設關閉。建立草稿須在 `main` 上明確選擇、使用
`release-acceptance` 模式，且同一提交與相同檔案雜湊的完整驗收報告均通過。
正式發布前請完成 Windows 實機檢查；正式發布需另外執行。
