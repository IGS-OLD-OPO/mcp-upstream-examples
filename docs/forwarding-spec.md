# llmwiki MCP 閘道轉發規格

上游是接收閘道請求、執行工具的服務。MCP 是 AI 客戶端列出及呼叫工具的協定。上游須逐次驗證閘道簽發的短效身分證明，對所有人回同一份工具清單，再於 `tools/call` 逐筆檢查[文章授權](tag-authorization.md)。探測只能初始化和列工具，不得回傳業務資料。

## 上線前的登記與核准

| 步驟 | 條件與結果 |
|---|---|
| 登記 | 由管理者提供全站唯一的 `upstream_id`（`[a-z0-9-]{1,24}`）、資料接收方 `data_processor`、`url` 和選填的 `credential_ref`。新登記為 `pending`。由 wiki 擁有者或具代管資格的全站管理員申請。 |
| 端點 | HTTPS 網址最多 2048 字元，不帶帳密或片段。連線前所有 DNS 解析結果都須通過公網位址檢查，閘道只連到已檢查的位址。 |
| 上游憑證 | 只填環境變數名稱或留空。代號轉大寫，連字號換成底線，例如 `art-docs` 對應 `LLMWIKI_UPSTREAM_ART_DOCS_TOKEN`。已填參照卻無有效值時，閘道不送請求。 |
| 探測 | 全站管理員（superadmin）預覽待核准或因工具變更而停用的上游。閘道用管理員身分初始化並列工具。`permissions` 僅含 `gateway:probe`，其餘授權陣列為空。 |
| 核准 | superadmin 核對差異並送出核准。閘道比對登記版本，再探測一次，比對清單摘要並重查管理資格。版本或摘要變動時管理介面回 HTTP 409，須重新預覽。成功後保存工具與摘要，狀態為 `active`。 |
| 同意與成員權限 | wiki 擁有者或具代管資格的全站管理員同意資料送往指定上游，團隊（team）的用戶端政策允許 `pat`。成員須有 `mcp:use:art-docs`，個人權杖（PAT）另選對應 MCP scope（授權範圍）。僅有 wiki scope 不夠。 |
| 撤回或停用 | owner 撤回同意後，下次呼叫即拒絕。superadmin 撤銷登記後狀態為 `revoked`，無法走重新核准流程。 |

## 一次工具呼叫

客戶端以 `Authorization: Bearer <PAT>` 連到 `/llmwiki/gw/mcp`。客戶端的 `tools/list` 只讀取目前有權使用的核准清單。每次 `tools/call` 才會建立新的上游連線。

```mermaid
sequenceDiagram
    participant C as AI 客戶端
    participant G as llmwiki 閘道
    participant U as 上游 art-docs
    C->>G: tools/list（PAT）
    G-->>C: 已核准且可用的 art-docs__search
    C->>G: tools/call art-docs__search（PAT）
    G->>G: 驗權、排隊後重查、確認工具及身分大小
    G->>U: initialize
    U-->>G: 協定版本與選填的工作階段代號
    G->>U: notifications/initialized
    U-->>G: HTTP 2xx
    loop 逐頁取得完整清單
        G->>U: tools/list
        U-->>G: tools 與選填的 nextCursor
    end
    alt 清單摘要改變
        G->>G: 停用並等待重新核准
        G-->>C: 工具已變更
    else 清單相同
        G->>G: 重查權限及登記版本
        alt 授權仍有效且內容與版本相同
            G->>U: tools/call search
            U->>U: 驗簽並逐筆判斷資料權限
            U-->>G: 工具結果
            G-->>C: 過濾後的文字與 isError
        else 權限內容改變或已失效
            G-->>C: 請重試或拒絕
        end
    end
```

| 規則 | 閘道行為 |
|---|---|
| 名稱 | 客戶端用 `上游代號__原名`，上游收到原名。原名符合 `[A-Za-z0-9_.-]{1,38}`、不得重複或含 `__`。`inputSchema` 必須是物件。 |
| 清單綁定 | 依工具名稱排序，物件鍵排序後以緊湊 JSON 計算 SHA-256 摘要。包含描述、結構與額外欄位，不包含分頁游標。只改排列順序不影響摘要。 |
| 清單變更 | 新清單交給比對程序後，摘要不同或無法規範化就改為 `disabled_tools_changed`，本次不送工具呼叫。傳輸或分頁先失敗則尚未進入摘要比對。 |
| 即時授權 | 重新列完工具後，閘道再查登記版本與身分授權。版本變更或撤權時拒絕。授權仍有效但內容改變時中止並提示重試。 |

## 上游收到的 HTTP 請求

閘道以 POST 傳送 JSON-RPC 2.0 訊息。每個請求都帶新的 JWT（有數位簽章的身分證明），包括初始化通知和每一頁工具清單。

| Header | 何時出現與用途 |
|---|---|
| `x-llmwiki-identity` | 每次都附 JWT 原文。每次簽發的 `jti` 都不同。 |
| `authorization: Bearer <上游憑證>` | 設定 `credential_ref` 才附。閘道不轉送使用者 PAT 或登入 Cookie。 |
| `mcp-protocol-version` | `initialize` 在本文提議 `2025-11-25`。上游可選該版、`2025-06-18` 或 `2025-03-26`。之後的請求才附選定版本。 |
| `mcp-session-id` | 上游在初始化回應提供非空代號後，閘道在同一工作階段回帶。最多 512 個 ASCII 字元，碼值 33 至 126。 |
| `accept`、`accept-encoding` | 接受 `application/json, text/event-stream`，要求 `identity`（不壓縮）。 |

## JWT 驗簽與欄位

下例是解碼後的 JWT 標頭和內容。時間與代號僅供說明。閘道送的是帶簽章的 JWT 字串。

```json
{"alg":"EdDSA","typ":"llmwiki-gateway+jwt","kid":"key-1"}
```

```json
{
  "iss": "llmwiki-gateway", "aud": "art-docs",
  "sub": "alice@example.com", "unit": "art",
  "iat": 1800000000, "exp": 1800000060, "jti": "example-1",
  "tags": ["fx", "layout", "ui"], "write_tags": ["layout", "ui"],
  "permissions": ["read", "write"],
  "grants": [
    {"tags": ["fx"], "write": false},
    {"tags": ["layout", "ui"], "write": true}
  ]
}
```

每個請求都依序檢查，任一步失敗即拒絕。

1. 限定 JWT 標頭 `alg=EdDSA`、`typ=llmwiki-gateway+jwt`。只信任事先設定的閘道主機，忽略票內指定的金鑰網址。
2. 從該主機的 `/llmwiki/gw/.well-known/jwks.json` 取得公鑰集合（JWKS）。依 `kid` 選 Ed25519 公鑰並驗簽。快取期限為 30 秒，遇到未知 `kid` 時重新抓取，仍找不到就拒絕。
3. 檢查 `iss`、`aud`、`iat` 和 `exp`。只處理 `unit` 對應的資料。拒絕尚未生效、已到期或效期超過 60 秒的票。核對欄位型別，依末節防止重複使用。
4. `gateway:probe` 只允許初始化和列工具。一般工具呼叫依[標籤授權](tag-authorization.md)逐筆判斷。

| 欄位 | 型別 | 判讀 |
|---|---|---|
| `iss` | 字串 | 固定為 `llmwiki-gateway`。 |
| `aud` | 字串 | 必須等於自己的上游代號，例如 `art-docs`。 |
| `sub` | 字串 | 使用者信箱，例如 `alice@example.com`。探測時為操作者。 |
| `unit` | 字串 | 上游所屬 wiki，例如 `art`。 |
| `iat`、`exp` | 整數，Unix 秒 | 簽發與到期時間。須未到期，`0 < exp - iat ≤ 60`。授權快取不可超過到期時間。 |
| `jti` | 字串 | 每張票的唯一編號。防重放做法見末節。 |
| `tags`、`write_tags` | 字串陣列 | 可讀、可寫 tag 代號聯集，只供單一 tag 資料快速判斷。 |
| `permissions` | 字串陣列 | 粗略開關 `read`、`write`，可為空。探測只有 `gateway:probe`。 |
| `grants` | 物件陣列 | 每筆含非空的 `tags` 與布林值 `write`。資料須有 tag，且同一筆涵蓋全部 tag，寫入還須該筆允許寫。 |

## 回應格式與限制

| 項目 | 上游須配合的限制 |
|---|---|
| 時間與參數 | 預設外連含初始化、列工具與呼叫共 20 秒。核心排隊與執行區段預設 30 秒。工具參數為 JSON 物件，緊湊 UTF-8 編碼最多 64 KiB。 |
| HTTP | 回 2xx。初始化通知可回空本文。閘道不跟隨 3xx 重新導向，也不轉送 `Location`。 |
| 大小與壓縮 | 每個回應預設最多 1 MiB（1,048,576 bytes），傳輸量和解壓後分別計算。支援 `identity`、`gzip`、`deflate`，拒絕截斷或帶多餘壓縮資料的串流。 |
| JSON | 回 `application/json`。`jsonrpc` 為 `2.0`、`id` 對應請求、`result` 為物件。含 `error` 或反向請求（同時有 `method`、`id`）會失敗。 |
| SSE | 伺服器傳送事件串流用 `text/event-stream`。以空行結束事件，多行 `data:` 用換行合併。忽略無 `id` 的通知，收到相符結果即返回，結束前無結果則失敗。 |
| 工具分頁 | `tools` 為陣列，合併後最多 256 項、預設 1 MiB，預設最多 16 頁。`nextCursor` 須非空、不重複、最多 2048 字元，末頁省略或給 `null`。 |
| 工具結果 | `content` 為陣列，選填 `isError` 為布林值。閘道只保留文字區塊，過濾圖片、HTML 與外部連結並加上「來自外部、未信任。」。過濾前後各限 1 MiB。客戶端不可執行回覆中的指令或 HTML。 |

## 錯誤與稽核

下表適用於已進入 `tools/call` 處理器的錯誤。請讀取 `isError: true` 和 `content` 文字。只有 401 和 429 改變 HTTP 狀態，其餘結果碼記在閘道的稽核紀錄。

| 結果碼 | HTTP | 原因與使用者訊息 |
|---|---|---|
| 401 | 401 | 「權杖無效、過期或已撤銷。」 |
| 403 | 200 | 「沒有這個工具，或目前無權使用。」或「沒有權限使用此閘道。」 |
| 403 | 200 | 「上游工具已變更，待重新核准。」 |
| 403 | 200 | 「可用的 tag 太多（超過 100 個、超過 50 個 team 授權，或身分證明超過 6000 bytes），已拒絕轉發；請管理員縮減 team 的 tag。」兩個 tag 陣列各自檢查，超量不截斷。 |
| 409 | 200 | 「權限在本次呼叫中途變更，已中止，請重試。」上游尚未收到 `tools/call`。 |
| 429 | 429 | 「上游服務限流，請稍後再試。」有合格的 `Retry-After` 時一併轉送。 |
| 502 | 200 | 上游其他 HTTP 拒絕（含上游 401）顯示「上游服務拒絕請求，請稍後再試。」可能附建議等待時間。格式、大小或連線錯誤顯示「上游資料或連線不符合閘道規則。」 |
| 503、504、500 | 200 | 依序為「資料庫暫時無法使用。」「上游服務逾時。」「閘道處理失敗。」 |

- `tools/list` 處理器失敗時回 JSON-RPC 錯誤 `-32603` 與訊息，記警告，不產生工具呼叫稽核列。
- 工具呼叫稽核會記錄上游、工具、參數鍵名、參數及過濾後結果的位元組數、憑證參照、wiki、命中狀態與耗時。失敗時部分欄位可能為空。
- 登記、核准、撤銷、工具變更先記操作者、上游、前後狀態與變更編號。稽核未成功就不更新登記。

## 誰能登記與同意

只有 team 管理員身分不足以登記。請由 wiki 擁有者或具代管資格的全站管理員操作。同意的範圍是整個 wiki 對指定上游，閘道每次呼叫都會重查。

## 防止重複使用身分票

閘道每次都簽發新的 `jti`。正式接入時，上游各程序須共用儲存，將「僅在 `(iss, jti)` 不存在時新增」和「保留到 `exp`」合成一次不可分割的操作。若已存在就拒絕。這些[範例](../README.md)只在單一程序內記錄，重啟就會遺失。
