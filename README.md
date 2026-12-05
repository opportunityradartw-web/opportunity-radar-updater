# 機會雷達｜獨立資料更新器

機會雷達公開資料的獨立更新程式：抓取官方來源、驗證、產生快照與受控發布。不含私人 repository 歷史。

## 資料範圍
現行 main：行政院公共工程委員會提供的採購預告 [6574](https://data.gov.tw/dataset/6574)、公開閱覽 [7260](https://data.gov.tw/dataset/7260)、公開徵求 [7261](https://data.gov.tw/dataset/7261)。依 [政府資料開放授權條款第 1 版](https://data.gov.tw/license) 使用；這些為早期資訊，不等同正式招標。正式公告、資格、期限、更正及撤銷以 [政府電子採購網](https://web.pcc.gov.tw/) 為準。

其他五組機關來源的自動更新仍在候選整合及驗收階段。臺南市專屬來源不納入，不抓取、不更新；全國性工程會資料自然包含的臺南案件照常收錄。

## 架構與操作
- main：更新程式、合成測試、驗證與發布設定。
- data：公開 JSON 快照；[浮動資料 URL](https://raw.githubusercontent.com/opportunityradartw-web/opportunity-radar-updater/data/data/notices.json)。資料已存在，不表示定期發布已完成。
- CircleCI：主要唯讀驗證與受控人工發布環境；既有唯讀排程已有執行證據。最新排程、限制與驗收結果以實際平台證據為準。
- GitHub Actions：手動備援，不作自動發布。
- 定期正式寫入仍待候選整合、安全驗收及獨立核准。2026-12-05 無憑證排程正向與人工新觸發拒絕已通過，但重跑隔離補測未通過（P0），維持唯讀；不得啟用正式定期發布憑證。參見 [#2 定期發布](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/2) 與 [#4 人工發布](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/4)。

## 安全與營運
- 預設唯讀，人工發布須核准；三來源同進同退，驗證失敗保留最後有效快照與原觀察時間。不得以缺資料當零筆、以歷史成功當本次驗收。
- 寫入需條件更新及匿名固定／浮動 URL 讀回；不得盲目重試寫入。48 小時時效警示不構成降低驗證標準的理由。
- 不提交原始 XML、憑證、私人資料或敏感日誌；不把 token 放入前端。免費方案、零額外費用，不升級、不加購。
- 正式發布、排程、Context、權限、憑證及費用變動另行核准；固定 revision 驗收期間不得更動 main（含文件提交合併）。

操作規程：[CircleCI 驗收](docs/circleci-validation.md)、[公開資料發布](docs/github-data-publication.md)。舊網站直寫及 OIDC 方案非現行 CircleCI 發布路徑；不要沿用歷史排程時間或參數。
