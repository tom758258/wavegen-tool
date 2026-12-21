# Wavegen Tool CLI 使用指南

本指南適用於使用隨附 CLI 執行檔或已安裝 `wavegen-tool` 指令設定支援波形產生器的操作人員，重點為一般命令列操作、執行模式與輸出安全。支援的型號、Backend 與操作範圍見[支援型號](../core/supported-models.zh-TW.md)。

## 選擇介面（Choose Your Interface）

Windows 發行包提供三種操作入口，皆共用相同的波形產生器 Core；瀏覽器 WebUI 與 Desktop 使用相同的圖形操作流程。

| 執行檔 | 操作介面 | 適用情境 |
| --- | --- | --- |
| `wavegen-tool.exe` | CLI 命令列 | 終端機操作、腳本與自動化 |
| `wavegen-tool-webui-launcher.exe` | 瀏覽器 WebUI | 在本機瀏覽器中操作圖形介面 |
| `Wavegen Tool.exe` | Desktop | 在獨立應用程式視窗中操作圖形介面 |

本指南說明 CLI。圖形操作請使用瀏覽器 WebUI 或 Desktop 及其隨附離線說明。私有的 `wavegen-tool-webui-host.exe` 由 Desktop 與 Launcher 管理，不是第四個操作入口。請勿以多個程序同時控制同一台實體儀器。

## 啟動 CLI（Start The CLI）

先將 Windows ZIP 完整解壓縮至同一個資料夾，並保留所有檔案與共用的 `_internal` 資料夾。在解壓後的資料夾中開啟 PowerShell，檢查 CLI：

```powershell
.\wavegen-tool.exe --help
```

本指南範例使用 Windows 執行檔寫法。已安裝的 Python 發行版提供相同的 `wavegen-tool` 指令；將範例中的 `.\wavegen-tool.exe` 換成 `wavegen-tool` 即可。

## 開啟使用指南（Open The User Guide）

指南以預設瀏覽器離線開啟，不需啟動 WebUI 或連接儀器。預設語言為英文：

```powershell
.\wavegen-tool.exe user-guide
.\wavegen-tool.exe user-guide --lang zh-TW
.\wavegen-tool.exe configure-sine --help
```

各指令的精確參數請用 `<command> --help` 查詢。

## 選擇執行模式（Choose An Execution Mode）

| 模式 | 參數 | 行為 |
| --- | --- | --- |
| 模擬（Simulate） | `--simulate` | 記憶體模擬器，不連線 |
| 僅規劃（Dry-run） | `--dry-run` | 檢查 SCPI 計畫，不連線 |
| 實機（Live） | `--resource <exact resource>` | 明確選取 Resource，依型號及功能支援範圍操作 |

僅規劃（Dry-run）與模擬（Simulate）使用已註冊的 `--model`（省略 `--model` 時預設 `keysight-33521b`）。實機（Live）以實際 IDN 為準，不能覆寫型號；實機命令請省略 `--model`。為維持相容，波形、任意波形（Arbitrary）、`configure-output` 與 `configure-sync` 命令在實機亦接受明確提供的原預設值 `keysight-33521b`；直接、雙通道、工作流程與軟體序列實機命令在存取 VISA 前拒絕明確提供的 `--model`。完整界線見 [Direct CLI 共用選項](README.zh-TW.md#direct-cli-共用選項)。離線結果不代表實機驗證。

## 第一次模擬操作（First Simulated Run）

設定 1 kHz、0.1 Vpp 正弦波（Sine）；輸出保持 OFF。模擬的一次性 CLI 呼叫不保留跨程序狀態，持續狀態請使用 Worker。

```powershell
.\wavegen-tool.exe configure-sine --simulate --model keysight-33521b --frequency-hz 1000 --amplitude-vpp 0.1
.\wavegen-tool.exe configure-sine --dry-run --model keysight-33521b --frequency-hz 1000 --amplitude-vpp 0.1
```

## 連接儀器（Connect To An Instrument）

| Backend | USB | TCPIP / LAN |
| --- | --- | --- |
| `system` | 是 | 是 |
| `@py` | 否 | 是 |
| `@bt` | 否 | 否 |

- 先明確列出資源，再由操作人員設定 `WAVEGEN_TOOL_RESOURCE` 為所選儀器的精確 VISA Resource。
- 選擇對應 Backend：`system` 選用 IVI（`@ivi`），`@py` 選用 PyVISA-py，不會自動切換 Backend。
- `--live-only` 會開啟資源並查詢 IDN；一般列出不開啟儀器。
- 三種型號皆依其能力支援 Product Live。33512B 須使用 `system` Backend，不支援 `@py`。

```powershell
.\wavegen-tool.exe list-resources --backend system
.\wavegen-tool.exe list-resources --backend '@py'
.\wavegen-tool.exe identify --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend system --json
.\wavegen-tool.exe identify --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend '@py' --json
```

上述兩個 identify 範例擇一執行；`@py` 僅適用 TCPIP。

## 輸出與安全（Output And Safety）

- 先檢查負載（Load）、振幅（Amplitude）、偏移（Offset）、接地及通道。
- 一般組態設定使受影響輸出保持 OFF。只有明確 `output --state on` 或明確啟動包含 Output ON 的工作流程／Software Sequence 才可開啟主輸出。
- 結束時明確關閉輸出並讀取狀態；未知狀態不能當成 OFF。
- Ctrl+C 或 Worker Stop 不等於緊急關閉輸出。

### 明確授權的實機正弦波操作範例（Explicitly Authorized Live Sine Example）

此範例僅供已確認安全接線、接地、負載與通道的操作人員分段執行，不是一般測試。

先選取確切 Resource；確認偵測型號為支援實機的 33510B、33512B 或 33521B，且 CH1 與所需操作皆符合支援政策。此範例假設實際負載為 50 Ω；請依實際條件選擇安全參數。

```powershell
$env:WAVEGEN_TOOL_RESOURCE = "<your exact VISA resource>"
$backend = "system" # USB or TCPIP; use "@py" only for TCPIP
.\wavegen-tool.exe identify --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --json
.\wavegen-tool.exe status --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --json
```

確認識別成功、通道及目前輸出狀態。先確認安全 OFF，再設定波形並讀回。

```powershell
.\wavegen-tool.exe configure-sine --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --frequency-hz 1000 --amplitude-vpp 0.1 --offset-v 0 --load 50 --json
.\wavegen-tool.exe status --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --json
```

確認設定成功且輸出 OFF，讀回頻率、振幅等適用值。只有在確定實體負載及訊號安全、需要輸出時，才另行執行：

```powershell
.\wavegen-tool.exe output --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --state on --json
.\wavegen-tool.exe status --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --json
```

結束時或發生可控制的失敗時，明確關閉輸出並確認：

```powershell
.\wavegen-tool.exe output --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --state off --json
.\wavegen-tool.exe status --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend $backend --channel 1 --json
```

任一步驟失敗都不要繼續開啟輸出；若通訊中斷或無法確認 OFF，請使用儀器的實體安全控制並直接確認。程序中斷不保證 OFF。

## 系統資訊與讀回（System Information And Readback）

`capabilities` 顯示規劃能力，`status` 及 `readback-advanced` 讀取目前狀態；獨立波形（Waveform）、輸出（Output）及同步（Sync）讀回（`readback-waveform`、`readback-output`、`readback-sync`）在型號與連線支援範圍內支援實機，亦可模擬；讀回不改變設定或輸出。`read-errors` 會消耗錯誤佇列。

```powershell
.\wavegen-tool.exe capabilities --model keysight-33512b --json
.\wavegen-tool.exe status --simulate --model keysight-33512b --channel 2 --json
.\wavegen-tool.exe readback-waveform --simulate --model keysight-33512b --channel 2 --json
.\wavegen-tool.exe readback-output --simulate --model keysight-33521b --channel 1 --json
.\wavegen-tool.exe readback-sync --simulate --model keysight-33512b --json
```

## 基本波形設定（Basic Waveform Configuration）

在型號與連線支援範圍內，實機支援正弦波（Sine）、方波（Square）、斜坡波（Ramp）、三角波（Triangle）、脈衝波（Pulse）、直流（DC）、雜訊（Noise）、PRBS，亦可僅規劃（Dry-run）與模擬。使用對應的 `configure-* --help` 查詢參數。通道預設 1，振幅使用 Vpp；負載與實際終端必須一致。

```powershell
.\wavegen-tool.exe configure-square --dry-run --model keysight-33521b --frequency-hz 1000 --amplitude-vpp 0.1 --duty-cycle-percent 50
.\wavegen-tool.exe configure-pulse --dry-run --model keysight-33521b --frequency-hz 1000 --pulse-width-s 0.0001 --amplitude-vpp 0.1 --edge-time-s 0.00000001 --load 50
```

## 調變、訊號相加與突發（Modulation, Sum And Burst）

依載波與型號，在支援範圍內實機支援 AM、FM、PM、FSK、BPSK、PWM、訊號相加（Sum），以及計數突發（Counted Burst）與閘控突發（Gated Burst），包含非正弦調變波形、雙通道型號的另一通道調變、非零 Burst 起始相位與明確的觸發延遲（Trigger Delay）。使用完整參數組；型號能力見支援型號。

```powershell
.\wavegen-tool.exe configure-sine --dry-run --model keysight-33521b --frequency-hz 1000 --amplitude-vpp 0.1 --fm-frequency 5 --fm-deviation 100
.\wavegen-tool.exe configure-sine --dry-run --model keysight-33521b --frequency-hz 1000 --amplitude-vpp 0.1 --burst-count 3 --burst-period-s 0.1
```

## 掃頻與頻率清單掃頻（Frequency Sweep And List Sweep）

線性與對數掃頻使用起止頻率與時間，在型號與連線支援範圍內支援實機，包含外部觸發（External）與明確的觸發延遲（Trigger Delay）。清單掃頻（List Sweep）最多 128 個頻率；立即（Immediate）觸發使用共用停留時間（Dwell time），匯流排（Bus）模式省略停留時間並另行觸發。

```powershell
.\wavegen-tool.exe configure-sine-sweep --dry-run --model keysight-33521b --start-frequency-hz 1000 --stop-frequency-hz 10000 --spacing logarithmic --sweep-time-s 2 --amplitude-vpp 0.1
.\wavegen-tool.exe configure-sine-list-sweep --dry-run --model keysight-33521b --frequencies-hz '1000,3000,7000' --dwell-s 0.005 --trigger-source immediate --amplitude-vpp 0.1
```

## 輸出、觸發與同步（Output, Trigger And Sync）

`configure-output` 設定負載、極性、限制與自動量程（Autorange）；`trigger` 為整台儀器的 匯流排觸發（Bus Trigger）。在型號與連線支援範圍內，實機支援同步設定及開啟／關閉同步輸出（Sync ON/OFF）。

```powershell
.\wavegen-tool.exe configure-output --dry-run --model keysight-33512b --channel 2 --load 1000 --polarity inverted
.\wavegen-tool.exe configure-sync --dry-run --model keysight-33512b --source-channel 2 --mode carrier --polarity inverted
.\wavegen-tool.exe output --resource "$env:WAVEGEN_TOOL_RESOURCE" --backend system --channel 1 --state off
```

## 雙通道操作（Dual-Channel Operations）

雙通道型號（33510B 與 33512B）在連線支援範圍內，實機支援適用的耦合（Coupling）、追蹤（Tracking）、合併（Combine）、群組輸出（Group Output）、相位同步（Phase Sync）、雙通道狀態及另一通道調變（Other-channel modulation），亦可離線操作；單通道 33521B 不提供第二通道。設定聯合拓撲時先確認所有相關輸出 OFF。

```powershell
.\wavegen-tool.exe configure-frequency-coupling --model keysight-33512b --dry-run --state on --mode ratio --ratio 2 --json
.\wavegen-tool.exe output --model keysight-33512b --simulate --channel all --state off --json
```

## 任意波形與序列（Arbitrary And Sequences）

33512B 與 33521B 在連線支援範圍內，實機支援適用的任意波形（Arbitrary）操作（33512B 須使用 `system` Backend），亦可離線操作；33510B 不支援任意波形。CSV 上傳不等於播放；設定播放與啟用輸出是分開操作，設定播放使輸出保持 OFF。

原生序列（Native Sequence）與自訂軟體序列（Software Sequence）不同：後者由主機依 JSON 步驟執行；兩者在型號與連線支援範圍內皆支援實機（原生序列僅限支援任意波形的型號）。

```powershell
.\wavegen-tool.exe configure-arbitrary --name SINC --load-builtin --sample-rate-hz 1000000 --amplitude-vpp 1 --simulate
.\wavegen-tool.exe run-software-sequence --file sequence.json --dry-run --model keysight-33512b --json
```

將以下內容以 UTF-8 儲存為 `sequence.json`，再執行上方 Dry-run 指令。計畫應依序顯示設定、ON、等待 1 秒與 OFF。改成 `--simulate` 可在同一模擬程序中執行，完成後檢查清理結果。

```json
{
  "version": 1,
  "loop_count": 1,
  "steps": [
    {
      "action": "configure-sine",
      "arguments": {
        "channel": 1,
        "frequency_hz": 1000,
        "amplitude_vpp": 0.1
      }
    },
    {
      "action": "output",
      "arguments": {
        "channel": 1,
        "enabled": true
      }
    },
    {
      "action": "wait",
      "arguments": {
        "seconds": 1
      }
    },
    {
      "action": "output",
      "arguments": {
        "channel": 1,
        "enabled": false
      }
    }
  ]
}
```

## 基本工作流程（Basic Workflows）

先用 Dry-run 檢查計畫；需離線執行時改成 `--simulate`，或在型號與連線支援範圍內以明確 Resource 實機執行，包含振幅斜坡（Amplitude Ramp）。受影響通道須於開始時 OFF，完成後確認清理結果。

| 指令 | 範例參數 |
| --- | --- |
| `run-timed-output` | `--file waveform.json --duration-s 2 --dry-run` |
| `run-waveform-sequence` | `--file waveforms.json --dry-run` |
| `run-output-cycle` | `--on-s 1 --off-s 1 --cycles 2 --dry-run` |
| `run-amplitude-ramp` | `--start-vpp 0.1 --stop-vpp 0.25 --step-vpp 0.1 --dwell-s 1 --dry-run` |
| `run-frequency-step` | `--start-frequency-hz 1000 --stop-frequency-hz 3000 --frequency-step-hz 1000 --dwell-s 1 --dry-run` |
| `apply-quick-output-preset` | `--preset square --dry-run` |

將以下定時輸出（Timed Output）JSON 儲存為 `waveform.json`。

- 波形序列（Waveform Sequence）使用最多 62 個含 `waveform` 與正數 `duration_s` 的項目。
- 振幅漸變（Amplitude Ramp）最多 124 點、排程停留時間（Dwell time）最多 600 秒。
- 頻率階梯（Frequency Step）最多 128 點。
- 快速輸出預設（Quick Output Preset）不開啟輸出。

```json
{"action":"configure-sine","arguments":{"frequency_hz":1000,"amplitude_vpp":0.1}}
```

將以下 JSON 儲存為 `waveforms.json`，先規劃兩段波形；預期排程等待合計 3 秒（不含通訊），執行完成應確認 OFF。

```json
[
  {
    "waveform": {
      "action": "configure-sine",
      "arguments": {
        "frequency_hz": 1000,
        "amplitude_vpp": 0.1
      }
    },
    "duration_s": 1
  },
  {
    "waveform": {
      "action": "configure-square",
      "arguments": {
        "frequency_hz": 1000,
        "amplitude_vpp": 0.1
      }
    },
    "duration_s": 2
  }
]
```

```powershell
.\wavegen-tool.exe run-timed-output --file waveform.json --duration-s 2 --dry-run --json
.\wavegen-tool.exe run-waveform-sequence --file waveforms.json --dry-run --json
```

## Worker 自動化（Worker Automation）

Worker 指令支援範圍不等同 Direct CLI。Worker 亦支援以明確 Resource 與寫入授權實機操作；結束前確認工作結果與輸出安全。

終端機 1：啟動模擬 Worker，讓它持續執行。

```powershell
.\wavegen-tool.exe worker --mode simulate --control-port 8765
```

終端機 2：等待就緒、傳送指令、確認狀態，再停止 Worker。

```powershell
.\wavegen-tool.exe wait-ready --port 8765 --json
.\wavegen-tool.exe send-command --port 8765 --command status --context-json '{"mode":"simulate","planning_model_id":"keysight-33521b"}' --json
.\wavegen-tool.exe worker-status --port 8765 --json
.\wavegen-tool.exe worker-stop --port 8765 --json
```

## 常見問題與停止（Common Problems And Stopping）

| 問題 | 處理 |
| --- | --- |
| 無 VISA Runtime | 使用離線模式或安裝適用的系統 VISA |
| Resource 不符 | 檢查明確選取的 Resource、Backend 與型號 |
| 指令被拒絕 | 檢查 `--help` 與支援型號 |
| 不確定輸出 | 在安全條件下明確 OFF、讀回或人工確認 |
| Help 無法開啟 | 確認完整解壓縮或重新安裝工具 |

詳細指令參數請見 [CLI README](README.zh-TW.md)。圖形操作請從瀏覽器 WebUI 或 Desktop 開啟隨附的 WebUI / Desktop 說明。
