# FastAPI ToDo API 雲端架構設計（GCP）

## 1. 目標與非目標

### 目標
- 支援中小流量到中高流量的 API 服務，並可水平擴展。
- 降低單點故障，提供可觀測性與可回滾部署能力。
- 兼顧成本效率與營運便利性。

### 非目標
- 不在本階段設計跨區域多活（active-active）資料庫寫入。
- 不在本階段導入事件驅動重構（例如完整 CQRS）。

## 2. 建議架構總覽

### 核心元件
- Compute: `Cloud Run`（容器化 FastAPI）
- Database: `Cloud SQL for PostgreSQL`（正式環境）
- Network Security: `Serverless VPC Access` + `Private IP` 連線到 Cloud SQL
- Secret 管理: `Secret Manager`（DB 密碼、API 金鑰等）
- Load balancing & edge: `Cloud Load Balancing` + `Cloud Armor`
- Observability: `Cloud Logging`、`Cloud Monitoring`、`Cloud Trace`
- CI/CD: `Cloud Build` + `Artifact Registry`

### 資料流（請求路徑）
1. Client 請求進入 Global HTTP(S) Load Balancer。  
2. 經 `Cloud Armor` 做基本 WAF / IP 規則後轉送到 `Cloud Run`。  
3. Cloud Run 服務讀取 `Secret Manager` 設定並透過 VPC Connector 連 Cloud SQL。  
4. 應用程式執行 SQL（含索引）後回傳 JSON。  
5. logs/metrics/traces 進入 GCP 觀測系統並可設定告警。

## 3. 各層設計與理由

## 3.1 應用層（Cloud Run）
- 優點
  - 無伺服器維運負擔低。
  - 依流量自動擴縮，閒置幾乎零成本。
  - 對 FastAPI 容器部署友善。
- 設定建議
  - `min instances`: 1（減少冷啟動）
  - `max instances`: 依壓測決定（例如 20 起）
  - `concurrency`: 20~80（依 CPU 與延遲目標調整）
  - Readiness/Health endpoint 使用現有 `/health-check`

## 3.2 資料層（Cloud SQL for PostgreSQL）
- 生產環境不建議 SQLite（單機檔案 DB，不利擴展與 HA）。
- 採用 PostgreSQL 可支援交易一致性、鎖、索引與備份機制。
- 建議
  - 啟用自動備份與 PITR（Point-in-Time Recovery）
  - 高可用（Regional）版型用於正式環境
  - 連線池控制（避免 Cloud Run 突增造成連線耗盡）

## 3.3 網路與安全
- Cloud Run 設為只允許經由 LB 入口（不直接公開服務 URL）。
- Cloud SQL 使用 Private IP，避免公開網際網路暴露。
- IAM 最小權限
  - Cloud Run SA: `Secret Manager Secret Accessor`
  - Cloud Run SA: Cloud SQL 必要連線權限
- 機密資訊（DB 密碼、token seed）僅存 Secret Manager。

## 3.4 可觀測性與運維
- Logging
  - 結構化 JSON log，欄位含 request_id、status_code、latency。
- Metrics
  - P95/P99 延遲、5xx 比率、容器 CPU/記憶體、DB 連線數。
- Alerting
  - 5xx 比率連續 5 分鐘超標觸發告警。
  - DB CPU/連線數高水位告警。

## 4. 部署流程（CI/CD）

1. 開發者 push 到 `main`。  
2. `Cloud Build` 執行：  
   - 單元測試與整合測試  
   - 靜態檢查（ruff/mypy）  
   - 建置容器映像檔  
3. 映像檔推到 `Artifact Registry`。  
4. 部署到 Cloud Run 新 revision。  
5. 先導流 5%（canary），監控穩定後全量切換。  
6. 異常時快速回滾到前一 revision。

## 5. 擴展與效能策略

- 應用層
  - 透過 Cloud Run 自動擴縮吸收尖峰流量。
  - 針對讀多寫少查詢可引入 `Memorystore (Redis)` 快取。
- 資料層
  - 以索引優化熱路徑查詢（例如 owner/done/created_at）。
  - 大量資料時考慮分區表（時間分區）與讀寫分離。

## 6. 成本與取捨

### Cloud Run vs GKE
- Cloud Run
  - 優點: 維運成本低、上手快、彈性縮放好。
  - 缺點: 進階網路/sidecar/daemon 控制彈性較低。
- GKE
  - 優點: 控制面最完整，適合複雜平台能力。
  - 缺點: 維運門檻與固定成本較高。

本題型 API 服務建議優先採 Cloud Run，等流量與平台複雜度明確成長後再評估 GKE。

## 7. 可靠性與風險對策

- 風險: 流量尖峰導致 DB 連線耗盡  
  - 對策: 連線池上限 + Cloud Run max instances + 壓測校準。
- 風險: 不良部署造成錯誤率上升  
  - 對策: canary + 自動化回滾標準。
- 風險: 單區域災害  
  - 對策: 備援區部署方案與備份還原演練（RTO/RPO 明確化）。

## 8. 面試可補充的進階方向

- 認證機制升級：從固定 token 演進到短效 JWT + refresh token。
- 審計需求：導入 Audit Log（誰在何時做了刪除/轉移）。
- 多租戶隔離：DB schema 隔離或 row-level security。
