# Wavegen Tool Core

`wavegen_tool_core` 是 Wavegen Tool 面向儀器行為的權威來源，負責型號身分識別、能力、請求接收、命令規劃、VISA/Backend 行為、模擬及硬體安全。CLI 與 WebUI 套件是 Core 的 Adapter，不得另行實作平行的身分識別、能力、SCPI、VISA 或安全機制。

## 用途與權責

Core 負責：

- 精確解析實機身分與已註冊型號；
- 型號能力，包括通道數與頻率限制；
- 請求與組態驗證；
- 靜態波形、調變、Burst、Sweep、List Sweep、輸出、狀態、觸發及錯誤佇列行為；
- 所選通道、耦合、追蹤與輸出安全規則；
- Resource 傳輸方式及 Backend 正規化；
- 實機 VISA 工作階段執行與清理；
- 無硬體的 dry-run 規劃及模擬器行為。

Core 是支援範圍、能力、實機接收與儀器安全的最終權威。Adapter 進行的驗證無法授權 Core 已拒絕的請求。

## 套件內容

下表並非全集；私有模組省略。

| 模組 | 責任 |
| --- | --- |
| `__init__.py` | 公開套件介面（`__all__`） |
| `identity.py`、`capabilities.py` | 精確識別、已註冊型號及功能能力 |
| `backends.py`、`transport.py`、`visa.py` | VISA、SCPI、連線接收與安全 |
| `simulator.py` | 無硬體模擬 |
| `arbitrary.py`、`dual_channel.py` | 任意波形及雙通道 |
| `software_sequence.py`、`basic_workflows.py` | 主機序列及工作流程 |
| `action_arguments.py`、`errors.py` | 共用引數及結構化錯誤 |

## Adapter 邊界

相依方向如下：

```text
CLI   -> Core
WebUI -> Core
```

Core 不得匯入 `wavegen_tool_cli` 或 `wavegen_tool_webui`。Adapter 負責輸入解析、呈現、序列化及各自的生命週期行為。Core 負責面向儀器的行為，並回傳結構化結果或錯誤。

`wavegen_tool_webui` 是已實作的選用 HTTP／WebUI Adapter，供 Browser 與 Desktop 使用。公開 HTTP 行為見 [WebUI 合約](../contracts/wavegen-webui-api-contract.md)；Python 整合應依賴 Core 公開介面，而非 WebUI 內部實作。

## 身分識別與型號登錄

- Core 的廠商 Registry 定義穩定的 vendor ID、顯示名稱、標準製造商名稱與製造商別名。
- 已註冊廠商 `keysight` 的顯示名稱為 `Keysight`，標準製造商名稱為 `Keysight Technologies`，別名為 `Agilent Technologies`。
- 每筆型號記錄將 model ID、標準型號名稱及顯示名稱對應至已註冊的廠商。
- Keysight 有三筆型號記錄。

- `keysight-33510b` (`33510B`)
- `keysight-33512b` (`33512B`)
- `keysight-33521b` (`33521B`)

- 實機識別及資源探索採用相同的 Core 查詢機制。
- Core 先將 `*IDN?` 回報的製造商解析至廠商，再於該廠商內比對回報的型號。
- 製造商名稱經大小寫與空白正規化後精確比對，包含已註冊製造商別名；型號則忽略大小寫與前後空白後精確比對。
- Core 拒絕重複或衝突的 Registry 記錄，未知、格式不正確、不支援或不相符的實機身分均採 fail-closed（預設拒絕）。
- 資源探索僅回報型號分類；實機控制仍須符合適用的 Core 支援政策。

dry-run 或模擬器可明確選擇已註冊的規劃用型號，但該選擇不能建立實體儀器的身分。一般實機操作使用精確偵測的身分；預期型號只能作為檢查條件，不能覆寫結果。

## 能力與所選通道

能力為 Core Registry 管理的資料：

| 型號 | 通道數 | Sine/Square/Pulse/Noise 共用頻率上限 |
| --- | ---: | ---: |
| 33510B | 2 | 20 MHz |
| 33512B | 2 | 20 MHz |
| 33521B | 1 | 30 MHz |

每項所選通道請求皆依解析後的 Profile 進行檢查。單通道 33521B 拒絕 Channel 2。

對雙通道實機，獨立的狀態變更操作會採 fail-closed，除非頻率耦合、電壓耦合、Channel 1 追蹤及 Channel 2 追蹤皆回報為 OFF。Core 不會自動停用耦合或追蹤。唯讀狀態查詢不需要此獨立通道防護。

波形及輸出設定只關閉所選通道的輸出，並保持 OFF。開啟輸出是另一項明確操作。

## 明確的雙通道操作

`run_dual_channel(action, arguments, model=...)` 規劃命令。模擬執行使用 `run_dual_channel(action, arguments, resource=..., backend=..., resource_manager_factory=...)` 搭配模擬器 Factory；貢獻者實機驗證使用 `run_dual_channel(action, arguments, resource=..., backend=..., support_policy_mode="validation", expected_model_id=...)`，對精確符合貢獻者驗證範圍的型號執行。
[CLI 指南](../cli/README.zh-TW.md#雙通道操作) 說明命令，[Worker 合約](../contracts/wavegen-worker-contract.md#dual-channel-arguments) 定義結構化引數。獨立寫入不會繞過一般的獨立通道防護。耦合更新要求兩個輸出皆為 OFF。Group OFF 確認兩個輸出皆為 OFF，不改變拓樸。Software Sequence 使用相同操作，並在清理時確認受影響的輸出皆為 OFF，不會擅自停用耦合、追蹤或 Combine。

## Workflow 進度觀測與 CSV 檢查

- 公開的 `run_software_sequence` 與 `run_basic_workflow` API 接受選填的 `progress_callback`，於實際 preflight、步驟及 cleanup 檢查點回報不可變的 `WorkflowProgress` 快照。
- 這僅供觀測；既有結果、例外及取消 Event 仍為權威。
- `inspect_arbitrary_csv` 重用既有上傳 Parser，在不存取 VISA 的情況下回傳不可變的 `ArbitraryCsvInspection` 統計及有界索引樣本。
- Callback 與 Preview 合約請參閱 [Core Integration](#core-整合介面)。

## Dry-run、模擬器與實機模式

dry-run 驗證已註冊的規劃用型號、所選通道、請求的組態及安全限制，再回傳依序排列的 SCPI 計畫。它不會建立 VISA Resource Manager、開啟 Resource、查詢 `*IDN?`、傳送 SCPI 或變更硬體。

模擬器提供具確定性、程序內的無硬體狀態。獨立 CLI 支援已註冊 Profile，並為雙通道型號維持獨立通道狀態。新的獨立 CLI 程序從全新狀態開始；直接呼叫端可重複使用模擬器模組提供的物件以保留狀態。模擬器行為不等於硬體驗證。

- 實機操作會在開啟唯一明確指定的 Resource 前，驗證傳輸方式與 Backend。
- Core 解析精確身分，並在執行該操作專屬的實機 I/O 前套用適用的支援與安全檢查。
- 不允許型號覆寫或自動切換 Backend。
- `system` 明確選用 IVI（`@ivi`）；`@py` 明確選用 PyVISA-py。所選 Backend 無法載入時，操作會失敗。

## VISA 與 Backend 邊界

直接識別與控制操作僅接受 USB 及 TCPIP/LAN Resource：

| 選擇器 | Core Backend 身分 | 實機傳輸範圍 |
| --- | --- | --- |
| 省略、空字串或 `system`（大小寫不敏感） | `system_visa` | USB 與 TCPIP/LAN |
| `@py` | `pyvisa_py` | 僅 TCPIP/LAN |
| `@bt` | `pyvisa_bt` | 無 Product Live 或實機驗證開放範圍 |

安裝 VISA 執行環境並不授予型號或連線支援。資源探索是獨立且明確的診斷操作，不會擴大識別／控制的邊界。僅實機探索（live-only discovery）在 `system` Backend 檢查 USB、TCPIP 與 ASRL 候選，在 `@py` 僅檢查 TCPIP 候選；探索到 ASRL 資源不授予其識別或控制支援。

## 輸出安全與 Fail-closed 行為

Core 拒絕缺少 metadata、不支援的傳輸方式或 Backend 組合、格式不正確或不支援的身分、預期型號不符、不可用的通道、無效的參數組合、不安全的耦合／追蹤狀態及驗證失敗。一般操作不使用 `*RST`、preset 或 setup recall。

識別及唯讀診斷不會開啟輸出。組態設定不會隱含開啟輸出。整台儀器的觸發操作傳送一次 `*TRG`，並非所選通道操作。

## 公開套件介面

受支援的頂層 import 邊界為 `wavegen_tool_core`，提供組態與結果型別、結構化錯誤、身分及 Backend 輔助功能、模擬器基本元件，以及識別、資源列出、狀態、錯誤佇列讀取、波形設定、掃頻、輸出、Bus 觸發、Sync 設定與輸出、Arbitrary 操作與 CSV 檢查、雙通道操作、Software Sequence、Basic Workflows、進階模式與設定讀回及正弦波振幅更新的 Core 操作，包含 `plan_*` 規劃匯出（`plan_dual_channel`、`plan_software_sequence`、`plan_basic_workflow`）與對應的 `run_*` 操作。完整匯出清單以 `wavegen_tool_core/__init__.py` 的 `__all__` 為準。本 README 為公開 API 概覽，僅給最小呼叫形狀；完整簽名以程式碼與合約為準。

部分型號 Registry、能力及多 Profile 模擬器的輔助功能保留在各自的 Core 子模組。下游 Adapter 應優先使用套件根目錄已匯出的操作，不得匯入底線開頭的實作輔助功能或直接組合 SCPI。

## 測試

Core 測試預設不使用硬體。使用 dry-run、模擬器或 fake VISA 工作階段涵蓋規劃、驗證、路由、安全及錯誤路徑。參閱專案的 [Testing Guidelines](../testing-guidelines.md)。

## 獨立設定讀回

- Core 匯出 `query_waveform_settings`（`WaveformSettingsResult`）、`query_output_settings`（`OutputSettingsResult`）與 `query_sync_settings`（`SyncSettingsResult`）。
- 這些操作獨立查詢目前設定，不寫入、不改變輸出或單位，也不清空錯誤佇列。
- Waveform 與 Output 依通道查詢；Sync 為儀器層級，回傳實際來源通道。
- 基本波形僅回傳目前波形及適用設定；振幅保留儀器回報單位，高低電位以伏特表示，相位正規化為度。
- Advanced Mode 維持僅回報啟用中模式的合約，Burst 相位以度表示。
- 當 `internal_function` 為 `prbs` 時，既有 `internal_frequency_hz` 欄位表示 bit/s 的位元率；合法 AM 深度可讀至 120%，不擴大設定接收範圍。
- 這些設定讀回操作支援模擬與明確的貢獻者實機驗證，不屬於 Product Live。模擬時傳入 `resource=...` 與使用模擬器 Factory 的 `resource_manager_factory=...`；貢獻者實機驗證時傳入 `resource=...` 與 `support_policy_mode="validation"`。
- 既有 status、任意波形目錄及雙通道檢查維持原有合約。

## Core 整合介面

`wavegen_tool_core` 為 CLI 與其他 Adapter 共用的儀器行為邊界。呼叫端提供操作輸入並處理呈現；Core 負責身分、能力、接收、SCPI 規劃與執行、VISA、模擬及安全。

### 公開 Import 邊界

- 單一根目錄 distribution `wavegen-tool` 安裝 Core，使用 `wavegen_tool_core` 匯入；Core 不得匯入 CLI 或 WebUI。
- 優先使用套件根目錄匯出的組態／結果型別、結構化錯誤、識別與 Backend Helper、模擬及操作介面，包含 Arbitrary、雙通道、Software Sequence、Basic Workflows、Sync、進階模式與設定讀回操作及 `plan_*` 規劃匯出。完整匯出清單以 `wavegen_tool_core/__init__.py` 的 `__all__` 為準；本概覽僅給最小呼叫形狀，完整簽名以程式碼與合約為準。
- 完整型號／能力 Registry、多 Profile 模擬器 Factory 等未匯出的特定 Helper 保留於 Core 子模組。底線開頭的 Helper 及內部 SCPI Builder 不屬於 Adapter API。
- Adapter 不得重作型號比對、能力決策、SCPI、VISA Session、通道防護或輸出安全。

### 規劃型號與實體身分

Dry-run 與模擬使用精確已註冊的 `keysight-33510b`、`keysight-33512b` 或 `keysight-33521b`，不得將規劃身分當成實際偵測結果。

- Live 僅開啟明確 Resource 並查詢 `*IDN?`，回應須含精確四個非空欄位。
- 一般 Product 模式的製造商／型號須符合 Product Live 範圍；明確 Contributor Validation 模式可另外接收已註冊 33510B。
- 接受製造商 `Keysight Technologies` 與 `Agilent Technologies`。
- Adapter 提供的預期型號只作為比對防護，須等於實際身分解析的 Canonical Model ID，不得取代偵測身分。

### 能力查詢與接收

先解析 Canonical Model ID，再查詢能力與型號專屬規劃。通道及頻率限制見[支援型號](supported-models.zh-TW.md)。

- 寫入前驗證完整請求，包括型號、通道、波形、電壓表示、調變或 Burst 選項組、Sweep／List、輸出、Trigger 及安全條件。
- 不完整的選項組及互斥模式在執行前拒絕。
- CLI 的所選通道預設為 1，但呼叫端仍須傳給 Core；33521B 不接受 CH2。
- 雙通道實機的獨立狀態變更前，Core 查詢頻率耦合、電壓耦合及兩個 Tracking 狀態；啟用、無法判定或失敗皆拒絕，不修改這些狀態。

### 支援政策

一般 Product Live 限於 33512B 與 33521B 的已開放操作。33510B 支援無硬體規劃與 Contributor Validation，不授予一般 Product Live，也不自動更新支援資訊。不得由相近型號、Dry-run、模擬、Resource 字串或安裝的 Backend 推斷支援。

### Dry-run 邊界

Dry-run 驗證規劃型號並回傳有序、結構化且 `executed` 為 false 的命令計畫。不建立 VISA Resource Manager、不開啟 Resource、不查詢身分、不傳送 SCPI、不變更裝置；不代表實機驗證。

### Arbitrary 操作

- `run_arbitrary(command, arguments, model=...)` 進行無 VISA 規劃；以 `run_arbitrary(command, arguments, resource=..., backend=..., resource_manager_factory=...)` 搭配模擬器 Factory 執行模擬。實體執行限於明確 Contributor Validation：傳入 `resource=...` 與 `support_policy_mode="validation"`。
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

### Software Sequence 與 Basic Workflows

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

### 模擬邊界

模擬使用 Core 的記憶體 Resource Manager 與狀態。已註冊 Profile 提供確定性規劃及通道行為；跨呼叫狀態須共用模擬器 State／Factory。

Worker 使用獨立指令合約。Dry-run 與模擬接受規劃型號；第一個已接收的模擬 Job 綁定持續的型號感知 Core 模擬狀態，Dry-run 不綁定，後續不能自動換型號。

Worker Live 遵循 Core Product 支援，實際偵測身分為權威；選用 `expected_model_id` 只作為不相符防護。不應由較廣的 Core／Direct CLI 推斷 Worker 功能。

### Live Resource 與 Backend 邊界

Live 須明確提供精確 Resource；Core 在建立 Resource Manager 前分類並驗證：

| 選擇 | 正規化 Backend | Direct Live 傳輸 |
| --- | --- | --- |
| 省略、空字串或 `system`（大小寫不敏感） | `system_visa` | USB、TCPIP/LAN |
| `@py` | `pyvisa_py` | 僅 TCPIP/LAN |
| `@bt` | `pyvisa_bt` | 無 |

`system` 明確選用 IVI（`@ivi`）；`@py` 明確選用 PyVISA-py。`PYVISA_LIBRARY` 無法覆寫 Wavegen 選用的 wrapper 或指定自訂 VISA 程式庫。Backend 載入失敗時不會自動切換。Direct Identify／Control 拒絕 GPIB、ASRL、PXI、VXI、未知 Transport 與未支援的 Backend／Transport 組合。

一般實機不掃描、猜測、推斷或自動選取 Resource；僅明確資源列出診斷會探索。僅實機探索在 `system` Backend 檢查 USB、TCPIP 與 ASRL 候選，在 `@py` 僅檢查 TCPIP 候選；探索到 ASRL 資源不授予其識別或控制支援。列出不代表允許控制。

### SCPI 規劃與執行

- Core 負責命令建構、順序、寫入、有界限查詢、驗證、Timeout、Session 及清理。
- Adapter 負責參數解析、使用者確認、文字／JSON／JSONL 呈現、退出碼映射與 Adapter 專屬產物。
- 實機狀態變更僅設定所選通道；波形及輸出設定開始時關閉該輸出並維持 OFF。僅明確 Output ON 開啟輸出。
- Identify、Status、錯誤讀取及設定不隱含開啟輸出，Core 不使用 `*RST`。
- System VISA USB Session 清理會在關閉 Resource 與 Resource Manager 前嘗試 Return-to-local；清理失敗維持結構化 Core 錯誤，Adapter 不得隱藏。

## 相關文件

- [Core 整合](#core-整合介面)
- [支援型號](supported-models.zh-TW.md)
- [CLI 指南](../cli/README.zh-TW.md)
- [Testing Guidelines](../testing-guidelines.md)
- [Worker 合約](../contracts/wavegen-worker-contract.md)
