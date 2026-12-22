[English](README.md)

# Wavegen Tool

Wavegen Tool 是以安全為優先的 Python 工具，透過 VISA 識別並控制明確選擇的
波形產生器。單一發行套件提供可重複使用的 Core 套件、Direct CLI 與本機
Worker 控制介面。[本機 WebUI](docs/webui/README.zh-TW.md) 可透過選用的
`webui` extra 使用。

**實機安全：** Core 檢查偵測到的儀器身分、所選 Resource、Backend、型號
支援、通道及請求的操作。實機操作採 fail-closed（預設拒絕）。

- 設定完成後所選輸出保持 OFF；啟用輸出一律需要明確命令。
- 一般儀器控制不會重設儀器或自動選擇 VISA Resource。
- 另有明確啟動的 Real Live Full 驗證 Suite，屬於下文說明的有界限重設例外。

## 功能特性

- 精確識別 Keysight/Agilent 型號及已註冊能力
- 無硬體的 dry-run SCPI 規劃與具狀態的記憶體內模擬器
- 靜態 sine（正弦波）、square（方波）、ramp（斜波）、triangle（三角波）、
  pulse（脈衝）、DC、noise（雜訊）及 PRBS 波形
- 受支援的 AM、FM、PM、FSK、BPSK、PWM 及 Sum 組態
- Counted Burst、Gated Burst、線性／對數掃頻及 List Sweep
- [Basic Workflows](docs/cli/README.zh-TW.md#basic-workflows基本工作流程)，
  提供定時輸出、振幅漸變、輸出循環、波形 Sequence、頻率步進及預設組態
- 具名任意波形 CSV 上傳、播放、原生 Sequence 及所選通道的揮發性記憶體管理
- 所選通道的狀態、輸出設定、輸出控制與有界限的錯誤佇列讀取
- 透過已允許的 VISA Backend 明確使用 USB 或 TCPIP/LAN Product Live
- 可供人員閱讀及 JSON 格式的 Direct CLI 輸出；僅限 loopback 的 Worker
  生命週期及儀器命令
- 選用本機 WebUI 提供通道控制、指令工作區、狀態、明確輸出與觸發操作，
  有限工作流程與軟體序列，以及工作階段內的結果

確切命令、參數、安全規則及實用範例請參閱 [CLI 指南](docs/cli/README.zh-TW.md)。

### 支援型號

| 型號 | 通道數 | Dry-run | 模擬器 | Product Live |
| --- | ---: | ---: | ---: | ---: |
| Keysight/Agilent 33510B | 2 | 是 | 是 | 是 |
| Keysight/Agilent 33512B | 2 | 是 | 是 | 是 |
| Keysight/Agilent 33521B | 1 | 是 | 是 | 是 |

三種型號皆依其儀器能力支援 Product Live：33510B 不支援任意波形，單通道
33521B 不支援雙通道操作。33512B 僅透過 `system` Backend 支援 Product
Live，不支援 `@py`。型號、傳輸、Backend 與功能邊界以
[支援型號矩陣](docs/core/supported-models.zh-TW.md) 為準。

## 專案結構

```text
desktop/               Electron shell 與自有 Host 整合
src/
  wavegen_tool_core/   身分、能力、驗證、SCPI、VISA、安全
  wavegen_tool_cli/    Direct CLI 與本機 Worker
  wavegen_tool_webui/  本機 WebUI Adapter 與靜態資產
docs/
  core/                Core 與型號支援文件
  cli/                 CLI 與 Worker 使用方式
  contracts/           CLI JSON/JSONL 與 Worker／Orchestrator 合約
  architecture/        專案架構
  webui/               WebUI 與 Desktop 文件
  help/                離線 Help 來源
scripts/               選用的驗證、Help 與封裝工具
tests/                 無硬體 Core、CLI、Worker 與腳本測試
```

Core 不匯入 CLI 或 WebUI。Adapter 透過 Core 取得儀器命令、型號專屬決策、
能力與安全檢查。
正式安裝套件可獨立運作。`scripts/` 中的驗證工具與外部量測設備均為選用。

## 主要依賴

| 元件 | 用途 |
| --- | --- |
| Python 3.10+ | 執行應用程式與貢獻者命令 |
| PyVISA（`pyvisa`） | VISA 通訊所需的 Python 依賴套件 |
| System VISA 執行環境（例如 Keysight IO Libraries Suite） | 文件所述預設實機途徑（`--backend system`）所需的外部執行環境，不隨套件提供 |
| PyVISA-py（`pyvisa-py`）、`psutil` 與 `zeroconf` | 皆為必要的 Python 依賴套件。PyVISA-py 供 `--backend @py` 經 TCPIP／LAN 使用；`psutil` 與 `zeroconf` 供網路探索使用 |
| `uv` | 在文件所述的貢獻者工作流程中管理鎖定的環境 |
| pytest、Ruff 與 build | 由專案的開發依賴提供 |
| FastAPI、Pydantic 與 Uvicorn | 包含於選用的 `webui` extra |

根目錄的 [pyproject.toml](pyproject.toml) 是唯一的發行套件及 console
entry point 定義。

## 安裝

從專案根目錄安裝已鎖定版本的貢獻者環境：

```powershell
uv sync --all-extras --locked --link-mode=copy
uv run wavegen-tool --help
```

鎖定的環境包含 `pyvisa-py`、`psutil` 與 `zeroconf`，即 `@py` Backend 與
網路探索所需的必要依賴，不需另行安裝。

### VISA Backend

| Backend | USB Product Live | TCPIP/LAN Product Live |
| --- | --- | --- |
| `system`（預設） | 是 | 是 |
| `@py` | 否 | 是，33512B 除外 |
| `@bt` | 否 | 否 |

預設 `--backend system` 明確選用 IVI（`@ivi`）；`--backend @py` 明確選用
PyVISA-py。Backend 載入失敗時不會自動切換。`PYVISA_LIBRARY` 無法覆寫
Wavegen 選用的 wrapper 或程式庫路徑。
安裝 Backend 不會擴大 Product Live 範圍。

參閱 [CLI 安裝與安全](docs/cli/README.zh-TW.md#安裝與呼叫)。

## 快速開始

離線使用指南：

```powershell
uv run wavegen-tool user-guide --lang en
uv run wavegen-tool user-guide --lang zh-TW
```

已安裝的 Python CLI 可直接使用 `wavegen-tool user-guide --lang zh-TW`；
Windows 可攜版則於解壓縮目錄執行 `.\wavegen-tool.exe user-guide --lang zh-TW`。

不接觸硬體，檢查已註冊 Profile：

```powershell
uv run wavegen-tool capabilities --model keysight-33521b --json
```

不執行 VISA I/O，預覽 sine 波形設定：

```powershell
uv run wavegen-tool configure-sine `
  --dry-run `
  --model keysight-33521b `
  --frequency-hz 1000 `
  --amplitude-vpp 0.1
```

在記憶體內模擬器執行相同組態：

```powershell
uv run wavegen-tool configure-sine `
  --simulate `
  --model keysight-33521b `
  --frequency-hz 1000 `
  --amplitude-vpp 0.1
```

安裝 VISA 執行環境後，明確列出 Backend 回報的 Resource，而不開啟儀器工作階段：

```powershell
uv run wavegen-tool list-resources --backend system
```

選用的 `--live-only` 探索模式**確實會**開啟符合條件的 Resource 並查詢
`*IDN?`。列出 Resource 或取得 IDN 回應皆不會自動授予 Product Live
控制權限。參閱 [Resource 列出](docs/cli/README.zh-TW.md#visa-resource-列出)。

**實機操作與安全**

- dry-run 與模擬不使用硬體，不等於實機驗證。
- Direct CLI Live 需要操作人員提供 `--resource` 或由操作人員設定
  `WAVEGEN_TOOL_RESOURCE`。
- Worker Live 及實機驗證腳本需要明確的 Resource 引數。
- 訊號設定後保持 OFF，直到另行執行 `output --state on`。

### WebUI Launcher

從儲存庫根目錄啟動本機 WebUI，並以系統預設瀏覽器開啟：

```powershell
uv run --locked --extra webui wavegen-tool-webui-launcher
```

Launcher 需要 Tk，管理自己的 loopback Host（預設從連接埠 8030 搜尋），
確認 Host 身分後才開啟瀏覽器，並保留小型控制視窗。關閉瀏覽器不會關閉
Launcher。生命週期細節請見
[WebUI / Desktop 技術文件](docs/webui/README.zh-TW.md)。

### WebUI Server

不使用 Tk，直接啟動伺服器：

```powershell
uv run --locked --extra webui wavegen-tool-webui --port 8030
```

直接伺服器僅綁定 `127.0.0.1`，指定連接埠被占用時不會搜尋其他連接埠，
由操作人員自行管理程序，Launcher 不會接管。

### Desktop 開發模式

安裝 Python 環境後，從儲存庫根目錄啟動 Electron Desktop：

```powershell
Set-Location .\desktop
npm ci
npm start
```

`npm ci` 依 lockfile 安裝 Desktop 依賴，`npm start` 啟動 Electron；
Electron 使用既有 WebUI 與自己的私有 Host，WebUI 本身無須另外建立 npm
前端建置流程。Desktop 預設使用專案 `.venv` 的 Python，或將
`WAVEGEN_DESKTOP_PYTHON` 設為已安裝此工作副本及 `webui` 選用依賴的其他
直譯器。指定固定連接埠時，在 `npm start` 後加上 `-- --port 8031`。
執行後續根目錄指令前，請先回到儲存庫根目錄。Desktop 開發採用專案現有
Node.js 22.x 且至少 22.12 的環境基準。

| 介面 | Python | Node.js / npm | 其他需求 |
| --- | --- | --- | --- |
| CLI 原始碼 | 需要 | 不需要 | CLI 相關依賴 |
| WebUI Server | 需要 | 不需要 | `webui` extra |
| WebUI Launcher | 需要 | 不需要 | `webui` extra、Tk |
| Desktop 原始碼 | 需要 | 需要 | WebUI 環境及 Electron |
| Windows Desktop 發行版 | 不需另裝 | 不需另裝 | 完整解壓縮 ZIP |

專案需要 Python 3.10 或更新版本；下方含 Tcl/Tk 的 64 位元 Python 3.13
是 Windows 發行建置需求，不是一般使用者的最低需求。實機 VISA Backend
依上方 Backend 表格處理。

### Windows Desktop

前往 [GitHub Releases](https://github.com/tom758258/wavegen-tool/releases)，
選擇所需版本，從 **Assets** 下載 `wavegen-tool-<version>-windows-x64.zip`。
使用同一版本的 `checksums.txt` 核對 ZIP 的 SHA-256。

將 Windows x64 ZIP 完整解壓縮至同一個資料夾，再開啟 **Wavegen Tool.exe**。
解壓縮後的程式可直接在 Windows 執行，無需另裝 Python 或 Node.js。
隨附程式、連接埠設定與工作階段行為請見
[WebUI / Desktop 技術文件](docs/webui/README.zh-TW.md#windows-desktop)，
操作說明請見 [WebUI / Desktop 使用指南](docs/webui/USER_GUIDE.zh-TW.md)。

## 建置

建置既有的 Python wheel 與原始碼發行套件（不是獨立 Windows 執行檔或
Desktop 應用程式）：

```powershell
uv run python -m build
```

產物寫入 `dist/`。使用根目錄 `pyproject.toml` 及其 `setuptools` 建置
Backend，不另行定義元件套件。

### 版本化 Windows 發行

在 Windows x64 安裝含 Tcl/Tk 的 64 位元 Python 3.13、Node.js 22.12 或更新的
22.x 版本，以及 uv。從儲存庫根目錄執行
`uv sync --python 3.13 --all-extras --locked --link-mode=copy` 與
`npm --prefix desktop ci` 準備發行環境。從原始碼啟動 Desktop 進行開發，
請見上方 [Desktop 開發模式](#desktop-開發模式)。

| 從儲存庫根目錄執行 | 輸出 |
| --- | --- |
| `./scripts/build_windows_bundle.ps1` | `dist/wavegen-tool/`，包含三個 Python 執行檔及共用的 `_internal` |
| `./scripts/build_desktop.ps1` | `dist/desktop/win-unpacked/`，包含 Electron 與共用的 Windows 套件 |
| `./scripts/build_release.ps1` | `release/<version>/`，包含 Windows x64 ZIP、wheel、原始碼套件及 `checksums.txt` |
| `./scripts/release-acceptance.ps1` | `.tmp_tests/release_acceptance/run-*/`，內含 `release/<version>/`、`report.json` 及 `summary.md` |

每次建置發行檔案都使用新的 `release/<version>/` 目錄，發行 ZIP 解壓縮後的
根目錄為 `wavegen-tool-<version>/`。正式驗收每次都在當次執行完整無硬體
測試套件，並從綁定已查核乾淨 HEAD 的來源快照建置一次；前置需求、驗收
流程、報告、手動 Build Windows workflow 與草稿條件請見
[測試指引（Testing Guidelines）](docs/testing-guidelines.md#release-acceptance)。

## 測試

執行無硬體專案測試與原始碼 lint 檢查：

```powershell
uv run python -m pytest -q -rs -p no:cacheprovider --basetemp .tmp_tests/readme-pytest
uv run python -m ruff check src tests
```

`frontend_node` 測試需要 Node.js；無 Node.js 時會被跳過，該次執行並未
涵蓋這些測試。變更時應選擇的重點檢查請參閱
[測試指引（Testing Guidelines）](docs/testing-guidelines.md)。
Windows 貢獻者亦可執行無硬體 CLI Preflight：

```powershell
.\scripts\preflight-cli.ps1 -Target all
```

另行啟動的 Real Live Full Suite **不是**預設測試；實機驗證需要操作人員
明確提供 Resource，並遵循
[參與貢獻（Contributing Guide）](docs/CONTRIBUTING.md#real-instrument-validation-workflow)
的程序。正式發布前請完成 Windows 原生複核與正式發行驗收，詳見
[測試指引（Testing Guidelines）](docs/testing-guidelines.md#release-acceptance)；
GitHub Actions 的 **Build Windows** 可手動執行。

## 文件

- [變更紀錄（Changelog）](CHANGELOG.md)
- [Core 技術文件](docs/core/README.zh-TW.md)
- [Core 整合介面](docs/core/integration.zh-TW.md)
- [支援型號](docs/core/supported-models.zh-TW.md)
- [CLI 使用指南](docs/cli/USER_GUIDE.zh-TW.md)
- [CLI 技術文件](docs/cli/README.zh-TW.md)
- [WebUI / Desktop 技術文件](docs/webui/README.zh-TW.md)
- [WebUI / Desktop 使用指南](docs/webui/USER_GUIDE.zh-TW.md)
- [WebUI 變更規則（Web UI Change Rules）](docs/webui/web-ui-change-rules.md)
- [專案架構（Monorepo Layout）](docs/architecture/monorepo-layout.md)
- [公開合約（Public Contracts）](docs/contracts/)
- [Wavegen CLI JSON / JSONL 合約](docs/contracts/wavegen-cli-jsonl-contract.md)
- [Wavegen Worker 合約](docs/contracts/wavegen-worker-contract.md)
- [Wavegen Orchestrator 工作流程](docs/contracts/wavegen-orchestrator-workflows.md)
- [Wavegen WebUI API 合約](docs/contracts/wavegen-webui-api-contract.md)
- [Common CLI JSON / JSONL 合約](docs/contracts/common-cli-jsonl-contract.md)
- [Common Worker Protocol](docs/contracts/common-worker-protocol.md)
- [Common Orchestrator 工作流程](docs/contracts/common-orchestrator-workflows.md)
- [Common 串流擴充（Common Streaming Extension）](docs/contracts/common-streaming-extension.md)
- [Help 維護（Help Maintenance）](docs/help/README.md)
- [測試指引（Testing Guidelines）](docs/testing-guidelines.md)
- [參與貢獻（Contributing Guide）](docs/CONTRIBUTING.md)
- [Agent 指示（AGENTS.md）](AGENTS.md)

## 參與貢獻

請先閱讀 [參與貢獻（Contributing Guide）](docs/CONTRIBUTING.md)。
一般變更採用重點無硬體檢查。涉及實機的變更需另行明確同意驗證，並依規定
處理私人驗證證據。

## 授權與免責聲明

本專案採用 MIT License。詳見 [LICENSE](LICENSE)。
隨附的第三方授權聲明請參閱
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)。

應用程式圖示：Wavegen Tool 應用程式圖示使用 ChatGPT 中的 OpenAI 圖像生成功能產生，
並由專案維護者審閱及選定。

本專案是獨立且非官方的專案，未與支援之儀器製造商或 vendor 建立從屬、
背書或贊助關係。

Wavegen Tool 所提及的所有製造商名稱、產品名稱、型號名稱與商標，其權利
均歸各自權利人所有。

使用者需自行遵守支援之 vendor 所適用的軟體、driver、儀器與文件授權
條款。

硬體操作需要適當的儀器、連接負載／DUT 安全預防措施及明確授權。離線結果
不證明實體硬體支援。
