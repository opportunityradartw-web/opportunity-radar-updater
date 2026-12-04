# 六來源自動更新候選（未啟用）
沿用網站候選 c4bc08e09e040f7f4b4fedf4e6250cf1aa3c61e1 已公開六份投影及必要抓取/讀取模組；不帶私人歷史、原始來源檔、帳號或憑證。沿用現有 CircleCI schedule 與 data 分支，六來源各自比較固定 branch head 的上次成功資料；初次缺檔使用已公開固定 seed 並驗 hash。只寫入通過實際 reader 及前版比較的投影，拒絕縮水（臺南七日滾動視窗除外），每次只提交一次多檔原子 mutation，匿名固定與浮動讀回。來源失敗不覆寫；全失敗仍允許工程會正常更新；寫入狀態不明則停，不重試。
verify-only 需六源全成功才綠燈；不含憑證、不寫入。正式模式仍須通過既有排程 ID/Context/權限門檻，未改外部設定。網站需對應 PR #10 的 GitHub 浮動讀取及同源備援；正式啟用前驗證隔離寫入、實際 schedule、免費額度。


## 一次性分源診斷
候選兩次 CircleCI failure，GitHub Actions job 無步驟、日誌 HTTP 404，不能推斷根因。此候選改為已在私人 CI 使用的 Python browsers image；review/scheduled-publication 分別回報 PCC/合成測試及六個來源的唯讀狀態，避免盲重跑。僅候選分支有分源 jobs；main 仍在原 job 驗六源。GitHub Actions 改手動，避免重複執行。定位根因後移除臨時分源 jobs。沒有調整資料政策、外部排程、Context、權限或正式 data。

分源結果 9b25cd6：工程會/合成測試及臺中兩來源、國產署、台糖、港務均 success；臺南 failure。暫時只在 review/scheduled-publication 執行臺南三類原始 API/分頁/投影 staging 診斷，已通過的來源不重跑。此提交不是完整發布候選驗收；定位後恢復單一完整 verify-only。不得為通過而接受 PARTIAL 或弱化 reader。

### 只抓取一次的臺南階段診斷
三類皆失敗。暫以一個唯讀 job 收集三類安全分類、四個極短 job 用 commit status 傳回分類代碼（成功=1、失敗=0；不代表來源通過）：0=三類 staging 通過、1=HTTP error、2=網路/逾時、3=傳輸內容驗證、4=JSON/欄位、5=涵蓋/排除、6=staging、7=其他、8=各類原因不同。只有收集 job success 且四位皆終態才可解碼。安全收據只留 runner workspace；不印原始資料。完成後移除此診斷。正式資料不變。
