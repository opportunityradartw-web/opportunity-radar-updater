# 機會雷達｜獨立更新程式（待驗證）

僅用於官方早期採購資訊：採購預告 [6574](https://data.gov.tw/dataset/6574)、公開閱覽 [7260](https://data.gov.tw/dataset/7260)、公開徵求 [7261](https://data.gov.tw/dataset/7261)。資料提供者：行政院公共工程委員會；[政府資料開放授權條款第 1 版](https://data.gov.tw/license)。正式公告、截止期限、更正、撤銷以政府電子採購網為準。

本 repo 僅包含獨立更新程式及合成測試；不含原私人 repo 歷史。2026-12-03 CircleCI 已完成三來源抓取及合成測試（1430 筆）；原網站匿名雲端讀取回 403，不啟用排程。

- GitHub Actions 僅保留手動備援，預設不發布：標準 runner、合成測試、官方三來源抓取及驗證。
- 網站 OIDC 必須限制指定 repository ID、repo owner ID、main、指定 workflow、允許觸發事件、issuer、audience、期限，確認原子更新與失敗保留。
- 完成網站授權後，手動選 publish=true，另一次三來源全通過才 PUT；匿名讀回逐位元組比對。
- 全部驗收通過才加入 UTC 23:17 與 11:17 的排程（台灣 07:17、19:17）；免費標準 runner，不使用付費服務。
- 不提交原始 XML、資料庫、憑證、原私人程式歷史或私人資料；不記錄 OIDC token。
- 原網站直寫方案保留但未驗證；不使用該方案作為 CircleCI 發布路徑。

## CircleCI 免費執行替代方案

已加入 [CircleCI 唯讀驗證設定](.circleci/config.yml) 與 [驗收文件](docs/circleci-validation.md)。未啟用 CircleCI 排程；GitHub Actions 不再因 push 自動執行。

## GitHub 公開資料中心

已準備 [手動發布與安全驗收流程](docs/github-data-publication.md)。尚未設定發布憑證、完成 GitHub 資料寫入及網站切換，排程保持關閉。
