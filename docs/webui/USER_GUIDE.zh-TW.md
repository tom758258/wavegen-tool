# Wavegen Tool WebUI 使用指南

使用本機瀏覽器介面規劃、模擬或操作已接收的波形產生器。本指南不需要網路連線。

## 啟動與關閉

啟動 Launcher，預設 Port 為 8030。Auto Port 最多嘗試連續 100 個 Port，不超過 65535。所有候選 Port 皆失敗時，Launcher 會以錯誤視窗顯示嘗試範圍，並開放手動輸入。固定 Port 被占用或無法使用時會拒絕啟動，可修改 Port 後按下啟動。自有 Host 就緒後開啟預設瀏覽器。選取 Launcher 小視窗的 URL 可重新開啟瀏覽器。關閉分頁不會停止 Host，請使用 Quit 關閉。

Quit 停止接收新工作，並在支援時提出合作式取消。請等待既有工作與清理完成。輸出為 ON 或無法確認 OFF（包含先前 Live Context）時會警告。確認實體儀器狀態後再同意關閉。Quit 不會額外發送 OFF 指令，也不是緊急停止。工作排空逾時或暫存檔案清理失敗時請保留 Launcher，工作結束後重試，或透過右鍵選單（右鍵或 F10）返回操作。已確認只涉及輸出的清理失敗會保留失敗工作及適用的輸出警告，必要時返回操作確認輸出。若先前 Core Session 清理無法確認，Host 無法重試已結束的 Session；即使後續操作成功，正常關閉仍被阻止。請檢查儀器並保留 Host，必要時返回操作；重試只會確認狀態。用戶端請求逾時不代表操作已被拒絕。請等待狀態對帳並確認目前結果，再明確重試。

## 裝置與操作模式

- Dry-run（僅規劃）：選擇已註冊的規劃型號，查看指令計畫，不變更儀器或模擬器狀態。
- Simulate（模擬）：選擇規劃型號，操作虛擬儀器。
- Live（實機）：明確選取 Resource 與 Backend，完成辨識並確認可執行操作。僅已註冊、精確辨識且符合 Product Live 接收範圍的裝置及操作可執行。僅規劃型號不等同實機支援。

使用 Device Options 選擇模式與型號。Scan 列出資源，不代表任意裝置已獲授權。頁面初始為 Live 且未選取資源。寫入授權限定目前 Context，變更 Backend 須重新授權。不可由模擬或規劃結果推論實體儀器狀態。

## 通道控制與輸出

Read Status 刷新所選型號的適用通道，並非持續監控。未知、過期或失敗的讀回不代表 OFF。開啟工作區前先選擇適用通道。波形與輸出設定使受影響輸出保持 OFF。

Output ON 須明確操作及確認，Live 另須寫入授權。Output OFF 仍遵守前景槽位、身分與 Core 安全檢查。不可用另一個 OFF 指令繞過忙碌中的操作。如須立即處置，請使用實體安全控制。

## 指令工作區

瀏覽分類並篩選指令，開啟可用的工作區；不可用項目會說明限制。選擇載波並編輯適用欄位及單位。工作區區分草稿、讀回與成功結果。Read Settings 刷新已接收的讀回來源；Use Readback Values 將相容值複製至草稿而不寫入。Apply 提交目前草稿。Output Setup 只寫入勾選欄位。預覽是理論表示，不是擷取或量測。

波形、調變、Burst、Sweep、輸出及 Sync 編輯器依所選型號與模式而定。Sync 設定及 ON 適用模擬，Dry-run 可規劃設定；已接收的 Live 允許明確 Sync OFF。Bus Trigger 不等待播放完成。Diagnostics 明確消耗有界限的錯誤佇列。

## 雙通道與 Arbitrary

聯合耦合、Tracking、Combine 及群組輸出僅適用符合條件的 Simulate 與 Dry-run Context。衝突關係須明確解除。Group ON 需要確認且不保證同時切換。Phase Sync 保留已設定相位，不量測相位對齊。

支援 Arbitrary 的型號可在 Simulate 與 Dry-run 選擇及檢查 CSV 後上傳。上傳不會選取或播放波形；須另行 Apply 播放設定，並視需要明確啟用輸出。Clear All 需要確認。記憶體目錄顯示名稱及可用點數。Native Arbitrary Sequence 使用有順序的 Step Cards、version 1 JSON 與 Bus 或 External Trigger。載入不執行；Dry-run 不驗證記憶體參照。預覽有界限，無樣本時僅為示意。

## 工作流程與軟體序列

- Quick Output Preset（快速輸出預設）：設定固定波形並保持 OFF。
- Timed Output（定時輸出）：設定、啟用、等待及關閉輸出。
- Output Cycle（輸出循環）：沿用目前波形，含最後一次 OFF 等待。
- Amplitude Ramp（振幅步進）：在 ON 時變更振幅，僅適用 Simulate 與 Dry-run。
- Frequency Step（頻率步進）：執行一次原生清單，含最後停留時間。
- Waveform Sequence（波形序列）：最多執行 62 組波形及持續時間。
- Software Sequence（軟體序列）：最多 250 步、10,000 次循環及 1,000,000 次總步驟執行；建立 Arbitrary 波形的步驟限一次循環。

載入或儲存可攜式 JSON 不執行工作。每個上傳步驟須重新選取 CSV；JSON 路徑不授予檔案存取權。Run 前先 Review。離線計畫顯示受影響通道、執行單位、排程等待及輸出／觸發意圖，不代表量測時間或已驗證記憶體。Live 需要已接收操作及明確寫入授權，僅 OFF 的軟體序列也相同。包含 Output ON 的工作流程須確認，受控輸出須事先 OFF。不會自動還原設定。

## 工作、結果與停止

Host 跨分頁只接收一個前景工作。Stop 提出合作式取消，Quick Output Preset 開始執行後不可停止。等待終態結果及各通道清理證據。瀏覽器串流中斷不會停止執行。進度來自 Core 檢查點。失敗、取消與完成為不同結果；已嘗試 OFF 不代表已確認 OFF。

History 及結果在工作階段內有界限地保留。選取舊結果不會改變目前儀器或草稿。Host 被替換後須重新載入頁面，先前授權及結果不會延續。

## 偏好設定與說明

瀏覽器支援英文、繁體中文及系統、淺色、深色主題。Help 依所選偏好開啟本機指南。Launcher 有獨立語言及外觀選單。偏好設定不變更儀器。請使用支援型號資訊及不可用原因確認可接收的操作。
