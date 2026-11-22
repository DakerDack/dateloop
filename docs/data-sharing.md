# 组内数据共享与平台 ID 约定

> 状态：v1（2026-11-18，C）
> 适用范围：A→B 的 64 张联调包、A 的正式 V0 发布包、C 的 manifest/对象校验。
> 原则：**联调包不等于正式数据**；原始图片不进入 Git 历史；仓库转公开前必须清空所有数据 release。

## 1. 64 张联调 ZIP（B 的 loader smoke）

- 文件：`dateloop_batch64_loader_smoke.zip`
- SHA-256：`5738c8e0e2e472365bc6755f4a918ae04223c08aad437be024367b44e2fb8cbd`
- 位置：私有仓库 Release `data-batch64-smoke-20261118`（pre-release）
- 访问：仅仓库协作者；无需额外凭据，不要在 Issue/PR 中粘贴 token。

### A 上传

网页：打开 Release 页面 → Edit → 拖入 ZIP → Update release。

API（A 用自己的 token，只在本地使用）：

```bash
curl -X POST \
  -H "Authorization: Bearer $GITHUB_TOKEN" \
  -H "Content-Type: application/zip" \
  --data-binary @dateloop_batch64_loader_smoke.zip \
  "https://uploads.github.com/repos/DakerDack/dateloop/releases/449684357/assets?name=dateloop_batch64_loader_smoke.zip"
```

上传后在 Release 页面确认 asset 名称与大小；**不要再提交到 Git 分支**。

### B 下载与校验

网页下载，或本地 API：

```bash
curl -L \
  -H "Authorization: Bearer $GITHUB_TOKEN" \
  -H "Accept: application/octet-stream" \
  -o dateloop_batch64_loader_smoke.zip \
  "https://api.github.com/repos/DakerDack/dateloop/releases/assets/<ASSET_ID>"
sha256sum dateloop_batch64_loader_smoke.zip
```

期望哈希等于上面的 SHA-256。B 只需验证图片/YOLO/OCR 实际加载与适配路径；**不得**把结果写成正式 V0 指标或数据就绪。

## 2. 平台 ID 交接（review_id → sample_id）

平台当前没有预分配的样本 ID 表；线上上传样本在推理时生成 `smp_`，离线数据集样本不走该路径。正式约定：

1. **由 A 在首次正式发布时一次性生成**平台 ID，C 不预分配、不改写。
2. 格式必须满足契约：`smp_` / `ann_` + 26 位 Crockford Base32（ULID）。`review_id` 保留为追溯列，**不能直接作为** `sample_id`。
3. CSV 列：`review_id,sample_id,annotation_id,annotator_id,source`，覆盖全部入选样本；同一 `review_id` 在所有版本中复用同一 ID，永不复用/重排。
4. A 将 `platform_ids.csv` 随发布包放在对象前缀下，并在 `upload_inventory.json` 中登记其 SHA-256。
5. C 在冻结时校验：格式、唯一性、覆盖全部 manifest 行、跨版本稳定性；把 CSV 的 SHA-256 记入冻结记录。C 不另建平台 ID 表。
6. 64 张联调包不需要平台 ID，继续用 `review_id`。

## 3. 正式对象前缀

- Bucket：`dateloop-data`（与开发用 `dateloop` 分离）
- 前缀：`datasets/<dataset_id>`（`dataset_id` 为 `ds_` + 26 位 Crockford **由 A 在首次正式发布时生成并冻结**；C 只校验格式、唯一性与 prefix 一致性，不预分配）
- 2026-11-21 协作决议：A 是正式 `dataset_id` 的唯一生成/冻结责任人，`smp_`/`ann_` ID 同样由 A 生成并登记；C 维护 schema 与发布校验器。此前 C 给出的候选 `ds_C4E550DD3ED74A0299B303D98E` **不用于正式发布**（当时正式对象为 0/5523，无迁移），保留为协作记录。
- A 生成新 ID 后，将 `dataset_id` 与 `dataset_alias=dateloop-v0-formal-20261121` 一并写入发布配置；正式前缀为 `s3://dateloop-data/datasets/<dataset_id>/`。
- 示例：
  - `s3://dateloop-data/datasets/ds_01J.../manifest.json`
  - `s3://dateloop-data/datasets/ds_01J.../annotations/ann_01J....json`
  - `s3://dateloop-data/datasets/ds_01J.../yolo/...`
  - `s3://dateloop-data/datasets/ds_01J.../ocr/...`
- A 的 `s3_prefix` 填 `s3://dateloop-data/datasets/<dataset_id>`；`verify_published_dataset.py` 要求 manifest URI 的末段等于 `dataset_id`。
- 上传前可在本地校验 manifest 与标注核心字段哈希（不需要 MinIO）：

```bash
python scripts/validate_manifest.py PATH_TO/publication/manifest.json \
  --annotations-dir PATH_TO/publication/annotations \
  --locked-test-list PATH_TO/publication/locked_test_list.json --locked-test-strict
```

- **共享 MinIO 已部署在 ECS，公网只提供 HTTPS（443）**：
  - Nginx 终止 TLS（Let's Encrypt 可信证书，域名由 `sslip.io` 解析到服务器），反向代理到 `127.0.0.1:9000`；
  - MinIO 仅绑定 `127.0.0.1:9000`，公网 9000 不再可达；证书由 certbot 自动续期；
  - bucket：`dateloop-data`；
  - `dateloop-a`：`readwrite`，供 A 上传；
  - `dateloop-b`：`readonly`，供 B 下载/校验。
- 公网 HTTPS 实测：健康检查 200；A 上传/读取成功；B 读取成功，写入与删除均返回 `AccessDenied`。
- B 的只读测试对象：`s3://dateloop-data/_smoke/readonly-check.txt`，内容 SHA-256 为 `f915fdf3b2cbe59f976fc8a11e6230fb1975760f4632ea5199af32ebec397f9b`。
- 客户端配置：`MINIO_SECURE=true`（或 Python `Minio(..., secure=True)`）；endpoint 不带端口。
- **endpoint、access key、secret key 只通过私密渠道发送**（C 本地凭据文件分别给 A、B），不写进 GitHub/Issue/PR。
- 项目结束后撤销账号、删除 bucket 与证书/容器，并关闭 443（见第 6 节）。

## 4. label_config_version

- 平台规范版本：`ls-date-v1`
- 对应控件：`image` + `label`，唯一框标签 `date_region`，YOLO 类别 `0`；A 本机 Label Studio 项目 ID `1` 是这个版本的开发实例，**项目 ID 不进入版本号**。
- 发布配置和 `annotation_sha256` 的 canonical JSON 均写 `ls-date-v1`。
- 任何控件/标签语义变化必须升级为 `ls-date-v2` 并重新导出；不得在同一版本号下改变语义。

## 5. 公开仓库前的强制清理

Release 中的原始图片资产只允许存在于仓库私有期间。仓库转公开前，C 必须：

1. 删除 release `data-batch64-smoke-20261118` 及其 tag；
2. 用 API 确认没有残留 asset：

```bash
curl -sS -H "Authorization: Bearer $GITHUB_TOKEN" \
  "https://api.github.com/repos/DakerDack/dateloop/releases?per_page=100" \
  | grep -c "data-batch64-smoke-20261118"   # 必须为 0
git ls-remote --tags origin | grep data-batch64-smoke-20261118 || echo "tag removed"
```

3. 再执行一次第 5 节敏感信息检查（`.env`、token、权重、原始数据、release asset）。

## 6. 项目结束后的 MinIO 清理

1. 撤销 `dateloop-a`、`dateloop-b`（`mc admin user disable/remove`）；
2. 删除 `dateloop-data` bucket 中的数据集对象；
3. 停止并删除 `dateloop-minio` 容器、`/opt/dateloop-minio`、Nginx 站点与 Let's Encrypt 证书；
4. 关闭云防火墙的 `9000/TCP`（如仍保留）与 `443/TCP`；
5. 删除 C 本地的 A/B 凭据文件。
