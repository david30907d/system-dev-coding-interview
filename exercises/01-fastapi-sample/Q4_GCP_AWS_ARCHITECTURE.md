# FastAPI ToDo API クラウドアーキテクチャ設計  
（GCP / AWS 対等構成）

---

# 1. 目的と非目的

## 1.1 目的
- 中小規模〜中高トラフィックに対応可能な API サービスを提供し、水平スケーリングを実現する。
- 単一障害点（SPOF）を低減し、可観測性およびロールバック可能なデプロイを実現する。
- コスト効率と運用の容易性を両立する。

## 1.2 非目的
- 本段階ではマルチリージョン Active-Active DB 書き込みは設計対象外とする。
- 本段階ではイベント駆動型への全面的な再設計（例：完全な CQRS）は行わない。

---

# 2. 全体構成

本設計では以下の 2 パターンを提示する：

- **GCP Serverless 構成**
- **AWS コンテナ構成**

最後にサービス対応表を示す。

---

# 3. GCP 版アーキテクチャ

---

## 3.1 コアコンポーネント

- Compute: `Cloud Run`
- Database: `Cloud SQL for PostgreSQL`
- Network Security: `Serverless VPC Access` + Private IP
- シークレット管理: `Secret Manager`
- Edge / Security: `Cloud Load Balancing` + `Cloud Armor`
- Observability: `Cloud Logging` / `Cloud Monitoring` / `Cloud Trace`
- CI/CD: `Cloud Build` + `Artifact Registry`

---

## 3.2 リクエストフロー

1. Client → Global HTTP(S) Load Balancer  
2. `Cloud Armor` による WAF/IP 制御  
3. `Cloud Run` に転送  
4. VPC Connector 経由で `Cloud SQL` に接続  
5. SQL 実行後 JSON を返却  
6. logs / metrics / traces を GCP 監視基盤へ送信  

---

## 3.3 アプリケーション層（Cloud Run）

### 利点
- サーバーレスで運用負荷が低い
- 自動スケーリング
- FastAPI コンテナとの親和性が高い

### 推奨設定
- `min instances`: 1  
- `max instances`: 負荷試験に基づき設定（例：20〜）  
- `concurrency`: 20〜80  
- Health Check: `/health-check`

---

## 3.4 データ層（Cloud SQL）

- 本番環境では SQLite は非推奨
- PostgreSQL を採用

### 推奨事項
- 自動バックアップ + PITR 有効化
- Regional（高可用）構成
- コネクションプール制御

---

## 3.5 ネットワークとセキュリティ

- Cloud Run は LB 経由のみアクセス許可
- Cloud SQL は Private IP のみ使用
- IAM 最小権限原則
  - Cloud Run SA → Secret Accessor
  - Cloud Run SA → Cloud SQL 接続権限
- 機密情報は Secret Manager に保存

---

## 3.6 可観測性

### Logging
- 構造化 JSON ログ
- フィールド: `request_id` / `status_code` / `latency`

### Metrics
- P95 / P99 レイテンシ
- 5xx 比率
- CPU / メモリ
- DB 接続数

### Alert
- 5xx が 5 分間継続で通知
- DB CPU / 接続数 高水位通知

---

## 3.7 CI/CD（GCP）

1. `main` ブランチへ push  
2. `Cloud Build`
   - 単体/統合テスト
   - 静的解析（ruff / mypy）
   - コンテナビルド
3. `Artifact Registry` へ push  
4. Cloud Run 新 revision デプロイ  
5. 5% カナリアリリース  
6. 問題なければ全量切替  
7. 異常時ロールバック  

---

## 3.8 スケーリング戦略（GCP）

### アプリ層
- Cloud Run 自動スケール
- Read-heavy の場合 `Memorystore (Redis)` 導入

### データ層
- ホットパスのインデックス最適化
- パーティションテーブル
- 読み書き分離

---

## 3.9 信頼性とリスク対策

- DB 接続枯渇  
  → コネクション上限 + max instances 制御  

- デプロイ不具合  
  → カナリア + ロールバック  

- 単一リージョン障害  
  → バックアップ復旧訓練（RTO / RPO 明確化）

---

# 4. AWS 版アーキテクチャ

---

## 4.1 コアコンポーネント

- Edge: `Route 53` + `CloudFront` + `AWS WAF`
- Load Balancing: `Application Load Balancer (ALB)`
- Compute: `Amazon ECS on Fargate`
- Database: `Amazon RDS for PostgreSQL`
- シークレット管理: `AWS Secrets Manager`
- Network: `VPC`（Private Subnet）+ `Security Group`
- Observability: `CloudWatch Logs` / `CloudWatch Metrics` / `AWS X-Ray`
- CI/CD: `CodePipeline` + `CodeBuild` + `Amazon ECR` + `CodeDeploy`

---

## 4.2 リクエストフロー

1. Client → `CloudFront`
2. `AWS WAF` による検査
3. `ALB` に転送
4. Private Subnet の `ECS/Fargate` へルーティング
5. `Secrets Manager` から設定取得 → `RDS` 接続
6. logs / metrics / traces を CloudWatch / X-Ray へ送信

---

## 4.3 アプリ層（ECS on Fargate）

### 利点
- EC2 管理不要
- Auto Scaling 対応
- コンテナ制御の柔軟性

### 推奨設定
- 最小 task: 1〜2
- 最大 task: 負荷試験結果に応じて
- Health Check: `/health-check`

---

## 4.4 データ層（RDS）

- 本番では SQLite 非推奨
- Multi-AZ 構成推奨

### 推奨事項
- 自動バックアップ + PITR
- Multi-AZ
- コネクション制御

---

## 4.5 ネットワークとセキュリティ

- ECS / RDS は Private Subnet
- RDS は Public IP 無効
- Security Group で 5432 制限
- IAM 最小権限

---

## 4.6 可観測性（AWS）

### Logging
- 構造化 JSON ログ

### Metrics
- P95 / P99
- 5xx 比率
- CPU / メモリ
- RDS 接続 / Slow Query

### Alert
- 5xx / レイテンシ / RDS 高水位通知

---

## 4.7 CI/CD（AWS）

1. `main` push
2. `CodePipeline` → `CodeBuild`
3. `Amazon ECR` push
4. `CodeDeploy`（Rolling / Blue-Green）
5. 小規模トラフィック検証
6. 全量切替
7. 異常時ロールバック

---

# 5. GCP / AWS サービス対応表

| 機能 | GCP | AWS |
|------|------|------|
| DNS / Edge | Cloud Load Balancing + Cloud Armor | Route 53 + CloudFront + AWS WAF |
| Compute | Cloud Run | ECS on Fargate |
| RDB | Cloud SQL | RDS |
| Secret 管理 | Secret Manager | Secrets Manager |
| Observability | Cloud Logging / Monitoring / Trace | CloudWatch / X-Ray |
| Container Registry | Artifact Registry | Amazon ECR |
| CI/CD | Cloud Build | CodePipeline + CodeBuild + CodeDeploy |