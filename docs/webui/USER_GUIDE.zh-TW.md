# Wavegen Tool WebUI / Desktop 使用指南

本指南適用於使用 `Wavegen Tool.exe` 或 `wavegen-tool-webui-launcher.exe` 設定支援波形產生器的操作人員。兩者提供相同的本機圖形介面與一般控制流程。支援的型號、Backend 與操作範圍見[支援型號](../core/supported-models.zh-TW.md)。

## 選擇介面（Choose Your Interface）

Windows 發行包提供三種操作入口，皆共用相同的波形產生器 Core；瀏覽器 WebUI 與 Desktop 使用相同的圖形操作流程。

| 執行檔 | 操作介面 | 適用情境 |
| --- | --- | --- |
| `wavegen-tool.exe` | CLI 命令列 | 終端機操作、腳本與自動化 |
| `wavegen-tool-webui-launcher.exe` | 瀏覽器 WebUI | 在本機瀏覽器中操作圖形介面 |
| `Wavegen Tool.exe` | Desktop | 在獨立應用程式視窗中操作圖形介面 |

本指南說明瀏覽器 WebUI 與 Desktop。若要查閱 CLI 操作說明，請在解壓後的發行包資料夾中開啟 PowerShell，執行 `.\wavegen-tool.exe user-guide --lang zh-TW`，即可開啟隨附的離線 CLI 指南；已安裝的 Python 發行版提供 `wavegen-tool user-guide --lang zh-TW` 與 `wavegen-tool-webui-launcher`。私有的 `wavegen-tool-webui-host.exe` 由 Desktop 與 Launcher 管理，不是第四個操作入口；請將其與共用的 `_internal` 資料夾保留在其他執行檔旁。

## 工具用途（What the WebUI / Desktop Interface Does）

Wavegen Tool WebUI 可設定支援的波形產生器、讀取通道設定和執行定時操作。第一次使用可從「模擬」開始，不必連接儀器。「僅規劃」可查看指令計畫，「實機」則用來操作已識別的裝置。

## 啟動 Desktop 或 Browser WebUI（Start Desktop Or Browser WebUI）

先將 Windows ZIP 完整解壓縮至同一個資料夾，然後：

- Desktop：開啟 `Wavegen Tool.exe`。程式會啟動並驗證自己的本機 Host，成功後直接顯示操作視窗，不需另外按 Launcher 的「啟動」（Start）。
- Browser：開啟 Launcher 並按「啟動」。WebUI 就緒後自動開啟預設瀏覽器；若關閉分頁，可選取 Launcher URL 重新開啟同一個 WebUI。
- 預設 Port 為 8030，自動選擇最多嘗試 100 個連續 Port；固定 Port 被占用時不會接管其他服務。Desktop 可用 `& './Wavegen Tool.exe' --port 8031` 指定固定 Port，Browser Launcher 於控制視窗選擇 Port。

## 畫面概覽（Screen Overview）

- 「裝置／資源」（Device / Resource）顯示執行模式，以及已選擇或已識別的裝置。使用齒輪圖示調整模式、型號和連線設定。
- 「即時資料」（Live Data）顯示最近觀察到的波形、操作模式、觸發來源、輸出狀態和通道關係。需要更新時，按「讀取即時資料」（Read live data）。
- 「基本控制」（Basic Controls）提供各適用通道的波形設定（Waveform Setup）、輸出設定（Output Setup）和輸出開關。選擇裝置前，通道卡片僅供顯示，狀態為未知。
- 「顯示更多指令」（Show more commands）開啟指令工作區（Command Workbench）。選擇「分類」（Categories）後，可用「篩選指令」（Filter commands）搜尋該分類，再開啟指令。切換分類會保留搜尋文字。「隱藏更多指令」（Hide more commands）會收合指令區並保留草稿與進行中的工作。
- 工作區頂部顯示該指令的操作按鈕。「最新成功結果」（Latest Successful Result）分別標示成功結果與目前讀回資料。先前的工作可在「工作紀錄」（Job History）和「結果明細」（Result Detail）查看。
- 「WebUI 狀態」（WebUI State）、「指令狀態」（Command State）和「裝置狀態」（Device State）三個燈號分別顯示 WebUI 可用性、指令進度和裝置資料。請搭配旁邊的文字判讀。綠色代表就緒或可用，琥珀色代表忙碌或需要注意，紅色代表錯誤，灰色代表閒置或尚未讀取。

## 介面偏好與說明（Interface and Help）

「外觀」（Appearance）依序切換系統（System）、淺色（Light）和深色（Dark）。「語言」（Language）切換英文及繁體中文。「說明」（Help）依目前偏好開啟內建指南。啟動器有獨立的主題與語言控制。

- 說明不需網路即可閱讀指南與支援型號。目錄連結可切換章節；支援型號連結可在本機頁面間導覽，並沿用目前主題。
- 若要閱讀其他語言的說明，請先切換 UI 語言，再重新開啟說明。
- Desktop 以系統預設瀏覽器開啟內建說明並沿用目前主題；閱讀本機頁面時請保持 Desktop 執行。
- 選用的線上參考需要網路連線。

## 裝置連線與執行模式（Connect a Device and Select a Mode）

- 僅規劃（Dry-run）依所選型號產生指令計畫，儀器和模擬器都不會執行指令。
- 模擬（Simulate）依所選型號使用記憶體中的模擬裝置。讀回值反映模擬器的狀態。
- 實機（Live）須選擇確切的 VISA 資源並成功識別裝置，且偵測到的型號須支援所選操作。設定、開啟輸出及軟體觸發須取得目前資源的寫入授權。

WebUI 初次開啟時處於實機模式，尚未選擇資源。可在「支援裝置」（Supported Devices）查閱支援的型號與連線方式。

- 實機可使用 System VISA 連接 USB 或 LAN，或使用 PyVISA-py 連接 LAN。
- 「掃描裝置」（Scan device）列出資源供您明確選取。列出的 ASRL 資源不可用於實機控制；探索不授予其識別或控制支援。
- 也可直接輸入確切的位址並按 Enter 識別。
- 若修改了資源欄位，須確認變更或還原原本的選擇才能操作。
- 可在「裝置設定」（Device options）使用「清除資源」（Clear resource）清除目前的資源選擇。

- 選定非空白的實機資源時，預設啟用寫入授權。切換後端後須重新授權；可在「裝置設定」的「授權寫入實機」（Authorize Live writes）確認或變更授權。

## 支援裝置（Supported Devices）

- Keysight 33510B：雙通道、最高 20 MHz；僅支援模擬與規劃，不支援任意波形。
- Keysight 33512B：雙通道、最高 20 MHz；可執行支援的實機操作，以及模擬與規劃。模擬與規劃模式的任意波形取樣率最高 160 MSa/s。
- Keysight 33521B：單通道、最高 30 MHz；可執行支援的實機操作，以及模擬與規劃。模擬與規劃模式的任意波形取樣率最高 250 MSa/s。

適用頻率及其他限制依波形與設定而異。

完整型號、Backend 及功能範圍見[支援型號](../core/supported-models.zh-TW.md)。

## 快速開始：在模擬模式設定波形（Quick Start in Simulate）

- 在「裝置／資源」（Device / Resource）開啟齒輪圖示的「裝置設定」（Device options）。將「執行模式」（Execution mode）切換至「模擬」（Simulate），並選擇「規劃型號」（Planning model），例如 Keysight 33512B。
- 在「基本控制」（Basic Controls）開啟 CH1 的「波形設定」（Waveform Setup），將「運作模式」（Operating Mode）設為「連續」（Continuous），並選擇「正弦波」（Sine）。
- 輸入頻率（Frequency）1000 Hz、振幅（Amplitude）0.1 Vpp 和偏移（Offset）0 V，負載（Load）選擇高阻抗（High Z）。按「套用」（Apply）後，模擬器會儲存這些設定，輸出保持 OFF。
- 按「讀取設定」（Read settings）載入相容的值，或按「讀取即時資料」（Read live data）更新通道卡片。可在「最新成功結果」（Latest Successful Result）將讀回值與目前編輯的設定比對。
- 如要觀察模擬的輸出狀態，請選擇「開啟輸出」（Turn on）並確認。更新讀回後，再明確選擇「關閉輸出」（Turn off）並確認狀態。

## 即時資料（Live Data）

- 按「讀取即時資料」（Read live data）明確刷新；沒有背景監控。未選取或識別型號時，兩張通道卡片顯示未知且控制停用；確認後只顯示適用通道。
- 比較資料來源、時間及有效性。未知、過期或讀取失敗不代表安全 OFF；不要以草稿代替讀回。雙通道拓樸只在模擬模式觀察。
- 變更裝置或重新識別後，舊結果只留於工作紀錄；查看舊結果不會修改目前草稿或裝置。

## 設定波形與控制輸出（Set a Waveform or Change Output）

- 在「波形設定」（Waveform Setup）選擇通道（Channel）、運作模式（Operating Mode）和波形（Waveform），再視需要輸入頻率（Frequency）、振幅（Amplitude）、偏移（Offset）和負載（Load）。請依欄位旁的單位和限制設定。
- 「讀取設定」（Read settings）會讀取適用的設定，不寫入儀器。模擬模式支援完整的波形、輸出及同步設定讀回；實機模式僅使用已支援的基本（Basic）與進階（Advanced）讀回。
- 只填入本次讀取取得的相容值，部分讀回亦同。若有尚未套用的編輯，須確認後才會取代。拒絕覆蓋、讀取失敗或取消讀取均保留設定。
- 「套用」（Apply）會送出草稿設定，受影響的輸出保持 OFF。「輸出設定」（Output Setup）可獨立調整負載、極性（Polarity）、電壓上限（Voltage limit high）與電壓下限（Voltage limit low）及自動量程（Autorange）。勾選要變更的群組。啟用電壓限制（Voltage limits）時須填入上下限，同時變更負載與上下限時須明確設定限制狀態。
- 開啟輸出須另外操作並確認。開啟實機輸出前，先檢查通道、負載、電壓與接線。
- 關閉時請使用可用的單通道或群組控制，並檢查結果。
- 獨立的單通道關閉輸出不需寫入授權，但仍須識別裝置並遵守忙碌狀態及 Core 安全檢查。
- 工作進行中仍占用儀器。如需立即停止，請使用儀器的實體安全控制。

狀態控制依已確認的資料顯示可用操作。狀態未知時，請明確選擇允許的操作。模擬或僅規劃情境中群組輸出混合 ON 與 OFF 時，可選擇「全部關閉」（Turn All OFF）。

## 指令工作區（Command Workbench）

依分類開啟操作；若項目無可執行的編輯器，畫面會顯示不可用原因。分類包含輸出（Output）、波形設定（Waveform Setup）、通道狀態（Channel Status）、同步（Sync）、雙通道（Dual Channel）、任意波形（Arbitrary）、系統（System）及工作流程（Workflows）。輸出分類包含輸出控制（Output Control）及輸出設定（Output Setup）；以下是主要功能的操作方式。

### 調變、突發、掃頻、同步與系統資訊（Modulation, Burst, Sweep, Sync and System Information）

- 「波形設定」（Waveform Setup）的「調變」（Modulation）依型號可選 AM、AM-DSSC、FM、PM、FSK、BPSK、PWM 和訊號相加（Sum）。選擇載波（Carrier）和調變來源（Modulation source），再設定深度（Depth）、偏移等參數。
- 在「運作模式」（Operating Mode）選擇「突發」（Burst），再於「類型」（Type）選擇「計數突發」（Counted）或「閘控突發」（Gated）。計數突發須設定計數（Count (cycles)）、突發週期（Burst period）和觸發來源（Trigger source）。閘控突發依支援範圍設定閘控參數。
- 「掃頻」（Sweep）提供線性（Linear）、對數（Logarithmic）和清單掃頻（List Sweep）。頻率掃頻（Frequency Sweep）須設定起始頻率（Start frequency）、終止頻率（Stop frequency）及掃頻時間（Sweep time），清單掃頻須填入有序頻率清單（Ordered frequencies）與停留時間（Dwell time，僅 Immediate 觸發）。
- 「同步」（Sync）分類包含同步輸出（Sync Output）和相位同步（Phase Sync）。模擬模式可以設定並開啟同步輸出，規劃模式可查看設定計畫，符合條件的實機操作可明確關閉同步輸出。
- 「軟體觸發（Bus）」（Bus Trigger）是「波形設定」內的操作。例如選擇「突發」、「計數突發」（Counted），再將觸發來源設為匯流排（Bus）。在支援的模式中，「追蹤」（Tracking）的計數突發及原生任意波形序列選擇匯流排（Bus）觸發來源時，旁邊也有此操作。軟體觸發會觸發所有等待 BUS 的通道，送出後即返回，不等待播放完成。編輯觸發欄位後，如需確認儀器實際使用的來源，請讀回設定。
- 「系統資訊」（System Information）顯示選定型號和可取得的裝置資訊。「診斷」（Diagnostics）會透過「讀取錯誤（移除）」（Read errors (drain)）明確讀取並消耗有限筆錯誤佇列。「通道狀態」（Channel Status）顯示可取得的通道觀察值。在模擬或實機模式讀取進階模式設定時，請於波形設定按「讀取設定」（Read settings），再到「最新成功結果」（Latest Successful Result）或「結果明細」（Result Detail）查看可取得的讀回資料。進階模式讀回不是獨立工作區。

實機模式限制跨通道調變、AM／FM／PM／PWM／Sum 的非正弦調變形狀、非零突發起始相位（Burst start phase）、明確設定觸發延遲（Set trigger delay explicitly），以及一般掃頻的外部觸發。工作區會說明操作不可用的原因。

### 雙通道與相位同步（Dual-Channel Operations and Phase Sync）

- 「頻率耦合」（Frequency Coupling）和「電壓耦合」（Voltage Coupling）使 CH1 和 CH2 的設定連動。關係未知或過期時，請先讀取「雙通道狀態」（Dual Channel Status），再更新耦合值。
- 僅啟用電壓耦合並未指定連動後的電壓，請讀回設定確認。耦合電壓更新的預覽須先確認耦合已啟用，且兩個通道目前的設定相容。
- 「追蹤」（Tracking）複製參考通道的設定，亦可反相。「合併」（Combine）將選定來源加入接收通道。要單獨變更一個通道前，請明確解除衝突的通道關係。
- 「群組輸出」（Group Output）控制兩個通道。「全部開啟」（Turn All ON）須明確確認，兩個通道切換的時間可能不同。
- 「相位同步」（Phase Sync）建立共同的相位參考。主輸出保持 OFF 時先設定所需相位並同步，之後視需要另行開啟輸出。單通道型號可同步主波形與內部 Sum 訊號。可讀回設定確認已設定的相位。

耦合、追蹤、合併、群組輸出、相位同步（Phase Sync）和雙通道狀態（Dual Channel Status）適用於支援的模擬與僅規劃情境。雙通道拓樸只在模擬模式觀察；僅規劃時，雙通道狀態是計畫，不是觀察到的狀態。

### 任意波形與原生序列（Arbitrary Waveforms and Native Sequences）

- 在「任意波形」（Arbitrary Waveform）選取並檢查 CSV 後再按「上傳 CSV」（Upload CSV）。上傳會將命名的片段放入記憶體。若要選取播放，請設定來源（Source）、名稱（Name）、取樣率（Sample rate）與輸出參數，再按「套用」（Apply）。準備妥當後才另外開啟輸出。
- 在「任意波形記憶體」（Arbitrary Memory）讀取所選通道的目錄、名稱和可用點數。若要全部清除，須先展開「清除記憶體」（Clear memory）區，再按「全部清除」（Clear all）並確認。
- 在「原生任意波形序列」（Native Arbitrary Sequence）設定名稱和匯流排（Bus）或外部（External）觸發，再依播放順序加入片段。為每一步選擇一次（Once）、重複（Repeat）等播放控制，可移動、複製或刪除。可載入或儲存第 1 版 JSON，兩項操作都只在編輯時使用。
- 預覽依取樣率、已知樣本數及重複次數推算時間。樣本數未知或需等待觸發時，總時間可能為未知。內建波形可能只提供示意預覽。記憶體容量及參照的名稱須另外確認。

### 工作流程（Workflows）

在指令工作區開啟「工作流程」（Workflows）分類，選擇適合的操作。

- 「快速輸出預設」（Quick Output Preset）套用固定的正弦波、方波或三角波設定，輸出保持 OFF。
- 「定時輸出」（Timed Output）設定一種波形、開啟輸出、等待指定持續時間（Duration），最後關閉輸出。透過「分類」（Category）和波形按鈕可替換目前選擇。
- 「輸出循環」（Output Cycle）沿用目前波形，重複開啟及關閉輸出。填入 ON 時間（ON duration）、OFF 時間（OFF duration）和循環次數（Cycles），最後一次 OFF 也會等待。
- 「振幅漸變」（Amplitude Ramp）在輸出保持 ON 時逐步改變正弦波振幅。設定起始振幅（Start amplitude）、結束振幅（Stop amplitude）、振幅步進（Amplitude step）、載波頻率和停留時間。適用於模擬與規劃。
- 「頻率階梯」（Frequency Step）用原生正弦波頻率清單執行一次，依起始頻率（Start frequency）、終止頻率（Stop frequency）、頻率步進（Frequency step）及停留時間（Dwell time）執行，包含最後一點的停留。完成後關閉輸出並恢復連續頻率。
- 「波形序列」（Waveform Sequence）依序執行最多 62 個定時波形。例如加入正弦波 1 秒、方波 2 秒、三角波 1 秒。展開卡片可編輯持續時間（Duration）與波形參數。
- 「自訂軟體序列」（Software Sequence）最多可依序加入 250 個操作及等待。依「分類」選擇操作，再到卡片設定通道和參數。
- 勾選「啟用循環」（Enable loop）後即可編輯「循環次數」（Loop count）。取消勾選會保留輸入值供下次使用，執行時只跑一次。最多 10,000 次循環，合計最多執行 1,000,000 步。建立任意波形片段或原生序列時只允許一次循環。

定時輸出、波形序列和自訂軟體序列支援可攜式 JSON。使用「載入 JSON」（Load JSON）後須確認才會取代草稿；「儲存 JSON」（Save JSON）可儲存目前設定。自訂軟體序列載入循環次數大於一的文件時，會啟用循環。檢查前須重新選取每個要上傳的 CSV，JSON 中的檔案路徑沒有讀取權限。

### 代表性操作：模擬定時輸出（Operating Example: Simulated Timed Output）

- 確認目前是模擬（Simulate）且選定規劃型號，CH1 輸出已確認 OFF。
- 開啟工作流程（Workflows）的定時輸出（Timed Output），選正弦波（Sine）、1000 Hz、0.1 Vpp、0 V 偏移（Offset）、高阻抗（High Z），持續 2 秒。
- 先按「檢查」（Review），確認計畫為設定波形、ON、等待、OFF。再按「執行」（Run）並確認啟用輸出。
- 完成後查看工作紀錄（Job History）及清理結果，確認 CH1 OFF，必要時刷新即時資料。模擬結果不是實體時序或量測證據。

## 預覽、檢查與執行（Preview, Review and Run）

- 波形編輯器中的波形預覽（Waveform preview）是理論示意。當「設定值」（Settings）和「讀回」（Readback）都可用時，可從兩者切換。切換來源（Source）、檢視（View）或顯示範圍只改變畫面。
- 在工作流程按「檢查」（Review）可離線檢查目前草稿。「最新結果」（Latest Result）會分別顯示檢查計畫和最近一次成功執行的結果。修改設定後須重新檢查。
- 有「預覽」（Preview）的工作流程可在檢查後展開排程：
- 輸出循環顯示開啟／關閉，最多顯示前三次循環。
- 振幅漸變和頻率階梯顯示設定值隨排程時間的變化。
- 波形序列顯示波形順序和各波形的持續時間。
- 自訂軟體序列顯示一次循環，包含各通道的預計輸出狀態、排程等待，以及耗時未知的操作。
- 快速輸出預設與定時輸出的計畫可在檢查結果查看。
- 排程時間包含已知的等待和停留，不保證波形實際播放的時長。波形序列與自訂軟體序列的預覽會標示已知的操作模式與觸發條件。使用 BUS 觸發的波形須收到 BUS 觸發；即使已安排觸發操作，也不代表波形已開始或完成播放。通訊耗時、未知的觸發等待及實際輸出時間在估算之外。離線檢查也無法確認任意波形記憶體容量或波形參照。
- 檢查通過後按「執行」（Run），快速輸出預設則按「套用預設」（Apply preset）。
- 會開啟輸出的工作流程須確認。
- 受控通道必須事先 OFF，若已確認為 ON，請先明確關閉。
- 實機寫入須授權，僅關閉輸出的序列亦同。
- 工作流程結束後，設定會留在執行後的狀態。

## 工作紀錄、結果明細與停止（Job History, Result Detail and Stop）

同一主機的分頁共用一個前景工作。「停止」（Stop）會要求在可停止的進度點取消，並非緊急停止。快速輸出預設開始後無法停止。關閉瀏覽器或中斷連線後，工作仍會繼續。

- 在「工作紀錄」（Job History）查看完成、取消或失敗。進度條在可用時顯示已完成的執行單位。
- 從「結果明細」（Result Detail）開啟工作或讀回來源可檢視原始 JSON。摘要列出相關設定與錯誤，有些長清單只顯示一部分。
- 若請求逾時，不代表操作已被拒絕。請等待目前狀態同步完成並查看工作結果，再明確決定是否重試。
- 停止或失敗後請等待最終結果。工作流程的清理結果會標示哪些通道已確認 OFF。若無法確認關閉，請先直接檢查受影響的輸出。

## 關閉與安全復原（Shutdown and Safety）

先停止工作並確認輸出。Desktop 使用 Wavegen Tool 選單的結束／重試關閉（`Quit / Retry shutdown`），Browser 使用 Launcher 的「關閉」（Quit）。下列安全原則適用兩種介面。

- 「關閉」會停止接收新工作，對可取消的工作提出取消要求，並等待既有工作及清理完成。它不會額外發送 Output OFF 指令，也不是緊急停止。
- 若輸出仍為 ON 或無法確認 OFF（包含先前實機連線的輸出），程式會顯示警告。請先實際確認儀器狀態，再確認警告。
- 若等待工作結束逾時或暫存檔案清理失敗，請保留程式。工作結束後依下列介面復原步驟重試或返回操作，檢查輸出。若清理失敗只涉及輸出，失敗的工作及相關輸出警告仍會保留。
- 若先前儀器工作階段的清理無法確認，即使後續操作成功，正常關閉仍會被阻止。重試無法關閉該已結束的工作階段。請保留程式、檢查儀器，必要時返回操作。

### 桌面程式復原（Desktop Recovery）

- 使用 Wavegen Tool 選單的重新開啟 Wavegen Tool（`Reopen Wavegen Tool`）回到同一操作視窗；若 Windows 顯示程序意外關閉，可由工作列通知區圖示使用相同操作。
- 關閉中斷或等待清理時，使用返回控制畫面（`Return to controls`）或結束／重試關閉（`Quit / Retry shutdown`）處理原請求；不要把 Reopen 當成原請求已完成。
- Host 啟動身分未驗證時不得返回操作；請重試安全關閉，再重新啟動 Wavegen Tool。
- 遇到輸出未確認警告，先直接檢查實體儀器。若先前 Session 清理無法確認，不可將後續成功工作當作安全關閉證明。

### 瀏覽器啟動器復原（Browser Launcher Recovery）

- 關閉瀏覽器分頁不會關閉 Launcher 或停止工作；選取 Launcher URL 可返回同一 Host。
- 關閉失敗時保留 Launcher，依畫面提示重試，或用右鍵選單（右鍵／F10）返回操作。

要開始新 Session，Desktop 重新開啟程式；Browser 重新開啟 Launcher 並按「啟動」（Start）。Host 被替換後重新載入及選擇裝置；授權與結果只存在原 Session。

## 常見問題（Common Questions）

- 為什麼操作不可用？查看工作區頂部的原因，確認模式、型號、通道和已確認的通道關係。想先熟悉功能，可選支援的型號使用模擬模式。
- 為什麼實機指令無法開始？提交確切的資源，確認偵測型號和後端，如操作需要寫入授權，請使用「裝置設定」（Device options）的「授權寫入實機」（Authorize Live writes）。也請查看其他分頁是否有工作進行中。
- 如何確認輸出已關閉？更新正確裝置的即時資料，或直接檢查儀器。未知、過期、讀取失敗、規劃中的狀態及僅嘗試關閉的結果，都無法確認輸出已 OFF。
