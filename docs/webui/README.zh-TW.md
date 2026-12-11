# Wavegen Tool WebUI / Desktop

Windows 桌面程式與可攜 ZIP 的說明請見 [Windows 桌面版與打包](../../README.zh-TW.md#windows-desktop)。

[English](README.md)

## 文件分工

操作及安全說明請見[使用指南](USER_GUIDE.zh-TW.md)。

## 安裝與啟動

WebUI 需要 Python 3.10 或更新版本，Launcher 另須可使用 Tk。從 checkout 執行：

```sh
uv sync --locked --extra webui
uv run --locked --extra webui wavegen-tool-webui-launcher
```

## Windows Desktop

Windows x64 ZIP 解壓縮後執行 `Wavegen Tool.exe`；Browser Launcher 為 `wavegen-tool-webui-launcher.exe`。保留共用 `_internal` 與 Host 執行檔。建置及驗收請見[專案 README](../../README.zh-TW.md#建置)。

## 私有 Desktop Host 與生命週期

- Launcher 預設從 Port 8030 啟動自己的 loopback Host，確認身分後開啟預設瀏覽器，並保留小型控制視窗。
- Auto Port 最多嘗試連續 100 個 Port，不超過 65535。
- 固定 Port 被占用時不會接管原服務；所有自動候選皆失敗時會顯示嘗試範圍，並直接開放手動輸入 Port，再按下啟動。
- 選取 URL可重新開啟同一 Host。
- 關閉瀏覽器不會關閉 Launcher。
- Quit 等待已接收的工作與清理，針對未確認的輸出發出警告，不會強制中斷硬體呼叫或自動重播操作。
- 逾時或清理失敗時保留控制視窗；工作結束後可重試，或透過右鍵選單（右鍵或 F10）返回操作。
- 暫存檔案清理可重試。
- 已確認只涉及輸出的清理失敗保留失敗工作及輸出警告，不等同 Session 關閉失敗。
- 若先前 Core Session 清理無法確認，已結束的 Session無法安全重試，正常關閉仍被阻止，後續工作成功也不會解除此狀態。

若使用 pip 安裝，執行 `python -m pip install ".[webui]"` 後使用
`wavegen-tool-webui-launcher`。不使用 Tk 的直接伺服器模式可執行
`wavegen-tool-webui --port 8030`（或 `python -m wavegen_tool_webui.server`），
此模式不由 Launcher 管理。

## API 與維護

離線 Help 由 CLI、WebUI 使用指南及支援型號的中英文 Markdown 產生。修改指南、範本或資源後，於專案根目錄重新產生：

```sh
python scripts/generate_help.py --write
```

發行套件包含產生的資源；產生流程不需額外依賴。Help 沿用 WebUI 目前的語言與主題。

## 使用工作區

- 頁面初始為 Live 模式，未選取 Resource。
- 無硬體操作請在 Device Options 選擇 Dry-run或 Simulate 及規劃型號。
- 即時資料顯示適用通道、已設定波形、運作模式、可取得的觸發來源及讀回有效性。
- 尚未選取或辨識型號時保留兩張僅供顯示的通道卡片，數值未知且操作停用；確認型號後僅顯示適用通道。
- 基本控制包含波形設定、輸出設定及明確輸出操作。
- 讀取即時資料為明確刷新操作，沒有背景儀器監控。
- 雙通道關係僅在 Simulate 觀察，不適用 Product Live。

- 展開 Command Workbench，可依分類瀏覽及篩選指令並開啟工作區。
- 支援系統資訊與能力、所選通道的 Basic／Advanced 讀回、基本波形（Sine、Square、Ramp、Triangle、Pulse、DC、Noise、PRBS）、調變、Counted／Gated Burst、Frequency／List Sweep、所選通道的 OutputSetup 與 ON／OFF、全儀器 Sync、Bus Trigger、有界限的 Diagnostics，以及適用模式的雙通道狀態。
- 沒有可執行編輯器的項目顯示不可用原因。
- Dry-run 顯示支援的指令計畫，不變更模擬器或實體狀態。
- Live 需要明確選取 Resource、精確識別及 Core Product Live 接收。

- 波形與輸出設定使受影響輸出保持 OFF。
- Output ON 必須明確執行，Live 模式亦須取得Live 寫入授權；Bus Trigger 同樣需要授權。
- Output OFF 仍須遵守身分、安全與 Busy檢查。
- 未知或過期讀回不代表已確認 OFF。
- Bus Trigger 不等待播放完成。
- Diagnostics 僅在明確要求時消耗錯誤佇列，保留有界限的錯誤代碼，不保留任意儀器原始文字。

- 工作區將可編輯設定與底部最新成功結果區分開，後者整合目前讀回與成功工作結果，分別標示來源、時間及有效性。
- 通道選擇位於指令欄位。
- 系統資訊可在模擬及完成實機辨識後明確唯讀刷新；Dry-run 僅顯示規劃資訊。
- 波形設定整合連續、調變、突發與掃頻，沿用依型號提供的編輯器及觸發參數。
- 已確認為任意波形時，通道快捷入口開啟任意波形播放編輯器。
- 適用模式選擇 BUS 時，波形設定、追蹤及原生任意波形序列在觸發來源附近提供軟體觸發，不再有獨立指令入口。
- 明確點擊才發送全儀器觸發，不限於所選通道；表單編輯值不代表目前儀器狀態。
- 最新觸發結果與通道設定結果分開標示。
- 軟體序列保留 Trigger 步驟；同步分類保留同步輸出與相位同步。
- 原始工作結果由工作紀錄查閱，目前執行環境保留的讀回資料則可在結果明細選取。
- 設定依 Context、通道、指令及載波保留。
- 讀取設定明確刷新適用來源，只帶入本次取得的相容值，不寫入儀器；若有未套用修改則須確認才覆蓋。
- 讀取失敗、取消或拒絕覆蓋均保留設定。
- Simulate 支援完整波形、輸出及Sync 設定讀回；Live 使用已接收的 Basic 與 Advanced 讀回。
- 輸出設定可獨立修改負載、極性、電壓限制及自動量程。
- 五個勾選框選擇寫入項目；欄位固定顯示，未勾選時停用。
- 電壓上下限成對勾選；啟用限制須提供上下限，同時修改負載及上下限須明確指定限制狀態。
- 波形設定隨電壓參數設定負載；輸出設定可獨立修改負載並支援自訂阻抗。
- 數值輸入採欄位標示的固定單位（Hz、Vpp、V、s、邊緣時間 ns、bps、Sa/s、Ω），說明使用顯示單位及既有型號限制。
- 結果保留工程單位顯示。
- Sync 設定及 Sync ON 可在 Simulate 使用，Dry-run 可規劃 Sync 設定；明確 Sync OFF仍可在已接收的 Live Context 使用。
- 設定不會隱含啟用主輸出或 Sync。

- Canvas 預覽是草稿或目前讀回設定的本機理論或示意表示，不是擷取或量測。
- 未知或不完整讀回不以草稿值代替。
- 預覽互動不發送儀器指令。
- 縮放、平移、範圍及 Auto Fit 只影響本機顯示。
- 唯讀結果是讀回，不是已套用設定。
- Live 最近結果限定於目前成功識別；重新識別或離開連線後，舊結果僅保留於 History。
- History 與選取的詳情在工作階段內有界限地保留；選擇舊結果不變更目前儀器狀態或草稿。

## HTTP 與 SSE

瀏覽器透過 [Server-Sent Events](../contracts/wavegen-webui-api-contract.md#server-sent-events) 觀察 Job。
完成通知與詳細結果來自同一 Job 紀錄。串流中斷不會停止操作。

## 測試

從專案根目錄使用 `dev` 及 `webui` extras 執行重點測試：

```sh
uv run --locked --extra dev --extra webui pytest tests/webui tests/architecture
```

## 雙通道與 Arbitrary

- 雙通道型號在 Simulate 與 Dry-run 支援頻率／電壓耦合、Tracking（含聯合波形設定）、Combine 及明確群組輸出。
- Phase Sync 保留已設定相位值，不量測實體相位對齊。
- 兩種模式的 Group ON 皆須另行確認；Group OFF 不須確認。
- Group ON 不保證同時切換。
- 衝突關係必須明確解除。
- Product Live 不接收聯合操作。

- 支援 Arbitrary 的型號在 Simulate 與 Dry-run 提供 CSV、內建波形及揮發性記憶體來源。
- 上傳前選擇並檢查 CSV；上傳不會選取或播放波形。
- 另行 Apply 播放設定，再視需要明確啟用輸出。
- 所選通道的目錄顯示名稱與可用點數，不代表總記憶體使用量或下載的樣本。
- Clear All 必須確認。
- Native Arbitrary Sequence 使用 version 1 JSON、有順序的 Step Cards，以及 Bus 或 External Trigger。
- 載入 JSON 不會執行序列。
- Dry-run 不驗證記憶體容量或波形參照。
- 預覽有界限且為理論表示；內建波形為示意，不推算遺失的樣本或未知觸發等待。

## 工作流程

- Quick Output Preset（快速輸出預設）套用固定 Sine、Square 或 Triangle 設定並保持輸出 OFF。
- Timed Output（定時輸出）設定一種波形、啟用輸出、等待並關閉輸出。
- Output Cycle（輸出循環）沿用目前波形，包含最後一次 OFF 等待。
- Amplitude Ramp（振幅步進）在輸出 ON 時改變振幅，僅適用 Simulate 與 Dry-run。
- Frequency Step（頻率步進）執行一次原生頻率清單，包含最後停留時間。
- Waveform Sequence（波形序列）依序設定並執行最多 62 組波形及持續時間。

- 定時輸出、波形序列及自訂軟體序列的選擇器依分類顯示操作。
- 自訂軟體序列使用有順序的步驟卡片。
- 「循環次數」固定顯示，勾選「啟用循環」後可編輯。
- 未啟用時，儲存與檢查的序列只執行一次。
- 支援最多 250 步、10,000 次循環，及 1,000,000 次總步驟執行。
- 建立 Arbitrary 波形或原生序列須使用一次循環。
- JSON 載入／儲存採 Core 文件格式；載入不執行 Job，也不授予權限。
- 每個 CSV 上傳步驟均須明確重新選取 CSV；可攜式 JSON 中的路徑不授予主機檔案存取權。

- Run 前先 Review。
- 離線 Core 計畫顯示受影響通道、執行單位、排程等待及輸出／觸發意圖。
- 排程時間不包含通訊與未知觸發等待。
- 預覽顯示 ON／OFF 循環、振幅或頻率步進、定時波形切換，或軟體序列的預計通道狀態和等待。
- 快速輸出預設與定時輸出的計畫在檢查結果中顯示。
- 離線 Review 不驗證 Arbitrary 波形參照或可用記憶體，Software Sequence 內的操作亦同。
- Live 需要已接收的型號與操作、精確識別，以及明確的寫入授權（包含僅 OFF 的軟體序列）。
- 包含 Output ON的工作流程須在 Run 時明確確認。
- 受控輸出必須事先 OFF。
- 不會自動還原設定或隱含解除通道關係。

- 整份工作流程的 Run 占用同一前景 Job 槽位。
- Stop 提出合作式取消要求，須等待終態結果及清理證據；不是緊急停止。
- Quick Output Preset 開始執行後不可停止。
- 進度來自 Core最新檢查點，不是經過時間的估算。
- 完成、取消與失敗為不同結果。
- 逐通道清理分別回報嘗試 OFF 及已確認 OFF 的通道；未確認 OFF 不得視為安全關閉。
- Dry-run 只規劃，不變更儀器或模擬器狀態。
