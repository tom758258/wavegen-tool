# 變更紀錄

## 1.0.0

Wavegen Tool 首次正式發行。

### Core 與波形

- 精確識別支援的 Keysight/Agilent 波形產生器，具備已註冊的型號能力、
  參數驗證，並對未知、不支援或不相符的儀器採取 fail-closed 處理。
- 靜態 sine、square、ramp、triangle、pulse、DC、noise 與 PRBS 波形；
  AM、FM、PM、FSK、BPSK、PWM 與 Sum 調變；計數 Burst、gated Burst、
  線性與對數頻率掃描，以及 List Sweep。
- Basic Workflows：定時輸出、振幅斜坡、輸出週期、波形序列、頻率步進
  與預設；具名任意波形 CSV 上傳與播放、原生序列，以及所選通道的
  volatile 記憶體管理。
- 所選通道狀態、輸出設定、明確的輸出控制，以及有界的 error queue 讀取。
- 無硬體的 dry-run SCPI 規劃與具狀態的記憶體模擬器。

### 通訊與安全

- 經認可的 VISA backend 明確存取 USB 與 TCPIP/LAN；System VISA 明確
  選用 IVI backend，不會 fallback 到其他 backend。
- 設定不會開啟所選輸出；開啟輸出永遠需要明確指令。一般儀器控制不會
  重置儀器，也不會自動選取 VISA resource。
- Resource 搜尋、連線檢查、安全限制與清理遵循文件所載的型號、傳輸與
  backend 界線。

### CLI 與 Worker

- Direct CLI 提供人類可讀與 JSON 輸出，涵蓋識別、能力、設定、輸出
  控制、狀態與 readback。
- 僅限 loopback 的 Worker，具備結構化 JSONL 事件、非同步工作、支援
  指令的取消，以及列出支援 Worker 指令與其類型的 tool manifest，
  可離線探索。

### WebUI 與 Desktop

- 本機瀏覽器 WebUI，具備通道控制、指令工作台、狀態、明確的輸出與
  觸發控制、有限工作流程與軟體序列，以及工作階段內的結果。
- Windows Desktop 應用程式，提供相同介面、Launcher、保存的語言與
  主題偏好，以及應用程式圖示。

### 文件與發行

- 雙語專案與元件文件、雙語離線使用指南與支援型號 Help，並標準化
  離線 Help 的版面與產生方式。
- Windows x64 ZIP、Python wheel、原始碼發行包與 SHA-256 校驗檔，
  由正式發行驗收產生：驗收當次執行完整無硬體測試與 Desktop Node
  測試、從已檢查的乾淨 HEAD 快照建置一次，並在暫存與 Draft 下載時
  重新驗證成品雜湊。

## 0.1.0

歷史開發版本。此條目不代表已發布的版本；實作變更請見儲存庫歷史。
