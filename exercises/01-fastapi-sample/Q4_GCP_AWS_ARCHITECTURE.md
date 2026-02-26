# FastAPI ToDo API 雲端架構設計（GCP / AWS）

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

## 8. 進階方向

- 認證機制升級：從固定 token 演進到短效 JWT + refresh token。
- 審計需求：導入 Audit Log（誰在何時做了刪除/轉移）。
- 多租戶隔離：DB schema 隔離或 row-level security。

## 9. AWS 版本（對等方案）

### 9.1 建議架構總覽（AWS）

### 核心元件
- Edge: `Route 53` + `CloudFront` + `AWS WAF`（含 Shield Standard）
- Load balancing: `Application Load Balancer (ALB)`
- Compute: `Amazon ECS on Fargate`（容器化 FastAPI）
- Database: `Amazon RDS for PostgreSQL`（正式環境建議 Multi-AZ）
- Secret 管理: `AWS Secrets Manager`（必要時搭配 `SSM Parameter Store`）
- Network Security: `VPC` 私有子網 + `Security Group`（DB 不對公網）
- Observability: `CloudWatch Logs`、`CloudWatch Metrics/Alarms`、`AWS X-Ray`
- CI/CD: `CodePipeline` + `CodeBuild` + `Amazon ECR` + `CodeDeploy`（ECS 部署）

### 資料流（請求路徑）
1. Client 請求進入 `CloudFront`。  
2. 經 `AWS WAF` 檢查後轉送到 `ALB`。  
3. `ALB` 轉送到私有子網中的 `ECS/Fargate` 服務。  
4. 應用程式從 `Secrets Manager` 讀取 DB 設定，連線到私有子網的 `RDS PostgreSQL`。  
5. logs/metrics/traces 匯入 CloudWatch / X-Ray 並設定告警。

### 9.2 各層設計與理由（AWS）

### 應用層（ECS on Fargate）
- 優點
  - 不需自行管理 EC2 節點，保留容器編排彈性。
  - 可透過 Service Auto Scaling 依 CPU/Memory/ALB RequestCount 擴縮。
- 設定建議
  - 最小 task 數: 1~2（降低冷啟動與部署風險）
  - 最大 task 數: 依壓測結果調整（例如 20 起）
  - Health check 使用現有 `/health-check`

### 資料層（RDS for PostgreSQL）
- 生產環境不建議 SQLite（單機檔案 DB，不利擴展與 HA）。
- 建議
  - 啟用自動備份與 PITR
  - 正式環境採 Multi-AZ
  - 透過連線池與 autoscaling 上限控制連線數

### 網路與安全
- ECS Task 與 RDS 放在私有子網，RDS 不配置 Public IP。
- Security Group 僅允許來自 App SG 的 5432 連線。
- IAM 最小權限
  - ECS Task Role: 讀取指定 Secrets
  - 部署角色: 僅具備必要 ECR/ECS/CodeDeploy 權限

### 可觀測性與運維
- Logging: 結構化 JSON log（request_id、status_code、latency）
- Metrics: P95/P99 latency、5xx ratio、CPU/Memory、DB 連線與慢查詢
- Alerting: 5xx、延遲、RDS 資源/連線高水位告警

### 9.3 部署流程（AWS CI/CD）

1. 開發者 push 到 `main`。  
2. `CodePipeline` 觸發 `CodeBuild` 執行測試與映像建置。  
3. 映像推送到 `Amazon ECR`。  
4. `CodeDeploy` 對 ECS 進行滾動或藍綠部署。  
5. 先小流量（例如 5%）驗證，再全量切換。  
6. 指標異常時自動/手動回滾到前一版 task definition。

### 9.4 GCP 與 AWS 服務對照

| 能力 | GCP | AWS |
| --- | --- | --- |
| DNS / Edge | Cloud Load Balancing + Cloud Armor | Route 53 + CloudFront + AWS WAF |
| 應用運算 | Cloud Run | ECS on Fargate |
| 關聯式資料庫 | Cloud SQL for PostgreSQL | RDS for PostgreSQL |
| Secret 管理 | Secret Manager | Secrets Manager |
| 可觀測性 | Cloud Logging / Monitoring / Trace | CloudWatch / X-Ray |
| 映像倉庫 | Artifact Registry | Amazon ECR |
| CI/CD | Cloud Build | CodePipeline + CodeBuild + CodeDeploy |
