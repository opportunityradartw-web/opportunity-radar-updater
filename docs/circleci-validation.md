# CircleCI Free 驗收與部署

## 現況（2026-12-05）

已接入 CircleCI，main 基線 `14031823a658ec4fbd438938820611d40f08068e` 的 [verify-only](https://app.circleci.com/workflow/37fee86a-534d-483f-82b9-5f11d70bdc8d/job/9bc80da3-db72-408f-83fc-4d44990d1d5a) 成功。已有定期唯讀排程歷史證據；最新實際排程設定、空 Context 正向驗收尚待平台讀回。正式定期發布未完成驗收。

## 唯讀驗收

1. 確認 Free 方案與剩餘 credits，不升級、不加購、不設定額外付費。
2. 使用現有 updater project 及 main 固定 revision；不變更 GitHub App 授權、Context、憑證或排程。
3. 核對實際 Schedule 觸發與固定 revision；預期 verify-only、canary-control、canary-restricted、scheduled-context-control、scheduled-context-restricted 成功，且不得有 publish-candidate 或 approve-publication。手動觸發不能替代排程正向證據。
4. 記錄三來源抓取、合成測試、候選 SHA-256、Context 結果及 data 分支不變；資料縮水診斷需另行判斷，不將唯讀驗收當正式發布。
5. 不保存原始 XML、私人資料或憑證，不開啟 fork secrets 權限。

## 正式發布安全關卡（尚待驗收）

依 [公開資料中心驗收流程](github-data-publication.md)、[定期發布 PR #2](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/2) 與 [人工發布 PR #4](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/4) 審查。兩個 PR 仍為 Draft。使用分離受限 Context、最小權限、固定 revision、可信觸發事件、禁止 SSH；實際驗證拒絕未授權、回退重放、原子條件寫入與匿名讀回。不得在驗收及另行核准前加入憑證或啟用正式寫入。現行 GitHub data 路徑不使用原網站直寫 OIDC 方案。

原始首次接入及 OIDC 規劃保留於 [歷史版本](https://github.com/opportunityradartw-web/opportunity-radar-updater/blob/14031823a658ec4fbd438938820611d40f08068e/docs/circleci-validation.md)，不作為目前排程或授權操作指令。
