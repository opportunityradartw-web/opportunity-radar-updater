# 機會雷達｜獨立更新程式（正式自動發布待驗收）

僅用於官方早期採購資訊：採購預告 [6574](https://data.gov.tw/dataset/6574)、公開閱覽 [7260](https://data.gov.tw/dataset/7260)、公開徵求 [7261](https://data.gov.tw/dataset/7261)。資料提供者：行政院公共工程委員會；[政府資料開放授權條款第 1 版](https://data.gov.tw/license)。正式公告、截止期限、更正、撤銷以政府電子採購網為準。

本 repo 僅包含獨立更新程式及合成測試；不含原私人 repo 歷史。

## 現況（2026-12-05）

- main 基線 `14031823a658ec4fbd438938820611d40f08068e` 的 [CircleCI verify-only](https://app.circleci.com/workflow/37fee86a-534d-483f-82b9-5f11d70bdc8d/job/9bc80da3-db72-408f-83fc-4d44990d1d5a) 成功；既有定期唯讀驗證有歷史執行證據。最新排程設定及空 Context 正向驗收仍待平台實際證據；唯讀驗證不發布資料。
- 公開 [data/notices.json](https://raw.githubusercontent.com/opportunityradartw-web/opportunity-radar-updater/data/data/notices.json) 已存在，固定提交 [d41646a](https://github.com/opportunityradartw-web/opportunity-radar-updater/commit/d41646a7be0d7192e8b586bb201f817aed11132b)：1,418 筆（577/187/654），生成時間 2026-12-04 03:05:58 臺灣時間。觀察時間不因唯讀驗證重置。
- 定期發布 [PR #2](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/2) 與人工發布 [PR #4](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/4) 仍為 Draft。原子提交、權限隔離、正式寫入及排程發布待驗收，不能將候選測試當成正式發布。
- GitHub Actions 僅保留手動備援，預設不發布。既有網站直寫 OIDC 方案保留但未驗證，不作為 CircleCI 發布路徑。
- 不提交原始 XML、資料庫、憑證、私人歷史或私人資料；不記錄 token。使用既有免費服務，不增加費用。
- 臺南專屬來源永久排除；工程會全國資料自然包含的臺南案件正常保留。

## 操作與驗收

- [CircleCI 唯讀驗證設定](.circleci/config.yml) 與 [驗收文件](docs/circleci-validation.md)
- [GitHub 公開資料中心與發布安全門檻](docs/github-data-publication.md)
- [歷史版本及原網站直寫規劃](https://github.com/opportunityradartw-web/opportunity-radar-updater/blob/14031823a658ec4fbd438938820611d40f08068e/README.md)

正式發布、排程設定、憑證及權限變更需另行核准；本次文件同步不變更既有設定。
