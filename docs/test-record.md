# MCP 上游範例測試紀錄

2026-12-18 在 Windows PowerShell 用 Python 3.12.14 建立乾淨環境。六個範例共 34 項測試全部通過。測試自行產生 Ed25519 金鑰、簽發 JWT，並在程序內模擬公鑰下載與 HTTP 請求，不需連到閘道。

## 從乾淨環境重跑

在剛下載的範例根目錄執行。安裝套件需要網路，測試本身可離線執行。

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py -m pytest -q
```

本次使用 [requirements.txt](../requirements.txt) 指定的版本。結果為 `34 passed, 1 warning`，結束碼 0。警告來自 Starlette 測試客戶端使用即將淘汰的 AnyIO 別名。

## 案例與測試

| 案例 | 測試名稱 | 驗證行為 |
|---|---|---|
| hello | `test_hello`、`test_invalid_identity`、`test_bad_signature_and_missing_identity`、`test_lifetime`、`test_rotation` | 回傳身分、wiki 與授權。拒絕缺票、錯簽章、錯 alg、typ、iss、aud、unit、缺必要欄位、未知 kid、過期和 61 秒效期。60 秒通過，換 kid 重抓公鑰。 |
| docs | `test_same_team_only`、`test_revoked_next_call` | 同筆授權可讀，跨 team 與無標籤不可讀。撤權後下一次搜尋為空。 |
| writer | `test_write_then_read`、`test_denied_write`、`test_grant_must_itself_allow_write` | 成功後讀回新值。拒絕跨 team、無標籤、唯讀及不存在的文件。兩筆可各寫一個標籤仍無法取代涵蓋整份文件的寫入授權。 |
| probe | `test_probe_and_stable_catalog` | 探測能初始化且工具清單完全相同，所有工具僅回探測拒絕訊息。 |
| secure | `test_credential`、`test_missing_configuration` | Bearer 正確才放行，缺漏或錯誤回 401。未設定變數無法建立服務。 |
| replay | `test_replay` | 同票依序回 200、401，新票回 200。 |

測試位於 [test_identity.py](../tests/test_identity.py) 和 [test_documents.py](../tests/test_documents.py)。[conftest.py](../tests/conftest.py) 提供模擬閘道。授權判準見[標籤授權](tag-authorization.md)。

## 突變檢查

刻意在測試程序內把 [Identity.allows](../identity.py) 的單筆授權判斷換成所有標籤的聯集。以下指令只改記憶體中的函式，程序結束後即失效。

```powershell
@'
import identity, inspect, pytest, textwrap
src = textwrap.dedent(inspect.getsource(identity.Identity.allows))
exec(src.replace("tags.issubset(grant.tags)", "tags.issubset(self.tags)"))
identity.Identity.allows = allows
raise SystemExit(pytest.main(["-q", "--tb=short"]))
'@ | & $py -
```

實測 `4 failed, 30 passed, 2 warnings`，結束碼 1。

| 失敗測試 | 預期與實際差異 |
|---|---|
| `test_same_team_only` | 預期搜尋只回 `["ui","menu","fx"]`，實際多出 `cross`。 |
| `test_denied_write[cross]` | 跨團隊文件應拒寫，實際回 `Saved`。 |
| `test_denied_write[fx]` | 唯讀文件應拒寫，實際回 `Saved`。 |
| `test_grant_must_itself_allow_write` | 沒有一筆可寫授權完整涵蓋 `menu`，實際仍回 `Saved`。 |

另起程序執行 `& $py -m pytest -q`，結果恢復為 `34 passed, 1 warning`，結束碼 0。

## 未驗證範圍

本次未測正式 DNS、TLS、反向代理、公鑰站台、PAT 登入或管理核准。單程序範例無法防止其他程序或重啟後重複使用同一張票。
