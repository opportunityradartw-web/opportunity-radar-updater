# CircleCI Free 驗收與部署

目前只啟用候選的驗證流程，沒有發布或排程功能。實際 CircleCI 專案尚未連線，未取得雲端執行證據。

## 首次驗證

1. 在 CircleCI 選 Free 方案，不升級、不加購 credits、不設定自動付費。
2. 使用 GitHub App，僅授權 opportunityradartw-web/opportunity-radar-updater；不要授權原私人 repo。選 main 和既有 .circleci/config.yml。
3. 使用 Docker small 執行 verify-only。只手動觸發首次測試；不要建立 schedule。
4. 確認合成測試、三來源即時抓取及驗證、候選 SHA-256，以及既有網站匿名讀回均成功。既有網站讀回是基準檢查，不是發布後的比對。
5. 不保存原始 XML、快照 artifact 或憑證；不開啟 fork 的 secrets 權限。

## 發布安全關卡（尚未實作）

網站目前僅有既有 GitHub OIDC 發布機制。CircleCI 不使用 GitHub 的身分憑證；建議採用 CircleCI OIDC V3，先核對組織、專案、pipeline 定義 ID，簽章/JWKS、issuer、audience、期限、checkout-source/ref、config-source/ref，兩組 source 均限定上述公開 repo，ref 均限定 refs/heads/main。依網站能力實作授權與原子更新、拒絕未授權及舊快照，禁止任意 issuer、任意 URL 或未驗證 token。不要記錄 token 或把它放進 GitHub。若不能管理網站端授權，不可直接啟用發布。

文件：https://circleci.com/docs/guides/permissions-authentication/openid-connect-tokens/

設定授權並驗證拒絕未授權請求後，新增獨立手動發布工作，先完整抓取驗證，再 PUT 並匿名讀回逐位元組比對。確認來源失敗時網站快照未改變。全部通過後才允許建立定期觸發器（臺灣 07:17、19:17；UTC 23:17、11:17）。需依實際免費額度與使用狀態定期確認，禁止付費升級。
