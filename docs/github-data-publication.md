# 公開資料中心｜受控發布與回復

本文件區分 main 已實作能力與待整合候選；不能以程式、mock 或 CI success 取代正式發布驗收。

## 資料與現況
- 分支 `data`、檔案 `data/notices.json` 已有有效公開快照；[浮動 URL](https://raw.githubusercontent.com/opportunityradartw-web/opportunity-radar-updater/data/data/notices.json)。
- 查核時固定資料版本為 [d41646a](https://github.com/opportunityradartw-web/opportunity-radar-updater/commit/d41646a7be0d7192e8b586bb201f817aed11132b)，不是永久分支頭；每次發布前重讀實際 HEAD。
- 網站已具備公開 JSON 讀取與備援路徑；最新正式站端到端驗收仍須獨立確認。已有唯讀排程紀錄，不等於已啟用定期發布。

## 憑證與權限
- GitHub fine-grained PAT：Resource owner opportunityradartw-web；Only select repositories，僅 opportunity-radar-updater；Contents read/write、Metadata read（自動），短效期限（建議 30 天）；不授權 Actions、Workflows、Administration 或私人 repo。Contents write 為 repo 級，非單一路徑；核對可用的 main 保護、寫入者限制與實際 token 能力。
- 人工 Context `radar-snapshot-publisher`：限 updater 專案、main、禁止 SSH；核對 pipeline config 與 checkout source、fork secrets、低權限重跑及人工批准。現有設定及真實 token 權限／有效期須以平台證據確認。
- 定期 Context 與人工分開；先按 [CircleCI 驗收](circleci-validation.md) 完成無憑證正負向測試。不得先放真實 token、放寬固定 revision 或以舊驗收代替新 SHA。
- 另行核准後才可於符合限制的 Context 設定 `RADAR_GITHUB_TOKEN`。不得貼在聊天、GitHub、命令參數、日誌或前端，不使用 project-wide 環境變數。

## main 現行人工發布（非自動寫入）
1. 另取得正式寫入核准；固定 main SHA、最新 data HEAD、來源與免費額度。未完成憑證及發布安全驗收不得執行。
2. 現行 CircleCI 設定：main、手動觸發 `publish_candidate=true`，由 approve-publication 批准後才允許 publish-candidate；預設 false 為唯讀。使用 serial-group 序列化發布，不讓 data 分支執行 workflow。
3. 合成測試、三官方來源重新抓取與投影驗證必須通過。檢查 schema、欄位、大小、hash、時間順序、每個來源的筆數及診斷；現行零縮水，縮水／REVIEW_REQUIRED 不寫入。三來源同進同退，失敗不更新觀察時間。
4. 現行 main 使用 GitHub Contents API 前版 blob SHA 條件更新；無強制覆寫、無寫入重試。此方式仍存在恢復相同 bytes 後的 ABA 重放風險，不宣稱分支 HEAD 原子保護已完成。
5. API 成功後記錄 COMMITTED_READBACK_PENDING、commit SHA；從 commit 固定 URL 及 data 浮動 URL 匿名讀回，核對 CORS、逐位元組一致與 GITHUB_READBACK_VERIFIED。若寫入逾時或讀回失敗，可能已提交；先核對遠端 commit，不盲目重跑、不宣稱舊快照仍為分支頭。

## 待整合：原子發布與定期更新
- **2026-12-05 安全發布門檻（P0，未通過）：** 定期 Context 無憑證補測尚未通過全部拒絕情境（含重跑隔離）；詳見 [CircleCI 驗收紀錄](circleci-validation.md#2026-12-05-驗收狀態臺灣時間)。先修正並通過獨立負向測試，維持現行唯讀排程，不填入正式定期發布憑證、不啟用自動寫入；本次 GitHub main 與 data 未變。
- [#2 定期發布](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/2) 與 [#4 人工發布](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/4)：審查共用發布核心及合併順序；候選以分支 HEAD 條件寫入（expectedHeadOid）防止 ABA，無退回舊 API 或重試寫入。先驗最新 SHA、真實 token、並行衝突、回退後重放、匿名讀回。
- 人工縮水審查與定期窄幅自動確認屬候選，未整合前仍用 main 規則。定期不能沿用人工收據；異常、衝突、較大或多來源縮水保留有效資料，不推測下架原因。
- 五組其他機關來源自動更新屬候選；依各來源權利、投影、實際 reader、時間、完整性與失敗保留驗證；區分全成功、部分失敗、全失敗及無變更，記錄獨立的發布結果。不得把缺資料當零筆。
- 首次受控發布及網站端到端成功、告警、免費額度、定期 Context 正負向與真實寫入驗收通過後，另行核准正式定期發布；不沿用歷史規劃時間、不擅改既有唯讀排程。

## 網站驗收與回復
- 實際瀏覽器核對公開資料讀取、CORS、schema、三來源、時間、拒絕舊資料、冷暖失敗與備援。48 小時警示依實際最早來源觀察時間，不以下載或快取時間重置。不可在前端使用 token。
- 發布失敗或讀回不一致先停止後續寫入、核對遠端 HEAD 與固定 URL，記錄告警與部分失敗。回復需另核准，使用已驗證且符合現行來源政策的快照與新提交，保留 Git 歷史；不得強推、抹除歷史或重放已過期候選。
- 正式資料與網站部署分別核准；資料驗收不得用舊網站直寫/OIDC 方案取代。

歷史規程：[固定舊版本](https://github.com/opportunityradartw-web/opportunity-radar-updater/blob/14031823a658ec4fbd438938820611d40f08068e/docs/github-data-publication.md)；僅供追溯，不作現行操作。
