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
- Callback 與 Preview 合約請參閱 [Core Integration](integration.zh-TW.md)。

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

## 驗證

Core 測試預設不使用硬體。使用 dry-run、模擬器或 fake VISA 工作階段涵蓋規劃、驗證、路由、安全及錯誤路徑。參閱專案的 [Testing Guidelines](../testing-guidelines.md)。

```powershell
uv run python -m pytest tests/core -q -p no:cacheprovider --basetemp .tmp_tests/core
```

## 獨立設定讀回

- Core 匯出 `query_waveform_settings`（`WaveformSettingsResult`）、`query_output_settings`（`OutputSettingsResult`）與 `query_sync_settings`（`SyncSettingsResult`）。
- 這些操作獨立查詢目前設定，不寫入、不改變輸出或單位，也不清空錯誤佇列。
- Waveform 與 Output 依通道查詢；Sync 為儀器層級，回傳實際來源通道。
- 基本波形僅回傳目前波形及適用設定；振幅保留儀器回報單位，高低電位以伏特表示，相位正規化為度。
- Advanced Mode 維持僅回報啟用中模式的合約，Burst 相位以度表示。
- 當 `internal_function` 為 `prbs` 時，既有 `internal_frequency_hz` 欄位表示 bit/s 的位元率；合法 AM 深度可讀至 120%，不擴大設定接收範圍。
- 這些設定讀回操作支援模擬與明確的貢獻者實機驗證，不屬於 Product Live。模擬時傳入 `resource=...` 與使用模擬器 Factory 的 `resource_manager_factory=...`；貢獻者實機驗證時傳入 `resource=...` 與 `support_policy_mode="validation"`。
- 既有 status、任意波形目錄及雙通道檢查維持原有合約。

## 文件

- [Core 整合介面](integration.zh-TW.md)
- [支援型號](supported-models.zh-TW.md)
- [CLI 技術文件](../cli/README.zh-TW.md)
- [Testing Guidelines](../testing-guidelines.md)
- [Wavegen Worker 合約](../contracts/wavegen-worker-contract.md)
- [變更紀錄](../../CHANGELOG.md)
