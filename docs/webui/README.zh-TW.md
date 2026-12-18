# Wavegen Tool WebUI / Desktop

## 文件集

- [專案 README](../../README.zh-TW.md) — 安裝、建置與專案概覽。
- [Core 技術文件](../core/README.zh-TW.md) — Core 權責與公開介面。
- [支援型號](../core/supported-models.zh-TW.md) — 型號與 Backend 精確範圍。
- [WebUI / Desktop 使用指南](USER_GUIDE.zh-TW.md) — 操作與安全。

## 安裝與啟動

WebUI 需要 Python 3.10 或更新版本，Launcher 另須可使用 Tk。從 checkout 執行：

```sh
uv sync --locked --extra webui
uv run --locked --extra webui wavegen-tool-webui-launcher
```

若使用 pip 安裝，執行 `python -m pip install ".[webui]"` 後使用
`wavegen-tool-webui-launcher`。不使用 Tk 的直接伺服器模式可執行
`wavegen-tool-webui --port 8030`（或 `python -m wavegen_tool_webui.server`）。
直接伺服器僅綁定 loopback（`127.0.0.1`），不由 Launcher 管理。

## Windows Desktop

將 Windows x64 ZIP 完整解壓縮至同一個資料夾，再開啟 **Wavegen Tool.exe**。
解壓縮後的程式可直接在 Windows 執行，無需另裝 Python 或 Node.js。
建置及驗收請見[專案 README](../../README.zh-TW.md#建置)。

### 隨附程式

| 執行檔 | 用途 |
| --- | --- |
| `Wavegen Tool.exe` | 桌面程式 |
| `wavegen-tool.exe` | Direct CLI |
| `wavegen-tool-webui-launcher.exe` | 使用系統瀏覽器開啟 WebUI 的啟動器 |
| `wavegen-tool-webui-host.exe` | 本機 WebUI Host |

請將 `wavegen-tool-webui-host.exe` 和共用的 `_internal` 資料夾與其他執行檔留在一起。
每個桌面程式或啟動器工作階段各自管理自己的本機 WebUI Host。

### 連接埠設定

桌面版優先嘗試連接埠 8030，再依序嘗試至 8129。
若要指定固定連接埠，請在 PowerShell 執行 `& './Wavegen Tool.exe' --port 8031`。
瀏覽器啟動器也可在視窗內選擇連接埠。

### 工作階段與關閉

- 桌面版的 Wavegen Tool 選單可以重新開啟視窗、在離開時中斷後返回操作，或重試關閉。
- 在 Windows 上，若顯示程序意外關閉，可用 Wavegen 系統匣圖示執行這些動作。
- 離開儀器前請先確認所有輸出警告。
- 若啟動時未能驗證 Host 身分，請重試安全關閉後重新啟動；未驗證的 Host 不允許返回操作。

### 實機操作與說明

Dry-run 和 Sim 可在無儀器時使用。若要操作實體儀器，請明確選取資源並遵循
[WebUI 使用指南](USER_GUIDE.zh-TW.md)。

使用系統 VISA 時，需另行安裝供應商的執行環境。隨附的 `@py` 後端支援已開放的
TCPIP/LAN 連線，實機 USB 操作須使用系統 VISA。

英文與繁體中文說明可離線閱讀。

## 私有 Desktop Host 與生命週期

- Launcher 預設從 Port 8030 啟動自己的 loopback Host，確認身分後開啟預設瀏覽器，並保留小型控制視窗。
- Auto Port 最多嘗試連續 100 個 Port，不超過 65535。
- 固定 Port 被占用時不會接管原服務；所有自動候選皆失敗時會顯示嘗試範圍，並直接開放手動輸入 Port，再按下啟動。
- 選取 URL 可重新開啟同一 Host。
- 關閉瀏覽器不會關閉 Launcher。
- Quit 等待已接收的工作與清理，針對未確認的輸出發出警告，不會強制中斷硬體呼叫或自動重播操作。
- 逾時或清理失敗時保留控制視窗；工作結束後可重試，或透過右鍵選單（右鍵或 F10）返回操作。
- 暫存檔案清理可重試。
- 已確認只涉及輸出的清理失敗保留失敗工作及輸出警告，不等同 Session 關閉失敗。
- 若先前 Core Session 清理無法確認，已結束的 Session 無法安全重試，正常關閉仍被阻止，後續工作成功也不會解除此狀態。

## API 與維護

- HTTP 與 SSE 的公開介面以 [WebUI API 合約](../contracts/wavegen-webui-api-contract.md) 為準；Host 身分及私有生命週期不得由 UI 自行推斷。
- 前端資源位於 `src/wavegen_tool_webui/static/`，Electron Shell 位於 `desktop/`。Help 維護見 [Help README](../help/README.md)。

離線 Help 由 CLI、WebUI 使用指南及支援型號的中英文 Markdown 產生。修改指南、範本或資源後，於專案根目錄重新產生：

```sh
python scripts/generate_help.py --write
```

發行套件包含產生的資源；產生流程使用鎖定開發環境中的 Python-Markdown，正式產品讀取產生的 Help 不需它。Help 沿用 WebUI 目前的語言與主題。

## Adapter 整合與狀態邊界

操作步驟、工作區及各功能範例統一見[使用指南](USER_GUIDE.zh-TW.md)。維護者須遵循 [WebUI Change Rules](web-ui-change-rules.md) 及 [WebUI HTTP 合約](../contracts/wavegen-webui-api-contract.md)。

- WebUI 依賴 Core，不依賴 CLI；不得複製 SCPI、VISA、型號或安全驗證。
- 狀態與讀回：
  - 初始 Live 無 Resource；未選取或辨識型號時顯示兩張停用的未知通道卡片。確認型號後僅顯示適用通道。
  - Live Data 明確刷新，無背景監控；雙通道拓樸只在 Simulate 觀察。
  - 設定依 Context、通道、指令與載波保留。
  - Read settings 僅帶入本次取得的相容值，拒絕覆蓋、失敗或取消不變更草稿。
  - 最新成功結果與讀回分開標示來源、時間及有效性。
  - Live 最近結果限定目前成功識別，舊結果只留於有界限的 Session History。
- 輸出設定與預覽：
  - Output Setup 五個勾選框選擇寫入；未勾選欄位停用。
  - 上下限成對選取，啟用須提供上下限；同時改負載與上下限須明確指定限制狀態。
  - 波形設定隨電壓設定負載，Output Setup 可獨立改負載。
  - 預覽及縮放、平移、範圍、Auto Fit 為本機理論顯示，不發出指令；不得以草稿取代未知讀回。
  - 欄位固定單位及結果工程單位遵循既有格式。
- 觸發與診斷：
  - Bus Trigger 為全儀器明確操作，不等待播放完成，編輯觸發來源不等於實際狀態。
  - 其結果與通道設定分開。
  - Diagnostics 明確消耗有界限錯誤代碼，不保留任意原始文字。
- 雙通道與 Arbitrary：
  - 雙通道及 Arbitrary 依 Core 接收。
  - 已確認 Arbitrary 的通道快捷入口開啟播放編輯器。
  - Group ON 須確認，不保證同時切換，Group OFF 不須確認。
  - Phase Sync 保留設定相位，不量測實體對齊。
  - 目錄回報名稱及可用點數，不是總記憶體使用量或下載樣本。
- 工作流程：
  - 工作流程 Review 是離線 Core 計畫，Run 占用單一前景 Job。
  - 不得自動還原設定或解除拓樸。
  - JSON 載入不執行或授權，CSV 路徑不授予檔案存取。
  - 進度為最新 Core Checkpoint，不估算經過時間；終態區分完成、取消、失敗及逐通道嘗試／確認 OFF。
- Live 寫入須符合識別、授權、Busy 及 Core 防護；OFF 仍須既有安全檢查。未知、過期或未確認 OFF 不等於安全關閉。

## HTTP 與 SSE

瀏覽器透過 [Server-Sent Events](../contracts/wavegen-webui-api-contract.md#server-sent-events) 觀察 Job。
完成通知與詳細結果來自同一 Job 紀錄。串流中斷不會停止操作。

## 測試

從專案根目錄使用 `dev` 及 `webui` extras 執行重點測試：

```sh
uv run --locked --extra dev --extra webui pytest tests/webui tests/architecture
```
