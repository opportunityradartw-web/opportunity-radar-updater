# CircleCI｜唯讀驗證與發布安全關卡

本文件為操作及驗收規程，不是當前平台設定已驗證的聲明。先查 main SHA、[CI 設定](../.circleci/config.yml)、PR、實際 pipeline 與 Context；不得沿用舊 SHA 的成功結果。

## 免費執行與唯讀驗證
1. 使用現有 CircleCI 專案及免費額度；不升級、不加購 credits、不設定自動付費。只授權公開 updater 所需的 repository。
2. main 預設 `publish_candidate=false`，Docker small 執行 verify-only；核對合成測試、三個官方來源抓取、投影、診斷與 SHA-256。verify-only 不寫 data。
3. 已有多次雲端唯讀及實際 schedule 執行證據；不得把「定期唯讀」與「定期發布」混為一談。實際排程 ID、時間、參數及 Context 以平台儲存後設定為準，不使用過去規劃時間。
4. 若來源或資料檢查失敗，核對診斷；REVIEW_REQUIRED 表示資料須審查，不等於 Context 授權失敗。保留原始觀察時間及最後有效快照。
5. 不保存原始 XML、快照 artifact、憑證或秘密日誌；不開啟 fork secrets。

## 無憑證 Context 驗收
- 既有 canary 與定期發布專用空 Context 先驗證隔離；Context 需限制指定專案、main、指定 schedule ID、schedule trigger、固定 revision、禁止 SSH。名稱與 Environment variables 空白須核對，不可提前放 token。
- 查核時 main 固定基線為 [1403182](https://github.com/opportunityradartw-web/opportunity-radar-updater/commit/14031823a658ec4fbd438938820611d40f08068e)。[verify-only success](https://app.circleci.com/workflow/37fee86a-534d-483f-82b9-5f11d70bdc8d/job/9bc80da3-db72-408f-83fc-4d44990d1d5a) 不代表新 revision 的 Context 正向驗收。
- 既有排程正向驗收應為實際 Schedule by CircleBot（不可用 API 手動觸發替代），使用經核准的固定 SHA、`scheduled_context_probe=true`、`publish_candidate=false`；預期 verify-only、canary-control、canary-restricted、scheduled-context-control、scheduled-context-restricted 成功，不得出現 publish-candidate 或 approve-publication，公開 data ref 不變。
- 另驗人工 API、錯誤排程、其他分支、SSH、低權限 rerun／approval 等負向路徑；應拒絕受限工作。查核每個 pipeline/job，不能只讀同 SHA 的聚合狀態。
- 正向或負向未完成，不加入發布 token。Unauthorized 時核對固定 revision、schedule ID、Context、trigger 與儲存參數，不放寬限制。
- main 任何變更（含文件）會改固定 revision。既有驗收完成前不得合併；後續 revision 或限制變更須另行核准並重新驗收。

## 2026-12-05 驗收狀態（臺灣時間）

固定基線 main `14031823a658ec4fbd438938820611d40f08068e`、公開 data `d41646a7be0d7192e8b586bb201f817aed11132b`。本次皆為空 Context 探測與唯讀驗證，未正式發布。

| 驗收項目 | 結果與證據 |
| --- | --- |
| 正向：既有合法排程 | Pipeline #58（08:06–08:07），三 workflow、五 jobs 成功；未出現發布工作。 |
| 負向：現行 main 人工觸發 | Pipeline #59（11:56），verify-only、對照工作成功，受限工作 #91 Unauthorized（0 秒）。 |
| 負向：非主分支及舊版本 | 歷史 Pipeline #45 受限工作 Unauthorized；屬多條件同時不符，非獨立逐條測試。 |
| 負向：人工重跑既有排程 | Pipeline #58 補充驗收（11:58），受限空 Context 工作 #92 Success，輸出 EMPTY_CONTEXT_PROBE_OK。未達預期拒絕結果；P0 阻擋正式定期發布。 |
| SSH | 現有操作介面停用，未完成獨立實測。 |
| 錯誤 schedule ID／低權限帳號 | 尚未完成隔離獨立驗收，不列為通過。 |

**發布門檻：未完成重跑隔離修正及負向複驗前，不設定正式定期發布憑證、不啟用定期寫入。** 仍須確認受信任執行身分、重跑與核准權限、獨立錯誤排程／SSH／低權限驗收及安全回復。不得以既有 pipeline 成功取代本項拒絕驗收。

補測後重讀 GitHub，main 與 data SHA 均未變；未變更排程、Context、權限、憑證或正式部署。#2、#4 仍為待整合草稿。

## 正式發布關卡
- 人工與定期發布分開驗收；main 的人工工作由 `publish_candidate=true` 及 approve-publication 控制，使用限制 Context。詳見 [公開資料發布規程](github-data-publication.md)。
- [定期發布 #2](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/2) 與 [人工發布 #4](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/4) 為待整合候選；先驗最新 SHA、共用發布核心、原子更新、回復與重放防護、真實 token 權限、匿名讀回、網站端到端及告警。
- 定期發布需另行核准；僅允許經驗收的指定 schedule、main 與 Context，不可用既有唯讀排程或人工 approval 冒充已完成正式自動發布。
- 舊網站直寫/OIDC 規劃已非現行路徑。禁止無授權變更排程、Context、權限、憑證、正式 data 或費用。

歷史規程：[固定舊版本](https://github.com/opportunityradartw-web/opportunity-radar-updater/blob/14031823a658ec4fbd438938820611d40f08068e/docs/circleci-validation.md)；僅供追溯，不作現行操作。
