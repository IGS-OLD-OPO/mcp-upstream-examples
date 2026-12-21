# llmwiki MCP 上游範例

從 `docs` 開始，可以看到同一位使用者能讀兩份各帶一個標籤的文件，卻不能讀同時帶這兩個標籤的文件。這個範例包可獨立安裝和測試。六個範例都用 Python MCP SDK 的 Streamable HTTP，端點固定為 `/mcp`。

## 快速開始

在本目錄開 PowerShell。以下使用實測的 Python 3.12 環境。

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py -m pytest -q
```

測試自行產生金鑰和身分票，不需連線到 llmwiki。獨立下載可跑 34 項測試。

啟動前，把下列範例網域換成你信任的閘道與上游主機。閘道來源只填 HTTPS 協定和主機，可含連接埠。上游主機填代理轉來的 Host 值。每個程序只服務一個 wiki。

```powershell
$env:GATEWAY_ORIGIN = 'https://wiki.example.org'
$env:WIKI_UNIT = 'art'
$env:UPSTREAM_HOST = 'docs.example.org'
& $py server.py docs --port 8002
```

另開 PowerShell 執行下列指令。沒有閘道簽的身分票時，應收到 `401 Unauthorized`。

```powershell
curl.exe -i -X POST http://127.0.0.1:8002/mcp
```

## 選擇範例並在 llmwiki 登記

每列可獨立啟動。換案例前，先把 `UPSTREAM_HOST` 改為該列的 HTTPS 主機名稱。將 HTTPS 反向代理指向同列的本機連接埠，保留 Host、身分與授權標頭。正式登記必須使用 HTTPS，閘道 會拒絕 HTTP，連線時也會拒絕本機與私有 IP。

| 案例與工具 | PowerShell 啟動指令 | 上游代號 | 登記端點示例 | credential_ref |
|---|---|---|---|---|
| 身分 `hello` | `& $py server.py hello --port 8001` | `art-hello` | `https://hello.example.org/mcp` | 留空 |
| 查詢 `search`、`read` | `& $py server.py docs --port 8002` | `art-docs` | `https://docs.example.org/mcp` | 留空 |
| 讀寫 `search`、`read`、`write` | `& $py server.py writer --port 8003` | `art-writer` | `https://writer.example.org/mcp` | 留空 |
| 探測 `hello` | `& $py server.py probe --port 8004` | `art-probe` | `https://probe.example.org/mcp` | 留空 |
| 上游憑證 `hello` | `& $py server.py secure --port 8005` | `art-secure` | `https://secure.example.org/mcp` | `LLMWIKI_UPSTREAM_ART_SECURE_TOKEN` |
| 防重放 `hello` | `& $py server.py replay --port 8006` | `art-replay` | `https://replay.example.org/mcp` | 留空 |

1. 使用 `secure` 前，在閘道和上游各自設定相同的 `LLMWIKI_UPSTREAM_ART_SECURE_TOKEN` 密值。變數名稱是 `LLMWIKI_UPSTREAM_<代號大寫，連字號改底線>_TOKEN`。登記只填變數名稱。上游會比對 `Authorization: Bearer <密值>`，不符回 401。
2. 由 wiki 擁有者或具代管資格的全站管理員申請上游，填入該列代號、實際資料接收方、HTTPS 端點和憑證參照。
3. 由 superadmin 探測、檢視工具並核准。所有案例在 `gateway:probe` 時都可初始化、列工具，呼叫工具只回錯誤。任何人的工具清單都相同。變更工具描述或參數也可能觸發重新核准。
4. 由 wiki 擁有者或具代管資格的全站管理員同意將該 wiki 的資料送往此上游，並確認用戶端政策允許 `pat`。成員要有對應權限，例如 `mcp:use:art-docs`。個人權杖（PAT）需勾選該 MCP 範圍，僅送往閘道。
5. 客戶端用 `Authorization: Bearer <PAT>` 連到 `GATEWAY_ORIGIN` 下的 `/llmwiki/gw/mcp`，呼叫 `art-docs__search`，參數為 `{}`。再用 `art-docs__read` 和 `{"doc_id":"ui"}` 讀取文件。讀寫範例可用 `art-writer__write` 和 `{"doc_id":"menu","text":"updated"}`。寫入只改程序記憶體，重啟就會還原。

## 如何判斷結果

[server.py](server.py) 定義工具與資料。[identity.py](identity.py) 驗證每次請求在 `x-llmwiki-identity` 標頭帶來的短效身分票（JWT）。公鑰集合（JWKS）取自 `GATEWAY_ORIGIN` 下的 `/llmwiki/gw/.well-known/jwks.json`，快取 30 秒，遇到未知金鑰代號會重抓。驗證通過才會把身分交給工具。

若第一筆 team 授權可寫 `ui`、`layout`，另一筆只能讀 `fx`，搜尋就會回傳 `["ui","menu","fx"]`。這組標籤是測試資料，實際使用要對應 wiki 的 tag 代號。

### wiki 與 tag 的範圍

- **wiki 靠 `unit` 區分。** 每張票都帶 `unit`（上游所屬的 wiki 代號）和 `aud`（本上游代號）。範例只服務 `WIKI_UNIT` 指定的一個 wiki，`unit` 或 `aud` 不符就回 401。多個 wiki 要分開跑程序，或自行依 `unit` 分開資料。
- **tag 是全站共用的，不是每個 wiki 各一套。** llmwiki 全站只有一份 tag 清單，名稱全站不重複；各 wiki 的 team 從這份清單挑要授權的 tag。同名 tag 在任何 wiki 都是同一個。
- **比對用代號，不用名稱。** 代號由系統產生，例如 `t-3fa91c02`，與名稱無關，改名不改代號。範例裡的 `ui`、`fx` 與文件中的 `art-ui`、`art-fx` 都只是說明用的假代號，不代表代號裡含 wiki 名稱。上游要把自己每筆資料標上真正的 tag 代號，再和票中的 `grants` 比對。

| 文件 | 標籤 | 可讀 | 可寫 |
|---|---|---|---|
| ui | ui | 是 | 是 |
| menu | ui、layout | 是 | 是 |
| fx | fx | 是 | 否 |
| cross | ui、fx | 否 | 否 |
| untagged | 無 | 否 | 否 |

每次都用當次票裡的 `grants` 逐筆檢查。單筆授權要涵蓋全部標籤，寫入還要求該筆 `write` 為真。無標籤一律拒絕。

**正式部署前要更換防重放儲存。** 六個範例都在單一程序的事件迴圈內記住用過的 `jti`（單次編號）至票到期。重啟會遺失紀錄，其他程序也看不到。多程序或多機部署時，請使用共享儲存，以 `(iss, jti)` 為鍵，將「不存在才新增」和到期設定合成一次不可分割的操作。

延伸閱讀包括[轉送規格](docs/forwarding-spec.md)、[標籤授權](docs/tag-authorization.md)與[測試紀錄](docs/test-record.md)。
