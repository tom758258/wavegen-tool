[English](README.md)

# Wavegen Tool

Wavegen Tool 是以安全為優先的 Python 工具，透過 VISA 識別並控制明確選擇的波形產生器。單一發行套件提供可重複使用的 Core 套件、Direct CLI 與本機 Worker 控制介面。[本機 WebUI](docs/webui/README.zh-TW.md) 可透過選用的 `webui` extra 使用。

**實機安全：** Core 檢查偵測到的儀器身分、所選 Resource、Backend、型號支援、通道及請求的操作。實機操作採 fail-closed（預設拒絕）。

- 設定完成後所選輸出保持 OFF；啟用輸出一律需要明確命令。
- 一般儀器控制不會重設儀器或自動選擇 VISA Resource。
- 另有明確啟動的 Real Live Full 驗證 Suite，屬於下文說明的有界限重設例外。

## 功能特性

- 精確識別 Keysight/Agilent 型號及已註冊能力
- 無硬體的 dry-run SCPI 規劃與具狀態的記憶體內模擬器
- 靜態 sine（正弦波）、square（方波）、ramp（斜波）、triangle（三角波）、pulse（脈衝）、DC、noise（雜訊）及 PRBS 波形
- 受支援的 AM、FM、PM、FSK、BPSK、PWM 及 Sum 組態
- Counted Burst、Gated Burst、線性／對數掃頻及 List Sweep
- [Basic Workflows](docs/cli/README.zh-TW.md#basic-workflows基本工作流程)，提供定時輸出、振幅漸變、輸出循環、波形 Sequence、頻率步進及預設組態
- dry-run 與模擬中的具名任意波形 CSV 上傳、播放、原生 Sequence 及所選通道的揮發性記憶體管理
- 所選通道的狀態、輸出設定、輸出控制與有界限的錯誤佇列讀取
- 透過已允許的 VISA Backend 明確使用 USB 或 TCPIP/LAN Product Live
- 可供人員閱讀及 JSON 格式的 Direct CLI 輸出；僅限 loopback 的 Worker 生命週期及儀器命令
- 選用本機 WebUI 提供通道控制、指令工作區、狀態、明確輸出與觸發操作，有限工作流程與軟體序列，以及工作階段內的結果

確切命令、參數、安全規則及實用範例請參閱 [CLI 指南](docs/cli/README.zh-TW.md)。

### 支援型號

| 型號 | 通道數 | Dry-run | 模擬器 | Product Live |
| --- | ---: | ---: | ---: | ---: |
| Keysight/Agilent 33510B | 2 | 是 | 是 | 否 |
| Keysight/Agilent 33512B | 2 | 是 | 是 | 是 |
| Keysight/Agilent 33521B | 1 | 是 | 是 | 是 |

33510B 為已註冊的無硬體 Profile，另有獨立的貢獻者驗證途徑；並非 Product Live。

Product Live 接收不代表每種命令、Backend 或傳輸方式組合皆已經過獨立硬體驗證。型號、傳輸、Backend 與功能邊界以 [支援型號矩陣](docs/core/supported-models.zh-TW.md) 為準。

## 專案結構

```text
src/
  wavegen_tool_core/   Identity, capabilities, validation, SCPI, VISA, safety
  wavegen_tool_cli/    Direct CLI and local Worker
  wavegen_tool_webui/  Local WebUI adapter and static assets
docs/
  core/                Core and model support documentation
  cli/                 CLI and Worker usage
  contracts/           CLI JSON/JSONL and Worker/orchestrator contracts
  architecture/        專案架構
  webui/               WebUI 與 Desktop 文件
  help/                離線 Help 來源
scripts/               Hardware-free and opt-in live validation scripts
tests/                 Hardware-free Core, CLI, Worker, and script tests
```

Core 不匯入 CLI 或 WebUI。Adapter 透過 Core 取得儀器命令、型號專屬決策、能力與安全檢查。
正式安裝套件可獨立運作。`scripts/` 中的驗證工具與外部量測設備均為選用。

## 主要依賴

- **Python 3.10+**：應用程式與貢獻者命令
- **PyVISA** (`pyvisa`)：必要的 Python 依賴套件
- **System VISA 執行環境**（例如 Keysight IO Libraries Suite）：供文件中的預設 `--backend system` 實機途徑使用，不隨套件提供
- **PyVISA-py** (`pyvisa-py`)：必要的 Python 依賴套件，供 `--backend @py` TCPIP/LAN 使用，並包含網路探索所需的 `psutil` 與 `zeroconf`
- **uv**：用於文件說明的貢獻者工作流程；**pytest**、**Ruff** 與 **build** 由專案開發依賴提供
- **FastAPI**、**Pydantic** 與 **Uvicorn** 包含於 `webui` extra

根目錄的 [pyproject.toml](pyproject.toml) 是唯一的發行套件及 console entry point 定義。

## 安裝

從專案根目錄安裝已鎖定版本的貢獻者環境：

```powershell
uv sync --all-extras --locked --link-mode=copy
uv run wavegen-tool --help
```

鎖定的環境包含 PyVISA-py 及其網路探索依賴，不需另行安裝。

### VISA Backend

| Backend | USB Product Live | TCPIP/LAN Product Live |
| --- | --- | --- |
| `system`（預設） | 是 | 是 |
| `@py` | 否 | 是 |
| `@bt` | 否 | 否 |

預設 `--backend system` 明確選用 IVI（`@ivi`）；`--backend @py` 明確選用 PyVISA-py。
Backend 載入失敗時不會自動切換。`PYVISA_LIBRARY` 無法覆寫 Wavegen 選用的 wrapper 或程式庫路徑。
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

選用的 `--live-only` 探索模式**確實會**開啟符合條件的 Resource 並查詢 `*IDN?`。列出 Resource 或取得 IDN 回應皆不會自動授予 Product Live 控制權限。參閱 [Resource 列出](docs/cli/README.zh-TW.md#visa-resource-列出)。

**實機操作與安全**

- dry-run 與模擬不使用硬體，不等於實機驗證。
- Direct CLI Live 需要操作人員提供 `--resource` 或由操作人員設定 `WAVEGEN_TOOL_RESOURCE`。
- Worker Live 及實機驗證腳本需要明確的 Resource 引數。
- 訊號設定後保持 OFF，直到另行執行 `output --state on`。

### Windows Desktop

將 Windows x64 ZIP 完整解壓縮至同一個資料夾，再開啟 **Wavegen Tool.exe**。
解壓縮後的程式可直接在 Windows 執行，無需另裝 Python 或 Node.js。

#### 隨附程式

| 執行檔 | 用途 |
| --- | --- |
| `Wavegen Tool.exe` | 桌面程式 |
| `wavegen-tool.exe` | Direct CLI |
| `wavegen-tool-webui-launcher.exe` | 使用系統瀏覽器開啟 WebUI 的啟動器 |
| `wavegen-tool-webui-host.exe` | 本機 WebUI Host |

請將 `wavegen-tool-webui-host.exe` 和共用的 `_internal` 資料夾與其他執行檔留在一起。
每個桌面程式或啟動器工作階段各自管理自己的本機 WebUI Host。

#### 連接埠設定

桌面版優先嘗試連接埠 8030，再依序嘗試至 8129。
若要指定固定連接埠，請在 PowerShell 執行 `& './Wavegen Tool.exe' --port 8031`。
瀏覽器啟動器也可在視窗內選擇連接埠。

#### 工作階段與關閉

- 桌面版的 Wavegen Tool 選單可以重新開啟視窗、在離開時中斷後返回操作，或重試關閉。
- 在 Windows 上，若顯示程序意外關閉，可用 Wavegen 系統匣圖示執行這些動作。
- 離開儀器前請先確認所有輸出警告。
- 若啟動時未能驗證 Host 身分，請重試安全關閉後重新啟動；未驗證的 Host 不允許返回操作。

#### 實機操作與說明

Dry-run 和 Sim 可在無儀器時使用。若要操作實體儀器，請明確選取資源並遵循
[WebUI 使用指南](docs/webui/USER_GUIDE.zh-TW.md)。

使用系統 VISA 時，需另行安裝供應商的執行環境。隨附的 `@py` 後端支援已開放的
TCPIP/LAN 連線，實機 USB 操作須使用系統 VISA。

英文與繁體中文說明可離線閱讀。

## 建置

建置既有的 Python wheel 與原始碼發行套件（不是獨立 Windows 執行檔或 Desktop 應用程式）：

```powershell
uv run python -m build
```

產物寫入 `dist/`。使用根目錄 `pyproject.toml` 及其 `setuptools` 建置 Backend，不另行定義元件套件。

### 版本化 Windows 發行

#### 建置前置需求與原始碼桌面版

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

#### 建置指令

| 從儲存庫根目錄執行 | 輸出 |
| --- | --- |
| `./scripts/build_windows_bundle.ps1` | `dist/wavegen-tool/`，包含三個 Python 執行檔及共用的 `_internal` |
| `./scripts/build_desktop.ps1` | `dist/desktop/win-unpacked/`，包含 Electron 與共用的 Windows 套件 |
| `./scripts/build_release.ps1` | `release/<version>/`，包含 Windows x64 ZIP、wheel、原始碼套件及 `checksums.txt` |
| `./scripts/release-acceptance.ps1` | `.tmp_tests/release_acceptance/run-*/`，內含 `release/<version>/`、`report.json` 及 `summary.md` |

每次建置發行檔案都使用新的 `release/<version>/` 目錄，發行 ZIP 解壓縮後的根目錄為
`wavegen-tool-<version>/`。普通發行建置與正式驗收共用同一套已追蹤來源快照建置流程。
只有正式驗收要求乾淨且已提交的工作副本；普通建置包含已追蹤檔案的工作目錄修改，但不包含未追蹤檔案。

#### 發行驗收前置需求

- 使用完整、乾淨且已提交的工作副本，不可使用稀疏簽出（Sparse Checkout）、skip-worktree 或 assume-unchanged 索引標記。
- 本機測試需要 Node、Windows PowerShell 及 PowerShell 7，並停用 Python 最佳化；`PYTHONPATH` 必須未設定或為空值。
- 使用 Windows x64 / Python 3.13 的專案 `.venv` 與鎖定的 extras。正式驗收僅確認實際環境，不自動修改；若環境不符，先執行 `uv sync --python 3.13 --all-extras --locked --link-mode=copy` 再重試。
- 發行測試證據不允許外部匯入路徑。

#### 測試模式與證據

| 模式 | 行為 |
| --- | --- |
| `-TestMode Auto`（預設） | 重用同一提交且本機環境相符的完整測試成功證據，或符合條件的 main push Tests CI 完整測試證據；沒有合格證據時，依下方 CI 失敗規則執行所有必要的無硬體 pytest 與 Node 測試。 |
| `-TestMode Full` | 重新執行必要測試，不重用證據。 |

- **CI 補測：** Actions Auto 僅重用同一提交的 main push Tests workflow 完整證據，包含成功的 `Full release test evidence` 步驟。缺少、尚未完成、取消或無法查詢時，在當次 Runner 執行完整測試。已知 CI Run 或 Job 失敗則阻擋補測，只有較新的完整成功證據可取代。
- **Actions 快取：** Actions 不讀寫本機測試證據快取。本機驗收不需要 GitHub Token 或 `gh` CLI。
- **Full 快取失效：** 確認輸出位置安全後，Full 會在前置檢查前使原有本機 PASS 證據失效，僅在測試通過後儲存新 PASS。

#### 驗收流程

1. 依選定模式取得合格的測試證據或執行必要測試。
2. 測試通過後，使用同一份已追蹤來源快照一次建置發行成品，核對成品、ZIP 內容及 wheel/sdist metadata。
3. 從原始碼目錄以外的各自鎖定隔離環境安裝 wheel 與原始碼套件。
4. 從含空格與非 ASCII 字元的路徑測試實際 Windows 執行檔，包含 CLI manifest、Worker、Host 與 Launcher。
5. 執行既有的代表性無硬體 PlanOnly（內含 Preflight），再確認來源提交與四個原始成品雜湊未變更。

#### 報告與發行產物

- 驗收報告記錄選定模式、測試來源、是否補測、失敗分類、各階段、Runtime 與 PlanOnly 結果，以及四個原始成品雜湊，不上傳原始測試日誌。成品暫存與草稿驗證均使用原始報告，不以新產生的 checksums 取代。
- 本機 pytest 與 Desktop Node 檢查結果只描述本次執行；重用證據時不重新執行這些檢查。
- Node 的 TAP 與 stderr 即使在測試失敗時也保留在本機的 `release-node.txt` 與 `release-node.stderr.txt`。
- 隨 Windows 程式保留聲明與授權檔案。
- 以 `checksums.txt` 的 SHA-256 核對交付檔案。

## 測試

執行無硬體專案測試與原始碼 lint 檢查：

```powershell
uv run python -m pytest -q -rs -p no:cacheprovider --basetemp .tmp_tests/readme-pytest
uv run python -m ruff check src tests
```

變更時應選擇的重點檢查請參閱 [Testing Guidelines](docs/testing-guidelines.md)。Windows 貢獻者亦可執行無硬體 CLI Preflight：

```powershell
.\scripts\preflight-cli.ps1 -Target all
```

### Real Live Full 驗證

另行啟動的 Real Live Full Suite **不是**預設測試。

- 作為特定的驗證例外，它僅在確認所有輸出 OFF 後，於每個獨立案例前執行有界限的 `*RST`，接著檢查完成狀態與安全 OFF 狀態。
- 一般 CLI、Worker、dry-run、模擬器及 Preflight 途徑不執行此重設。
- 實機驗證需要操作人員明確提供 Resource，並遵循 [Contributing](docs/testing-guidelines.md#contributor-workflow) 的程序。

### Windows 桌面驗收

使用同一提交的套件執行以下檢查。請選擇 Sim 或 Dry-run 模式，並保持實體儀器未連線。

**外觀檢查**

1. 開啟解壓縮的 Electron 桌面版和瀏覽器啟動器。
2. 檢查視窗與工作列圖示在一般和較高顯示縮放下的效果。
3. 調整視窗大小，切換外觀與語言，並開啟兩種語言的離線說明。

**功能檢查**

1. 執行一次 Dry-run 和一次 Sim 操作。
2. 開啟模擬輸出以檢查離開警告，返回操作後再關閉模擬輸出並離開。
3. 確認自有 Host 的連接埠已關閉。
4. 以已被佔用的固定連接埠啟動，確認程式顯示失敗。

### GitHub Actions：Build Windows

GitHub Actions 的 **Build Windows** 可手動執行。

| `build_mode` | 下載產物內容 |
| --- | --- |
| `bundle`、`desktop` | 根目錄為 `wavegen-tool/` 的 ZIP 與基本 Smoke |
| `release`（預設） | 直接包含 Windows ZIP、wheel、原始碼套件及 `checksums.txt`，並執行完整性檢查及基本 Smoke |
| `release-acceptance` | 相同四個成品、完整測試證據、隔離安裝、完整 Runtime Smoke 及獨立正式驗收報告 |

`test_mode` 預設 Auto，亦可選 Full；只適用於 `release-acceptance`，與本機 `-TestMode` 一致。分支使用 GitHub 原生 **Use workflow from** 選擇。普通建置與 Tests CI Packaging Smoke 不等同正式發行驗收，也不代表人工 GUI 或實機驗證。

下載產物命名為 `wavegen-tool-windows-<build_mode>-<short-sha>`，保留 30 天。
驗收報告另以上傳名稱的 `-evidence` 後綴區分。

**發行草稿與正式發布**

`create_draft` 預設關閉。建立草稿須符合以下條件：

- 在 `main` 上明確選擇。
- 使用 `release-acceptance` 模式。
- 同一提交與相同檔案雜湊的完整驗收報告均通過。

正式發布前請完成 Windows 桌面驗收；正式發布需另外執行。

## 文件

- [Core 概覽](docs/core/README.zh-TW.md)
- [專案架構](docs/architecture/monorepo-layout.md)
- [支援型號](docs/core/supported-models.zh-TW.md)
- [CLI 指南與範例](docs/cli/README.zh-TW.md)
- [CLI 使用指南](docs/cli/USER_GUIDE.zh-TW.md)
- [Testing Guidelines](docs/testing-guidelines.md)
- [Wavegen CLI JSON / JSONL 合約](docs/contracts/wavegen-cli-jsonl-contract.md)
- [Wavegen Worker 合約](docs/contracts/wavegen-worker-contract.md)
- [Wavegen Orchestrator 工作流程](docs/contracts/wavegen-orchestrator-workflows.md)
- [Common CLI JSONL 合約](docs/contracts/common-cli-jsonl-contract.md)
- [Common Worker Protocol](docs/contracts/common-worker-protocol.md)
- [Common Orchestrator 工作流程](docs/contracts/common-orchestrator-workflows.md)
- [WebUI / Desktop 技術文件](docs/webui/README.zh-TW.md)
- [WebUI / Desktop 使用指南](docs/webui/USER_GUIDE.zh-TW.md)
- [WebUI API 合約](docs/contracts/wavegen-webui-api-contract.md)
- [Common streaming extension](docs/contracts/common-streaming-extension.md)
- [Help maintenance](docs/help/README.md)
- [Changelog](CHANGELOG.md)

## 參與貢獻

請先閱讀 [Testing Guidelines](docs/testing-guidelines.md#contributor-workflow)。一般變更採用重點無硬體檢查。涉及實機的變更需另行明確同意驗證，並依規定處理私人驗證證據。

## 授權與免責聲明

本專案採用 MIT License。詳見 [LICENSE](LICENSE)。
隨附的第三方授權聲明請參閱
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)。

應用程式圖示：Wavegen Tool 應用程式圖示使用 ChatGPT 中的 OpenAI 圖像生成功能產生，
並由專案維護者審閱及選定。

本專案是獨立且非官方的專案，未與支援之儀器製造商或 vendor 建立從屬、
背書或贊助關係。

Wavegen Tool 所提及的所有製造商名稱、產品名稱、型號名稱與商標，其權利均歸各自權利人所有。

使用者需自行遵守支援之 vendor 所適用的軟體、driver、儀器與文件授權條款。

硬體操作需要適當的儀器、連接負載／DUT 安全預防措施及明確授權。離線結果不證明實體硬體支援。
