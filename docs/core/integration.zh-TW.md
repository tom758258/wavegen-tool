# Core 整合介面

`wavegen_tool_core` 為 CLI 與其他 Adapter 共用的儀器行為邊界。呼叫端提供操作輸入並處理呈現；Core 負責身分、能力、接收、SCPI 規劃與執行、VISA、模擬及安全。

## 公開 Import 邊界

- 單一根目錄 distribution `wavegen-tool` 安裝 Core，使用 `wavegen_tool_core` 匯入；Core 不得匯入 CLI 或 WebUI。
- 優先使用套件根目錄匯出的組態／結果型別、結構化錯誤、識別與 Backend Helper、模擬及操作介面，包含 Arbitrary、雙通道、Software Sequence、Basic Workflows、Sync、進階模式與設定讀回操作及 `plan_*` 規劃匯出。完整匯出清單以 `wavegen_tool_core/__init__.py` 的 `__all__` 為準；本概覽僅給最小呼叫形狀，完整簽名以程式碼與合約為準。
- 完整型號／能力 Registry、多 Profile 模擬器 Factory 等未匯出的特定 Helper 保留於 Core 子模組。底線開頭的 Helper 及內部 SCPI Builder 不屬於 Adapter API。
- Adapter 不得重作型號比對、能力決策、SCPI、VISA Session、通道防護或輸出安全。

## 規劃型號與實體身分

Dry-run 與模擬使用精確已註冊的 `keysight-33510b`、`keysight-33512b` 或 `keysight-33521b`，不得將規劃身分當成實際偵測結果。

- Live 僅開啟明確 Resource 並查詢 `*IDN?`，回應須含精確四個非空欄位。
- 一般 Product 模式的製造商／型號須符合 Product Live 範圍；明確 Contributor Validation 模式以相同操作進行驗證，包含 Product Live 連線範圍外的組合。
- 接受製造商 `Keysight Technologies` 與 `Agilent Technologies`。
- Adapter 提供的預期型號只作為比對防護，須等於實際身分解析的 Canonical Model ID，不得取代偵測身分。

## 能力查詢與接收

先解析 Canonical Model ID，再查詢能力與型號專屬規劃。通道及頻率限制見[支援型號](supported-models.zh-TW.md)。

- 寫入前驗證完整請求，包括型號、通道、波形、電壓表示、調變或 Burst 選項組、Sweep／List、輸出、Trigger 及安全條件。
- 不完整的選項組及互斥模式在執行前拒絕。
- CLI 的所選通道預設為 1，但呼叫端仍須傳給 Core；33521B 不接受 CH2。
- 雙通道實機的獨立狀態變更前，Core 查詢頻率耦合、電壓耦合及兩個 Tracking 狀態；啟用、無法判定或失敗皆拒絕，不修改這些狀態。

## 支援政策

Product Live 依各型號能力與[支援型號](supported-models.zh-TW.md)的連線範圍支援 33510B、33512B 與 33521B：33510B 不支援任意波形，33521B 不支援雙通道操作，33512B 須使用 `system` Backend（該型號拒絕 `@py`）。Contributor Validation 不改變此支援範圍。不得由相近型號、Dry-run、模擬、Resource 字串或安裝的 Backend 推斷支援。

## Dry-run 邊界

Dry-run 驗證規劃型號並回傳有序、結構化且 `executed` 為 false 的命令計畫。不建立 VISA Resource Manager、不開啟 Resource、不查詢身分、不傳送 SCPI、不變更裝置；不代表實機驗證。

## Arbitrary 操作

- `run_arbitrary(command, arguments, model=...)` 進行無 VISA 規劃；以 `run_arbitrary(command, arguments, resource=..., backend=..., resource_manager_factory=...)` 搭配模擬器 Factory 執行模擬。實體執行傳入 `resource=...` 與一般 Core 選項；Contributor Validation 另加 `support_policy_mode="validation"`。
- 命令及引數依 [Worker Arbitrary 合約](../contracts/wavegen-worker-contract.md#command-arguments)；CSV 由 Core 開啟。從本機 JSON 載入序列可使用 `read_arbitrary_sequence_file(path)`。

使用 `inspect_arbitrary_csv(path, preview_max_points=2000)` 檢查檔案，與上傳共用 CSV Parser。不可變的 `ArbitraryCsvInspection` 包含：

| 欄位 | 內容 |
| --- | --- |
| `sample_count`、`min_sample`、`max_sample` | 依解析後 Float32 值計算 |
| `allocation_points` | 128 點對齊 |
| `preview_representation`、`preview` | 依索引順序的零起算索引／值 |

- 預覽的 `samples` 於預算足夠時回傳所有樣本；`min-max` 保留端點與內部分桶極值；`none` 不回傳樣本。
- 預算為 0（僅統計）或 4 至 10000 的整數，無效檔案及預算引發 `WaveformParameterError`。
- 檢查不存取 VISA、不修改模擬器，也不驗證型號支援、可用記憶體、名稱衝突或實際播放。上傳仍獨立驗證檔案與儀器；Adapter 應保持已檢查檔案內容不變。
- 記憶體資訊採用所選通道的目錄與剩餘點數查詢；上傳要求所選輸出 OFF，不變更選取。
- USB 上傳依編碼 Binary Block 大小增加寫入及完成查詢的 VISA Timeout；讀回或處理傳輸失敗前恢復原逾時。
- Configure 與 Clear 關閉所選輸出；Clear 須 `confirm_clear=True`，並重新載入預設 Arbitrary 波形。

底層 DATA、FUNCtion、FORMat、TRIGger 語意見 [Keysight Trueform Programming Guide](https://www.keysight.com/us/en/assets/9018-03714/service-manuals/9018-03714.pdf)。

## Software Sequence 與 Basic Workflows

| API | 規劃／執行 |
| --- | --- |
| `run_software_sequence(document, model=...)` | 無硬體規劃；模擬執行提供 `resource=...` 與使用模擬器 Factory 的 `resource_manager_factory=...`，貢獻者實機驗證提供 `resource=...`、`support_policy_mode="validation"` 與 `expected_model_id=...`。見[文件格式](../contracts/wavegen-worker-contract.md#software-sequences)。 |
| `run_basic_workflow(action, arguments, model=...)` | 規劃指定工作流程；模擬提供 `resource=...` 與 `resource_manager_factory=...`，已開放 Live 使用一般 Core 選項，貢獻者實機驗證提供 `support_policy_mode="validation"` 與 `expected_model_id=...`。見 [Worker 工作流程欄位](../contracts/wavegen-worker-contract.md#basic-workflows)；輸出確認由 Adapter 處理。 |

兩個 API 接受 `threading.Event` 作為 `cancel_event`，於操作間檢查並喚醒等待。選用 `progress_callback` 接收不可變的 `WorkflowProgress`：

- 執行回報 `preflight`、`execution`、`cleanup`，各有 `started`／`completed` Checkpoint。
- 執行快照含 1 起算的 `current_loop`、`current_step`、`current_action`；執行外為 None。
- `completed_step_executions`、`execution_units`、`completed_loops` 使用既有計數，只有成功步驟推進完成數。
- Frequency Step 回報單一原生 List 操作，不估算頻率點進度；規劃不呼叫 Callback。
- 無效請求可能在任何觀測前失敗，Preflight 失敗不開始執行。Cleanup Completed 只表示清理嘗試返回，不代表確認 OFF；結果或例外仍為權威。
- Callback 於呼叫執行緒同步執行，須快速、不阻塞、不進行儀器 I/O、不重入 Core。一般 Callback 例外隔離，KeyboardInterrupt 不忽略。
- 使用既有 Cancel Event 取消；顯示進度時只保留最新快照，避免無界限歷史。慢 Callback 會延遲執行或清理；此 Python API 不增加 CLI 或 Worker 進度事件。

振幅更新 `update_sine_amplitude` 要求已啟用的 Vpp sine，依偵測通道、負載與 Offset 驗證單一電壓寫入；最終安全 OFF 由工作流程負責。

- 第一次設定寫入前驗證整份序列並確認將控制的輸出皆 OFF；Bus Trigger 使初始檢查涵蓋所有主輸出。
- 各步使用既有 Core 操作及獨立儀器 Session；其他控制器可能在步驟間變更儀器，主機等待不代表硬體觸發或播放完成。
- Core 於嘗試 ON 前追蹤通道，完成、失敗或可控制中斷時嘗試 OFF 並驗證讀回。即使所有步驟完成，清理失敗仍會回報；先前設定及 Arbitrary 記憶體修改保留至操作人員變更。

## 模擬邊界

模擬使用 Core 的記憶體 Resource Manager 與狀態。已註冊 Profile 提供確定性規劃及通道行為；跨呼叫狀態須共用模擬器 State／Factory。

Worker 使用獨立指令合約。Dry-run 與模擬接受規劃型號；第一個已接收的模擬 Job 綁定持續的型號感知 Core 模擬狀態，Dry-run 不綁定，後續不能自動換型號。

Worker Live 遵循 Core Product 支援，實際偵測身分為權威；選用 `expected_model_id` 只作為不相符防護。不應由較廣的 Core／Direct CLI 推斷 Worker 功能。

## Live Resource 與 Backend 邊界

Live 須明確提供精確 Resource；Core 在建立 Resource Manager 前分類並驗證：

| 選擇 | 正規化 Backend | Direct Live 傳輸 |
| --- | --- | --- |
| 省略、空字串或 `system`（大小寫不敏感） | `system_visa` | USB、TCPIP/LAN |
| `@py` | `pyvisa_py` | 僅 TCPIP/LAN，33512B 除外（拒絕） |
| `@bt` | `pyvisa_bt` | 無 |

`system` 明確選用 IVI（`@ivi`）；`@py` 明確選用 PyVISA-py。`PYVISA_LIBRARY` 無法覆寫 Wavegen 選用的 wrapper 或指定自訂 VISA 程式庫。Backend 載入失敗時不會自動切換。Direct Identify／Control 拒絕 GPIB、ASRL、PXI、VXI、未知 Transport 與未支援的 Backend／Transport 組合。

一般實機不掃描、猜測、推斷或自動選取 Resource；僅明確資源列出診斷會探索。僅實機探索在 `system` Backend 檢查 USB、TCPIP 與 ASRL 候選，在 `@py` 僅檢查 TCPIP 候選；探索到 ASRL 資源不授予其識別或控制支援。列出不代表允許控制。

## SCPI 規劃與執行

- Core 負責命令建構、順序、寫入、有界限查詢、驗證、Timeout、Session 及清理。
- Adapter 負責參數解析、使用者確認、文字／JSON／JSONL 呈現、退出碼映射與 Adapter 專屬產物。
- 實機狀態變更僅設定所選通道；波形及輸出設定開始時關閉該輸出並維持 OFF。僅明確 Output ON 開啟輸出。
- Identify、Status、錯誤讀取及設定不隱含開啟輸出，Core 不使用 `*RST`。
- System VISA USB Session 清理會在關閉 Resource 與 Resource Manager 前嘗試 Return-to-local；清理失敗維持結構化 Core 錯誤，Adapter 不得隱藏。
