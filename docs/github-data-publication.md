# 公開資料中心：驗收階段

資料分支：data；檔案：data/notices.json。正式網站尚未切換。沒有排程。
候選公開 URL：https://raw.githubusercontent.com/opportunityradartw-web/opportunity-radar-updater/data/data/notices.json

## 憑證與權限
- GitHub fine-grained personal access token：Resource owner 為 opportunityradartw-web；Only select repositories，只選 opportunity-radar-updater；Contents read/write、Metadata read（自動）；短效期限（建議 30 天）；不選 Actions、Workflows、Administration 或任何私人 repo。Contents write 是 repo 級權限，並非只能寫單一路徑；如可設定，保護 main 分支及限制寫入者，勿讓 token 取得不必要權限。
- CircleCI Org > Contexts 建立 radar-snapshot-publisher；先限制只有 updater project 可用，設定 expression restriction: pipeline.git.branch == "main" and not job.ssh.enabled。核對 pipeline configuration source 及 checkout source 都是指定 repo main；關閉 fork secrets / build forks（依介面可用項目）。若無法確認有效限制，不放入 token。
- 在受限制的 context 加入環境變數 RADAR_GITHUB_TOKEN。不要貼在聊天、GitHub、命令參數或日誌。不使用 project-wide 環境變數。
- 手動 Trigger pipeline，選 main，boolean publish_candidate=true；檢查來源後批准 approve-publication。預設 false 只抓取驗證。data 分支不執行 workflow，提交帶 [skip ci]。

## 驗收
- 合成測試與全部官方來源重新抓取成功，才可能 PUT。寫入前驗證 JSON、三來源、時間、SHA-256 格式、欄位及大小；比對現有快照時間，使用現有 blob SHA 做條件更新。沒有重試寫入、沒有強制覆寫。
- 初次 data/notices.json 尚不存在；不得使用舊網站複製內容偽造雲端更新。GitHub API 成功後以 COMMITTED_READBACK_PENDING 記錄 commit，再從 commit 固定 URL 及 data 分支 URL 匿名讀回，驗證 CORS 與逐位元組一致；全部成功才印 GITHUB_READBACK_VERIFIED。
- 若寫入逾時或讀回失敗，GitHub 可能已提交新快照；不宣稱舊快照仍在分支頭、不盲目重跑，先查遠端 commit。上一版本仍可由 Git 歷史復原。官方來源失敗或候選驗證失敗則不發送 PUT。
- 原 chatgpt.site 的匿名雲端讀取回 403；本流程不繞過該限制。網站端需由管理者將資料來源改為上述公開 URL，保留原本本地快照作 fallback；檢查 schema、欄位、時間及全部來源後才採用新快照，拒絕較舊資料，48 小時警示按最後實際驗證時間計算。不得在前端放任何 token。實際網頁載入及顯示更新時間必須驗收；原站未切換前不能宣稱端到端成功。
- 排程尚未啟用。完成首次雲端發布、公開匿名讀回、網站實際讀取、來源失敗保留、費用確認後，才設台灣 07:17、19:17 排程並重新審查權限及 token 更新方式。
