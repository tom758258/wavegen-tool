# Wavegen Tool WebUI / Desktop

WebUI 是 Wavegen Tool 的本機瀏覽器介面；Desktop 應用程式在 Electron
視窗中呈現相同介面，並管理自己的私有 Host。本文件說明 WebUI 與 Desktop
的行為、邊界與維護事項。操作步驟請見
[WebUI / Desktop 使用指南](USER_GUIDE.zh-TW.md)。維護者亦須遵循
[WebUI Change Rules](web-ui-change-rules.md)。

## 快速導覽

- [啟動 WebUI 與 Desktop](#啟動-webui-與-desktop)
- [Windows Desktop](#windows-desktop)
- [執行模式](#執行模式)
- [裝置與資源](#裝置與資源)
- [波形與輸出控制](#波形與輸出控制)
- [雙通道與任意波形](#雙通道與任意波形)
- [指令工作區與工作流程](#指令工作區與工作流程)
- [即時資料與診斷](#即時資料與診斷)
- [工作、結果、停止與清理](#工作結果停止與清理)
- [HTTP API 與 SSE](#http-api-與-sse)
- [安全規則與限制](#安全規則與限制)
- [疑難排解](#疑難排解)

## 用途與範圍

CLI、WebUI 與 Desktop 是共用同一 Core 的獨立 Adapter。Core 負責儀器
識別、能力、參數驗證、SCPI、VISA 存取與安全規則；WebUI 負責呈現、
草稿與操作提交；Desktop 負責視窗與私有 Host。WebUI 依賴 Core，不依賴
CLI，不得複製 SCPI、VISA、型號或安全驗證。繞過介面直接送出的 API
請求，仍須通過相同的 Core 接收與安全檢查。

介面涵蓋裝置選取與識別、通道波形與輸出設定、雙通道操作、任意波形、
指令工作區、有限工作流程、即時讀回、診斷，以及工作階段內的 Job
紀錄與結果。

## 套件與啟動入口

Wavegen Tool 是單一 Python distribution。WebUI 是該 distribution 的一部分，
透過選用的 `webui` extra 啟用；沒有獨立的 WebUI 套件或前端建置流程。

| 項目 | 名稱或入口 |
| --- | --- |
| Python distribution | `wavegen-tool` |
| Core 套件 | `wavegen_tool_core` |
| CLI 套件 | `wavegen_tool_cli` |
| WebUI 套件 | `wavegen_tool_webui` |
| WebUI extra | `webui` |
| Direct CLI | `wavegen-tool` |
| WebUI Launcher | `wavegen-tool-webui-launcher` |
| WebUI Server | `wavegen-tool-webui` |
| Desktop 開發入口 | `desktop/` 內的 `npm start` |
| Windows Desktop | `Wavegen Tool.exe` |

私有 Host 沒有 console script，由 Launcher 與 Desktop 自行啟動，不是
一般用途入口。

## 執行環境與安裝

WebUI 需要 Python 3.10 或更新版本。Launcher 需要 Python 建置本身含
Tk；直接 Server 與 Desktop 不使用 Tk Launcher。Desktop 開發另需要
Node.js 與 npm，採用專案現有 Node.js 22.x 且至少 22.12 的環境基準。
靜態前端直接以現有檔案提供，只有 Electron Shell 有 npm 依賴。

主要安裝流程請見[專案 README](../../README.zh-TW.md#安裝)。只準備 WebUI
環境時，從 checkout 執行：

```powershell
uv sync --locked --extra webui
```

使用 pip 安裝時：

```powershell
python -m pip install ".[webui]"
```

實機操作另需要已核准的 VISA Backend。系統 VISA 需另行安裝供應商執行
環境；隨附的 `@py` 後端支援 TCPIP/LAN，但 33512B 須使用系統 VISA；
實機 USB 操作亦須使用系統 VISA。型號、傳輸方式與 Backend 的精確範圍
請見[支援型號](../core/supported-models.zh-TW.md)。Windows Desktop
發行版無需另裝 Python 或 Node.js。

## 啟動 WebUI 與 Desktop

以下指令各自從儲存庫根目錄開始。

**WebUI Launcher**

```powershell
uv run --locked --extra webui wavegen-tool-webui-launcher
```

Launcher 開啟小型 Tk 控制視窗並自動開始，管理自己的 loopback Host，
預設從連接埠 8030 搜尋，確認 Host 身分後開啟系統預設瀏覽器。關閉
瀏覽器不會關閉 Launcher；選取控制視窗中的 URL 可重新開啟同一 Host。

**WebUI Server**

```powershell
uv run --locked --extra webui wavegen-tool-webui --port 8030
```

直接伺服器僅綁定 `127.0.0.1`，不需要 Tk。指定連接埠被占用時啟動直接
失敗，不搜尋其他連接埠。伺服器程序由操作人員自行管理，Launcher 不會
接管直接啟動的伺服器。`python -m wavegen_tool_webui.server` 為等效入口。

**Desktop**

```powershell
Set-Location .\desktop
npm ci
npm start
```

`npm ci` 依 lockfile 安裝 Desktop 依賴，`npm start` 啟動 Electron。
Desktop 預設使用專案 `.venv` 的 Python，或將 `WAVEGEN_DESKTOP_PYTHON`
設為已安裝此工作副本及 `webui` 選用依賴的其他直譯器。指定固定連接埠
時，在 `npm start` 後加上 `-- --port 8031`。

| 項目 | Launcher | Server | Desktop |
| --- | --- | --- | --- |
| 顯示方式 | 系統瀏覽器 | 系統瀏覽器 | Electron 視窗 |
| Tk | 需要 | 不需要 | 一般啟動不使用 |
| Node.js | 不需要 | 不需要 | 原始碼開發需要 |
| Host 管理 | Launcher | 操作人員 | Desktop |
| 適用情境 | 一般瀏覽器操作 | 手動啟動與開發 | 獨立桌面操作 |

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

請將 `wavegen-tool-webui-host.exe` 和共用的 `_internal` 資料夾與其他
執行檔留在一起。每個桌面程式或啟動器工作階段各自管理自己的本機
WebUI Host。

### 連接埠設定

桌面版優先嘗試連接埠 8030，再依序嘗試至 8129。若要指定固定連接埠，
請在 PowerShell 執行 `& './Wavegen Tool.exe' --port 8031`。瀏覽器啟動器
也可在視窗內選擇連接埠。固定連接埠被占用時不會接管該連接埠上的既有
服務，而是回報啟動失敗。

### 工作階段與關閉

- 桌面版的 Wavegen Tool 選單可以重新開啟視窗、在離開時中斷後返回操作，或重試關閉。
- 在 Windows 上，若顯示程序意外關閉，可用 Wavegen 系統匣圖示執行這些動作；系統匣圖示在需要時建立，不常駐。
- 離開儀器前請先確認所有輸出警告；離開程式不會將未確認的輸出關閉。
- 若啟動時未能驗證 Host 身分，請重試安全關閉後重新啟動；未驗證的 Host 不允許返回操作。

### 實機操作與說明

Dry-run 和 Simulate 可在無儀器時使用。若要操作實體儀器，請明確選取
資源並遵循[使用指南](USER_GUIDE.zh-TW.md)。英文與繁體中文說明可離線
閱讀。

## 私有 Desktop Host 與生命週期

- Launcher 預設從 Port 8030 啟動自己的 loopback Host，確認身分後開啟預設瀏覽器，並保留小型控制視窗。未指定 `--port` 時最多嘗試連續 100 個 Port；單獨 `--port N` 為固定 Port，`--port N --auto-port` 則從 `N` 向上搜尋，不超過 65535。
- 所有自動候選皆失敗時會顯示嘗試範圍，並開放手動輸入 Port，再按下啟動重試。
- 選取 URL 可重新開啟同一 Host，重新開啟前會再次確認身分。
- 關閉瀏覽器不會關閉 Launcher。
- Quit 等待已接收的工作與清理，針對未確認的輸出發出警告，不會強制中斷硬體呼叫或自動重播操作。
- 逾時或清理失敗時保留控制視窗；工作結束後可重試，或透過右鍵選單（右鍵或 F10）返回操作。重試只查詢原關閉請求的結果，不會重新送出。
- 暫存檔案清理可重試。
- 已確認只涉及輸出的清理失敗保留失敗工作及輸出警告，不等同 Session 關閉失敗。
- 若先前 Core Session 清理無法確認，已結束的 Session 無法安全重試，正常關閉仍被阻止。
- 後續工作成功也不會解除此狀態。

Desktop 採相同的所有權模式：自行啟動並確認 Host、攔截視窗關閉與
離開、針對未確認輸出發出警告，關閉逾時或清理失敗時保留應用程式。
Help 連結以系統瀏覽器開啟本機 Help 頁，使用該頁面期間 Desktop 須保持
執行。

## 介面與基本操作流程

畫面分為五區：Device / Resource、Live Data、Basic Controls、Command
Workbench（以 Show more commands 展開），以及 Result History 與 Result
Detail。標題列提供 Appearance、Language 與 Help。

無實機的首次操作：

1. 啟動 WebUI 或 Desktop。
2. 選擇 Simulate。
3. 選擇支援型號作為 Planning model。
4. 在 Basic Controls 選擇通道與波形。
5. 設定參數。
6. 檢查本機理論 Preview。
7. 套用模擬設定。
8. 在 Live Data 與 Result Detail 查看結果及模擬讀回。

Preview 是草稿或讀回的本機顯示，不發出儀器指令。Review 屬於工作流程，
在 Run 前檢查離線 Core 計畫。詳細操作步驟請見
[使用指南](USER_GUIDE.zh-TW.md)。

## 執行模式

介面初次開啟處於 Live 模式，尚未選取資源。未選取或辨識型號時顯示兩張
停用的未知通道卡片；確認型號後僅顯示適用通道。

| 項目 | Dry-run | Simulate | Live |
| --- | --- | --- | --- |
| 產生指令計畫 | 是 | 依操作 | 依操作 |
| 操作模擬裝置 | 否 | 是 | 否 |
| 存取實體儀器 | 否 | 否 | 是 |
| 型號來源 | 選擇 Planning model | 選擇 Planning model | 實際識別 |
| 讀回來源 | 無 | 模擬器狀態 | 實體儀器 |
| 寫入授權 | 不涉及 | 不涉及 | 寫入需要 |

- Dry-run 可規劃波形、Sweep、Output Setup 與 Sync 設定、雙通道操作（包括 Group ON/OFF 與 Phase Sync 的計畫）、Arbitrary、雙通道狀態及工作流程；Scan、Identify、讀取、Diagnostics、Trigger 與單通道 Output／Sync ON/OFF 在 Dry-run 不可用。
- Simulate 在 Host 內保留各型號一份記憶體狀態。Scan 與 Identify 不可用；System Information 與模擬讀回可用。模擬結果不等於實機驗證。
- Live 需要明確選取資源並成功識別。實際 `*IDN?` 身分決定型號；預期型號選擇只是不一致防護，不能覆寫實際識別型號。
- Preview 本身不會執行實機操作。

## 裝置與資源

- Backend 選項為 `system`（System VISA）與 `@py`（PyVISA-py）。Backend 不會自動切換，載入失敗也不會改用另一 Backend。
- Scan Device 僅限 Live。它開啟符合條件的資源並查詢 `*IDN?` 列出候選；不會選取資源或授予寫入授權。掃描可能列出 ASRL 等無法識別或控制的資源。
- 選取掃描結果即進行識別。手動輸入的資源在按下 Enter 後識別；移動焦點不送出，未確認的編輯會鎖定操作。Clear resource 清除選取。
- Supported Devices 面板顯示各型號在 System VISA 與 PyVISA-py 的連線支援，僅供顯示，不選取 Backend、不授予授權。
- 選取非空的 Live 資源時預設授權 Live 寫入。切換 Backend 後須明確重新授權。任何選取變更都會重置已識別型號與讀回，識別身分遺失會使授權與讀回失效。
- 波形、Output Setup 與 Sync 設定、Output ON、Sync ON、Bus Trigger、雙通道與 Arbitrary 寫入，以及含寫入的工作流程都需要授權。獨立的 Output OFF 或 Group OFF 不需要授權，但仍須識別、Job 槽位可用及 Core 安全檢查。讀取與錯誤佇列消耗不需要授權。
- 單一前景 Job 槽位跨分頁共用。工作執行中或停止中，新的 Job 與 Context 變更會以 Busy 拒絕；槽位保留至清理與讀回完成。

| 型號 | 通道 | System USB | System LAN | `@py` LAN | Arbitrary |
| --- | ---: | --- | --- | --- | --- |
| 33510B | 2 | 支援 | 支援 | 支援 | 不支援 |
| 33512B | 2 | 支援 | 支援 | 不支援 | 支援 |
| 33521B | 1 | 支援 | 支援 | 支援 | 支援 |

此表僅列主要 Product Live 差異。完整條件與參數限制請見
[支援型號](../core/supported-models.zh-TW.md)。

## 波形與輸出控制

每個適用通道在 Basic Controls 都有 Waveform Setup、Output Setup 與
Turn on／Turn off。可用的輸出動作依已確認讀回顯示；狀態未知時選擇明確
動作。若目前波形為 Arbitrary 且讀回新鮮，Waveform Setup 改開
Arbitrary 工作區。

Operating Mode 分為 Continuous、Modulation、Burst 與 Sweep。基本波形為
Sine、Square、Ramp、Triangle、Pulse、DC、Noise 與 PRBS。設定依 Context、
通道、指令與載波保留。

| 設定 | 說明 |
| --- | --- |
| Frequency | DC 無此項；Noise 改用 bandwidth，PRBS 改用 bit rate、pattern 與 edge time |
| Amplitude 與 Offset | 或 High 與 Low 電平；DC 使用 DC voltage |
| Phase | 非 Burst 時的 Sine、Square、Ramp、Triangle 與 Pulse |
| Duty Cycle | Square |
| Symmetry | Ramp |
| Pulse width 與 edges | 共用或獨立的 leading／trailing edges |
| Load | 波形設定隨電壓設定使用 50 ohm 或 High Z |

參數上限依型號 metadata，Core 接收為最終判定。Read settings 僅將本次
取得的相容值帶入草稿；拒絕覆蓋、失敗或取消不變更草稿。

**Modulation** 涵蓋 AM（含 AM-DSSC）、FM、PM、FSK、BPSK、PWM 與 Sum，
並受載波限制：Sine、Square、Ramp 與 Triangle 可用 AM、FM、PM、FSK、
BPSK 與 Sum；Pulse 可用 AM、PWM 與 Sum；DC、Noise 與 PRBS 無調變。
AM、FM、PM、PWM 與 Sum 可用內部來源，雙通道型號亦可用另一通道；
FSK 與 BPSK 僅限內部來源。

**Burst** 分為 Counted 與 Gated，載波為 Sine、Square、Ramp、Triangle、
Pulse 與 PRBS。Counted Burst 設定 count（PRBS 以 bits 計）、trigger
source（immediate、bus、timer 或 external）、start phase 與選用的明確
trigger delay。條件欄位依 trigger source 出現：immediate 增加 burst
period、timer 增加 trigger timer、external 增加 trigger slope（positive
或 negative）。Gated Burst 設定 polarity 與 start phase，沒有 trigger
source 欄位。

**Sweep** 載波僅 Sine、Square、Ramp 與 Triangle。Linear 與 Logarithmic
設定 start／stop frequency、sweep time、hold、return、trigger source
（immediate、bus、timer 或 external）與選用的 trigger delay；timer 增加
trigger timer、external 增加 trigger slope（positive 或 negative）。
List Sweep 設定頻率清單與 immediate 或 bus trigger，immediate 增加
dwell time。

**Trigger 與 Sync。** Bus Trigger 沒有獨立分類：trigger source 選 bus
時出現在 Waveform Setup（Counted Burst、Sweep 與 List Sweep），亦出現在
Tracking Counted Burst 與 bus trigger 的 Native Sequence。它是全儀器的
明確操作，不等待播放完成；編輯 trigger 欄位不等於已確認實際來源，
其結果與通道設定分開。Sync Output 在 Sync 分類設定（source channel、
normal 或 carrier mode、polarity）；Sync ON 須授權並確認，Sync OFF 為
明確操作。Dry-run 不提供 Sync ON/OFF，改為規劃 Sync 設定與 Phase Sync。

**Output Setup** 以五個勾選框選擇寫入 load、polarity、voltage limits、
limits enabled 與 autorange。未勾選欄位停用。電壓上下限成對選取：
啟用限制須提供上下限，同時改 load 與上下限須明確指定 limit state。
Output Setup 可獨立改 load，範圍 1 至 10000 ohm 或 High Z。

套用波形、Output Setup、雙通道或 Arbitrary 播放設定後，受影響輸出
保持 OFF 或確認 OFF；設定不會隱含開啟輸出。Output ON 是獨立的明確
操作且須確認。草稿與讀回分開標示，未知或過期狀態不顯示為 OFF。
Preview 及縮放、平移、範圍、Auto Fit 為本機理論顯示，不發出指令，
也不得以草稿取代未知讀回。

## 雙通道與任意波形

Dual Channel 分類提供 Group Output、Dual Channel Status、Frequency
Coupling、Voltage Coupling、Tracking 與 Combine。單通道型號整類不可用
並顯示原因。Phase Sync 在 Sync 分類，單通道 33521B 亦可使用，將主
波形與內部 Sum 來源同步。Phase Sync 建立共同相位參考並保留設定相位；
不量測實體對齊，輸出仍須另行開啟。

Group ON 須確認，兩主輸出須先 OFF，且不保證兩通道同時切換。Group OFF
不須確認，會嘗試兩通道並確認結果。Coupling、Tracking 與 Combine 有
各自前置條件；介面不會自動解除拓樸。Dry-run 的雙通道狀態是計畫，
不是觀測結果。

**Arbitrary** 支援 33512B（雙通道）與 33521B；33510B 分類顯示不可用。
Arbitrary Waveform 播放有三種來源：

- **CSV**：選取檔案，由 Host 檢查 sample count、範圍與 allocation，命名 segment，上傳 CSV，再套用播放。檢查、上傳與套用是分開的步驟，檢查有效不保證儀器記憶體足夠。Dry-run 僅規劃上傳與播放，不會上傳至儀器。
- **Built-in**：CARDIAC、EXP_RISE、EXP_FALL、GAUSSIAN、HAVERSINE、LORENTZ、D_LORENTZ、NEG_RAMP 與 SINC。
- **Memory**：通道目錄中的既有 segment 名稱。Dry-run 沒有目錄可選，改為手動輸入規劃波形名稱（Planned segment name），且不驗證該名稱是否存在於儀器記憶體。

播放設定 sample rate、amplitude、offset 與 load，套用後輸出保持 OFF。
Segment 名稱以英文字母開頭，使用英數與底線，最多 12 字元。已確認
Arbitrary 的通道快捷入口開啟播放。

Simulate 與 Live 下，Arbitrary Memory 讀取目錄，回報 segment 名稱、
free points 與截斷旗標；
不是總記憶體使用量，也不下載樣本。Clear memory 須明確確認，清除該
通道全部 volatile segments 與 sequences 並恢復預設，輸出保持 OFF。

Native Arbitrary Sequence 設定名稱、sample rate、amplitude、offset、
load 與 bus 或 external trigger，步驟指定 segment 與 play control
（once、repeat 加 count、onceWaitTrig 或 repeatTilTrig）。步驟可新增、
刪除、移動與複製，Sequence 可載入與儲存 version 1 JSON 而不執行。
套用建立並選取 Sequence，輸出保持 OFF。預覽時長依 sample rate 與已知
樣本數，未知時顯示未知；Dry-run 不驗證記憶體容量與參照名稱。

## 指令工作區與工作流程

Command Workbench 依序有八個分類：Output、Waveform Setup、Channel
Status、Sync、Dual Channel、Arbitrary、System 與 Workflows。Filter
commands 只篩選目前分類，切換分類時保留。Channel Status 含通道狀態
讀取；System 含 System Information 與 Diagnostics。一般指令使用
Apply、Read 或 Turn on／Turn off，沒有 Review 步驟，Preview 是波形
預覽面板。不可執行的項目顯示原因，如模式、型號、授權或 Busy 狀態。
Latest Successful Result 與目前讀回分開標示來源、時間及有效性。

**工作流程**包括 Quick Output Preset、Timed Output、Output Cycle、
Amplitude Ramp、Frequency Step、Waveform Sequence 與 Software Sequence。
每個工作流程先以 Review 檢查：離線 Core 計畫不接觸儀器、不授予授權。
修改草稿會使 Review 失效。Review 回報步驟與 loops、受影響通道、排程
等待、writes、是否開啟輸出及是否含 trigger。Run 之後占用單一前景
Job 槽位；Quick Output Preset 在相同 Review 把關下套用預設，輸出保持
OFF。會開啟輸出的工作流程須確認，受控輸出須事先確認 OFF，含寫入的
Live 工作流程（包括只寫 OFF）須授權。工作流程不會自動還原設定或解除
拓樸，進度依最新 Core checkpoint，不估算經過時間。

Timed Output、Waveform Sequence 與 Software Sequence 可載入與儲存
JSON。載入須確認取代草稿，永不執行或授權工作；文件中的路徑不會被
開啟。Software Sequence 步驟 CSV 須逐一重新選取檢查，CSV 路徑不授予
檔案存取權。

## 即時資料與診斷

Read live data 明確刷新通道、advanced mode 與拓樸的彙總狀態；沒有背景
監控。識別、設定與輸出 Job 會在工作內刷新受影響來源，進入 Simulate
或變更 Planning model 亦讀取模擬狀態。Live Data 顯示 WebUI State、
Command State、Device State、Last Read、逐通道卡片與 Channel
Relationship。各來源標示 available、partial、stale、unknown 或 failed；
刷新失敗保留舊資料並標示 stale，不呈現為目前狀態。模擬讀回、實體
讀回與本機草稿始終分開標示。

Diagnostics 明確消耗有界限的錯誤佇列項目（`max_reads` 1 至 100，預設
20），回報錯誤代碼與 `has_errors`、`read_count`、`empty_confirmed`、
`limit_reached`。消耗會移除項目，不屬於自動刷新，也不回傳任意原始
儀器文字。

## 工作、結果、停止與清理

Job status 值為 `queued`、`running`、`cancel_requested`、`finished`、
`failed` 與 `cancelled`。Result History 在 Host 記憶體保留最近 32 筆，
含指令、狀態、模式、型號、通道、時間與結果摘要。Result Detail 以
JSON 顯示 Job 紀錄或目前讀回來源並可複製；檢視結果不執行 I/O、不
變更草稿。

只有部分 Job 可取消：queued Job、running 的 read-status 與
read-settings Job，以及 Quick Output Preset 以外的 running 工作流程。
按鈕在工作流程標示 Stop，其他標示 Cancel。Stop 是合作式 checkpoint
請求，含可中斷等待；進行中的儀器呼叫不強制中斷，Job 槽位保留至清理
與讀回完成。清理失敗不是成功取消。關閉瀏覽器或中斷事件串流不會停止
Job。

工作流程的 Cleanup 結果回報 `attempted_channels`、
`confirmed_off_channels` 與 `errors`；此 Cleanup 結構僅出現在工作流程
結果，一般 Job 終態沒有此欄位。已嘗試 OFF 不等於已確認 OFF，未確認
OFF 不等於安全關閉。工作流程終態區分完成、取消與失敗，並附逐通道
嘗試／確認 OFF 結果。

## 語言、外觀與說明

介面可切換 English 與繁體中文，外觀循環 System、Light 與 Dark。預設為
English 與 System。瀏覽器將偏好存於本機；Desktop 跨連接埠保存。
Launcher 在右鍵選單保留獨立的語言與主題偏好。

Help 以目前語言與主題開啟離線 WebUI 指南；Desktop 以系統瀏覽器開啟。
Supported Devices 面板是頁面的一部分，與 Help 分開。隨附 Help 由雙語
使用指南與支援型號產生；修改 Help 來源前請見
[Help Maintenance](../help/README.md)，不要手動編輯產生的 HTML。

## HTTP API 與 SSE

公開 HTTP 與 SSE 介面以
[WebUI API 合約](../contracts/wavegen-webui-api-contract.md) 為準。波形、
輸出、Sync、讀取、Trigger、Diagnostics、雙通道、Arbitrary 與工作流程
執行等大多數操作，都以 action 提交至 `POST /api/jobs`；各功能沒有
獨立執行 endpoint。

| Method 與路徑 | 用途 |
| --- | --- |
| `GET /api/health` | 應用程式、Host 身分、版本與可用狀態 |
| `GET /api/models` | 型號、能力與 Product Live 連線範圍 |
| `GET /api/context` | 目前選取 |
| `POST /api/context` | 變更模式、資源、Backend 或型號選取 |
| `POST /api/authorization` | 設定 Live 寫入授權 |
| `POST /api/reconcile` | Fence mutation epoch，不取消已接收 Job |
| `GET /api/observation` | Context 與最近 Job 的一致快照 |
| `GET /api/jobs` | 最近 Job 快照 |
| `POST /api/jobs` | 提交前景 action |
| `GET /api/jobs/{job_id}` | Job 快照與結果或錯誤 |
| `POST /api/jobs/{job_id}/cancel` | 請求取消可取消的 Job |
| `POST /api/arbitrary/files/{kind}/{channel}` | 檢查上傳的 CSV、sequence 或 workflow CSV |
| `POST /api/arbitrary/discard` | 捨棄暫存上傳 |
| `POST /api/workflows/import` | 解析 workflow JSON，不執行 |
| `POST /api/workflows/review` | 離線 workflow Review 計畫 |
| `GET /api/events` | 單一 Job 的 Server-Sent Events |

請求僅限 loopback，並帶合約定義的 session 與 Host 檢查；沒有 HTTP
shutdown endpoint。完整 payload 欄位、schema 與錯誤代碼在合約中，
不在此重複。

瀏覽器透過
[Server-Sent Events](../contracts/wavegen-webui-api-contract.md#server-sent-events)
觀察 Job，事件為 `accepted`、`started`、`cancel_requested`、`finished`、
`failed` 與 `cancelled`。完成通知與詳細結果來自同一 Job 紀錄。串流
中斷時操作繼續執行，可重新訂閱。

## 前端與 Adapter 職責邊界

前端資源位於 `src/wavegen_tool_webui/static/`，以 ES modules 直接提供，
無建置流程；Electron Shell 位於 `desktop/`。

| 模組 | 職責 |
| --- | --- |
| `index.html`、`styles.css` | 頁面結構、樣式與主題 |
| `app.js` | 組裝與狀態：Device、Basic Controls、Workbench、雙通道與 Arbitrary 工作區、Live Data、Job 觀察、紀錄、語言、主題與 Help |
| `editor.js` | 波形、advanced mode 與 Output Setup 表單定義及 payload 組裝 |
| `preview.js` | 本機理論預覽計算與繪圖，無裝置存取 |
| `workflows.js` | 工作流程草稿編輯、JSON 與 CSV 綁定、Review 呈現 |
| `i18n.js` | English 與繁體中文文字及標籤 |
| `presentation.js` | 結果分類、工程單位與欄位標籤 |
| `help/` | 產生的離線 Help |

Python Adapter 依職責拆分：`server.py` 負責 HTTP、SSE 與請求驗證；
`device.py` 負責 Context、授權與將前景請求轉交 Core；`jobs.py` 負責
單一前景槽位、紀錄與未確認輸出帳本；`settings.py` 負責結構化設定
action；`workflows.py` 負責工作流程匯入、Review 與參數準備；
`arbitrary_files.py` 負責暫存上傳；`host.py` 負責私有 Host 生命週期；
`launcher.py` 負責 Tk Launcher；`icons.py` 負責圖示定位。Core 負責
能力、安全與 SCPI 行為；WebUI 負責呈現與操作轉接；Desktop 負責視窗
與私有 Host。CLI 與 WebUI 維持既有獨立邊界。

## 安全規則與限制

- Live 操作需要明確選取資源並成功識別；掃描永不選取資源或授予控制權，列出的資源仍可能無法控制。
- 實際識別身分決定型號。Backend 不會自動切換。
- 設定不會隱含開啟輸出。Output ON、Sync ON、Group ON 與會開啟輸出的工作流程須明確確認。
- Live 寫入需要授權、識別、Job 槽位可用及 Core 防護。OFF 仍須安全檢查。
- Stop 是合作式請求，不是緊急停止。已嘗試 OFF 不等於已確認 OFF，未知、過期或未確認 OFF 不等於安全關閉。
- 單通道型號沒有雙通道操作；Arbitrary 依型號支援。群組切換不保證同時，Phase Sync 不量測實體對齊。
- 理論 Preview 不是儀器輸出，模擬結果不等於實機驗證。
- 載入 workflow JSON 或參照 CSV 路徑不授予執行或檔案存取權。工作流程不會自動還原設定或解除拓樸。

## 疑難排解

| 問題 | 檢查 |
| --- | --- |
| 找不到 WebUI 指令 | Python 環境與 `webui` extra 已安裝 |
| Launcher 無法啟動 | Python 建置含 Tk |
| 找不到 `npm` | Node.js 與 npm 已安裝 |
| `npm start` 失敗 | 工作目錄為 `desktop/` 且已執行 `npm ci` |
| Desktop 找不到 Python | 專案 `.venv`，或原始碼模式的 `WAVEGEN_DESKTOP_PYTHON` |
| 連接埠被占用 | 自動搜尋連接埠，或改用其他固定連接埠 |
| Host 身分確認失敗 | 重試安全關閉後重新啟動，不要返回操作 |
| 找不到儀器 | VISA Backend、連線方式與明確資源 |
| 33512B 無法使用 `@py` | 此型號 Product Live 需要系統 VISA |
| 無法選擇 Channel 2 | 已確認型號為單通道 |
| Arbitrary 無法使用 | 已確認型號不支援 Arbitrary |
| 寫入受阻 | 識別、Live 寫入授權與 Busy 狀態 |
| 工作無法立即停止 | 合作式 Stop 與清理須先完成 |
| 無法確認 OFF | 將輸出視為未安全關閉並確認儀器狀態 |

## 測試

從儲存庫根目錄使用 `dev` 及 `webui` extras 執行重點測試：

```powershell
uv run --locked --extra dev --extra webui pytest tests/webui tests/architecture
```

依變更選擇的重點檢查請見[測試指引](../testing-guidelines.md)。此處列出的
測試入口不要求文件變更執行完整套件。

## 文件導覽

- [專案 README](../../README.zh-TW.md) — 安裝、建置與專案概覽。
- [WebUI / Desktop 使用指南](USER_GUIDE.zh-TW.md) — 操作與安全。
- [Core 技術文件](../core/README.zh-TW.md) — Core 權責與公開介面。
- [支援型號](../core/supported-models.zh-TW.md) — 型號與 Backend 精確範圍。
- [CLI 技術文件](../cli/README.zh-TW.md) — Direct CLI 與 Worker 使用方式。
- [WebUI API 合約](../contracts/wavegen-webui-api-contract.md) — HTTP、SSE、Job 與 workflow 合約。
- [WebUI Change Rules](web-ui-change-rules.md) — 變更 WebUI 行為的規則。
- [Help Maintenance](../help/README.md) — 離線 Help 產生。
- [測試指引](../testing-guidelines.md) — 重點檢查與發行驗收。
- [參與貢獻指引](../CONTRIBUTING.md) — 貢獻者流程。
