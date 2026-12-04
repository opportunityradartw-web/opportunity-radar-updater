# 公開資料中心：驗收階段

資料分支：data；檔案：data/notices.json 已存在。2026-12-05 對帳固定提交 `d41646a7be0d7192e8b586bb201f817aed11132b`，1,418 筆，生成時間 2026-12-04 03:05:58 臺灣時間。既有唯讀排程有歷史執行證據，正式自動發布尚未驗收。網站端曾有讀取公開 JSON 的驗收紀錄，本次未重新驗收實際正式站。
公開 URL：https://raw.githubusercontent.com/opportunityradartw-web/opportunity-radar-updater/data/data/notices.json

## 憑證與權限（正式發布前的驗收門檻，非現況設定指示）

不在唯讀排程驗收前新增、修改憑證或 Context；以下為既有人工方案的安全原則。定期發布需獨立受限 Context 與憑證，並核對實際排程身分及完整 revision。
- GitHub fine-grained personal access token：Resource owner 為 opportunityradartw-web；Only select repositories，只選 opportunity-radar-updater；Contents read/write、Metadata read（自動）；短效期限（建議 30 天）；不選 Actions、Workflows、Administration 或任何私人 repo。Contents write 是 repo 級權限，並非只能寫單一路徑；如可設定，保護 main 分支及限制寫入者，勿讓 token 取得不必要權限。
- CircleCI Org > Contexts 建立 radar-snapshot-publisher；先限制只有 updater project 可用，設定 expression restriction: pipeline.git.branch == "main" and not job.ssh.enabled。核對 pipeline configuration source 及 checkout source 都是指定 repo main；關閉 fork secrets / build forks（依介面可用項目）。若無法確認有效限制，不放入 token。
- 只有在獨立核准及權限驗收後，才可在受限制的人工 context 加入環境變數 RADAR_GITHUB_TOKEN。不要貼在聊天、GitHub、命令參數或日誌。不使用 project-wide 環境變數。
- 人工正式發布另經核准後才可手動 Trigger pipeline，選 main，boolean publish_candidate=true；檢查來源後批准 approve-publication。預設 false 只抓取驗證。data 分支不執行 workflow，提交帶 [skip ci]。

## 驗收
- 現行 main 使用 Contents API 條件 PUT；已識別 blob SHA 的 ABA 競態，正式發布前須完成候選原子提交（expectedHeadOid）及隔離驗收。合成測試與全部官方來源重新抓取成功，才可能寫入。寫入前驗證 JSON、三來源、時間、SHA-256 格式、欄位及大小；比對現有快照時間，使用現有 blob SHA 做條件更新。沒有重試寫入、沒有強制覆寫。
- data/notices.json 已存在；不得使用舊網站複製內容偽造雲端更新。GitHub API 成功後以 COMMITTED_READBACK_PENDING 記錄 commit，再從 commit 固定 URL 及 data 分支 URL 匿名讀回，驗證 CORS 與逐位元組一致；全部成功才印 GITHUB_READBACK_VERIFIED。
- 若寫入逾時或讀回失敗，GitHub 可能已提交新快照；不宣稱舊快照仍在分支頭、不盲目重跑，先查遠端 commit。上一版本仍可由 Git 歷史復原。官方來源失敗或候選驗證失敗則不發送 PUT。
- 原 chatgpt.site 曾有匿名雲端讀取 403；本流程不繞過該限制。網站端應使用上述公開 URL，保留本地快照作 fallback；檢查 schema、欄位、時間及全部來源後才採用新快照，拒絕較舊資料，48 小時警示按最後實際驗證時間計算。不得在前端放任何 token。實際網頁載入及顯示更新時間必須驗收；未完成本次正式讀回前不能宣稱最新版本端到端成功。
- 既有唯讀排程與正式發布排程不同；不修改現有排程或沿用歷史規劃時段。先核對真實 schedule 及空 Context 正向、負向驗收，後續分別核准正式發布。[PR #2](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/2)（定期）與 [PR #4](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/4)（人工）仍為 Draft；須完成原子寫入、回退重放、實際權限、匿名讀回、網站讀取、來源失敗保留、告警及免費額度確認。
