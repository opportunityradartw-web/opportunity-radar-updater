# 機會雷達｜獨立公開資料更新器

免費、免登入的機會雷達公開資料供應工具。僅處理行政院公共工程委員會的早期採購訊號：[採購預告 6574](https://data.gov.tw/dataset/6574)、[公開閱覽 7260](https://data.gov.tw/dataset/7260)、[公開徵求 7261](https://data.gov.tw/dataset/7261)，依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)使用。不是全國即時正式招標或決標資料；投標前以[政府電子採購網](https://web.pcc.gov.tw/)正式原文為準。

## 公開資料與現況（2026-12-04，臺灣時間）

- [正式網站](https://opportunity-radar-tw.notablebuckle256.chatgpt.site/)讀取 [data 分支 JSON](https://raw.githubusercontent.com/opportunityradartw-web/opportunity-radar-updater/data/data/notices.json)，以最後有效快照作備援。
- [固定公開版本 d41646a](https://github.com/opportunityradartw-web/opportunity-radar-updater/blob/d41646a7be0d7192e8b586bb201f817aed11132b/data/notices.json)：2026-12-04 03:05:58 生成，1,418 筆。此為已知固定證據，不宣稱為永遠最新。
- 既有 [CircleCI 排程 #13](https://app.circleci.com/pipelines/github/opportunityradartw-web/opportunity-radar-updater/13) 已有唯讀成功證據；排程設定依既有驗收為臺灣時間 08:00／18:00 時段。自動發布尚未核准或啟用。
- [PR #4](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/4) 為人工審核候選，[PR #2](https://github.com/opportunityradartw-web/opportunity-radar-updater/pull/2) 為定期發布候選；以當前 PR、分支及平台實際狀態為準，不以歷史 README 或模擬寫入當作正式驗收。
- 保留逐來源零縮水政策。資料減少時先核對來源及收據，不自動放寬門檻。
- 本次文件及程式候選整理未變更正式網站、公開 data、排程、權限或費用，也未複驗最新 CircleCI 帳務或正式發布。

## 安全開發與唯讀驗收

Python 3.12，於儲存庫根目錄執行：

```sh
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
```

此為合成回歸測試，不需要發布憑證。真實來源擷取需另行執行並保留有效資料；依既有 CircleCI [設定](.circleci/config.yml) 檢視唯讀工作。未取得發布核准，不執行任何發布命令。

## 發布與維護

- [GitHub 資料發布安全規範](docs/github-data-publication.md)、[筆數校準](docs/count-calibration.md)、[CircleCI 歷史驗收](docs/circleci-validation.md)。歷史紀錄可能包含舊部署方案、舊時間與未完成初次發布的敘述，不作當前操作依據。
- 正式發布須核對來源、快照格式、前版、審核者權限、單次條件寫入、匿名讀回、復原及重放防護。正式 Sites、權限、憑證、排程、費用變更均另行核准。
- 不提交原始 XML、私人程式歷史、資料庫、憑證或敏感日誌；不得在網站前端放置 token。
- 原網站直寫方案與 GitHub Actions 僅留作歷史或手動備援，不作現行 CircleCI 正式發布路徑。
