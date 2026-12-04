# 原子發布候選（未啟用）
現行 Contents API 使用 blob SHA，無法防止讀取後分支回退到相同 bytes 但不同 commit 的 ABA 競態。候選改用 GitHub GraphQL createCommitOnBranch 的 expectedHeadOid，單次更新 data/data/notices.json，基線固定到已驗證 commit。官方：https://docs.github.com/en/graphql/reference/commits 。不允許 fallback 到 Contents PUT，不重試 mutation，不強推。遇到不明結果先唯讀核對遠端 head 與固定 commit；成功後仍需匿名固定／浮動 URL 逐 bytes 和 CORS 讀回。
測試為合成 server，沒有真實憑證或網路 mutation。實際 token 權限、分支規則與 provider 原子語意仍須隔離驗收。正式 data 不得用作測試分支。回退應建立新 commit，不得強推至舊 head；若強推至完全相同舊 commit，expectedHeadOid 本身無法辨識該歷史。既有零縮水政策及排程維持不變。
