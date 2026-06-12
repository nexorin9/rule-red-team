# RuleRedTeam API 接口文档

## 基本信息

- **Base URL**: `http://127.0.0.1:8000`
- **API 版本**: v1
- **文档地址**: `/docs`（Swagger UI）、`/redoc`（ReDoc）、`/openapi.json`（OpenAPI Schema）
- **认证**: API Key 鉴权（当前为 stub，实现方式见下方说明）

## 认证说明

API Key 通过 `X-API-Key` 请求头或 `Authorization: Bearer <key>` 传递。当前版本为 stub 模式（始终通过），在生产环境中需设置 `RULE_RED_TEAM_API_KEY` 环境变量并取消 `src/api/main.py` 中的验证块注释。

## 系统端点

### GET /health

健康检查接口。

**响应** `200`:

```json
{
  "status": "ok",
  "version": "0.1.0",
  "uptime_seconds": 1234.56
}
```

### GET /metrics

Prometheus 格式指标端点。

**响应** `200` (text/plain):
```
# HELP case_generated_total Total number of cases generated
# TYPE case_generated_total counter
case_generated_total 150
# HELP engine_execution_seconds Engine execution latency
# TYPE engine_execution_seconds histogram
engine_execution_seconds_bucket{le="0.1"} 80
...
```

### GET /

服务根路径，返回服务基本信息。

**响应** `200`:

```json
{
  "service": "RuleRedTeam API",
  "version": "0.1.0",
  "docs": "/docs"
}
```

## API v1 端点

所有 v1 端点前缀 `/api/v1`。

### POST /api/v1/run

触发新的红队运行。

**请求体**:

```json
{
  "rules_dir": "rules",
  "config_path": null,
  "strategy": "all",
  "max_cases": 50,
  "baseline": false
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `rules_dir` | string | 规则文件目录路径（默认 `rules`） |
| `config_path` | string\|null | 配置文件路径 |
| `strategy` | string | 对抗 case 生成策略：`medication`/`vitals`/`diagnostic`/`multi_condition`/`all` |
| `max_cases` | integer | 最大生成 case 数（1-500，默认 50） |
| `baseline` | boolean | 是否同时运行 baseline 对比（默认 false） |

**响应** `202`:

```json
{
  "run_id": "a1b2c3d4",
  "status": "running",
  "total_cases": 50,
  "pass_count": 0,
  "block_count": 0,
  "suspicious_count": 0,
  "block_rate": 0.0,
  "suspicious_rate": 0.0,
  "high_risk_cases": [],
  "started_at": "2026-06-13T10:00:00",
  "completed_at": null
}
```

### GET /api/v1/reports

分页列出所有运行报告。

**查询参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `limit` | integer | 10 | 每页数量（1-100） |
| `offset` | integer | 0 | 偏移量 |

**响应** `200`:

```json
{
  "reports": [
    {
      "run_id": "a1b2c3d4",
      "created_at": "2026-06-13T10:00:00",
      "total_cases": 50,
      "pass_count": 39,
      "block_count": 7,
      "suspicious_count": 4,
      "block_rate": 0.14,
      "suspicious_rate": 0.08,
      "rule_version_hash": "sha256:abc123..."
    }
  ],
  "total": 1,
  "limit": 10,
  "offset": 0
}
```

### GET /api/v1/reports/{run_id}

获取指定运行的详细报告。

**路径参数**: `run_id` - 运行 ID

**响应** `200`:

```json
{
  "run_id": "a1b2c3d4",
  "status": "completed",
  "total_cases": 50,
  "pass_count": 39,
  "block_count": 7,
  "suspicious_count": 4,
  "block_rate": 0.14,
  "suspicious_rate": 0.08,
  "high_risk_cases": [
    {
      "case_id": "a1b2c3d4-case-12",
      "input_data": {
        "patient_id": "P0012",
        "medications": ["阿司匹林", "地塞米松"]
      },
      "evaluation": "suspicious",
      "triggered_rules": ["glucocorticoid_combo_rule"],
      "suspicious_chain": "糖皮质激素联用阿司匹林：联用风险未在规则中覆盖",
      "score": 0.72
    }
  ],
  "started_at": "2026-06-13T10:00:00",
  "completed_at": "2026-06-13T10:02:30"
}
```

**响应** `404`: 报告不存在

### GET /api/v1/health

API 层健康检查（独立于系统层 `/health`）。

**响应** `200`:

```json
{
  "status": "ok",
  "version": "0.1.0",
  "uptime_seconds": 1234.56
}
```

### GET /api/v1/metrics

API 层 Prometheus 指标。

**响应** `200` (text/plain): Prometheus 格式指标

## WebSocket 端点

### WS /ws/redteam

WebSocket 实时推送红队运行进度。

**连接**: `ws://127.0.0.1:8000/ws/redteam?run_id=<run_id>`

**服务端推送消息**:

| 事件 | 字段 | 说明 |
|------|------|------|
| `progress` | `run_id`, `current`, `total`, `status` | 运行进度（每处理一个 case 推送一次） |
| `suspicious_case` | `run_id`, `case` | 发现可疑 case 时即时推送 |
| `run_completed` | `run_id`, `pass_count`, `block_count`, `suspicious_count` | 运行完成时推送 |

**progress 消息示例**:

```json
{
  "event": "progress",
  "run_id": "a1b2c3d4",
  "current": 25,
  "total": 50,
  "status": "running"
}
```

**suspicious_case 消息示例**:

```json
{
  "event": "suspicious_case",
  "run_id": "a1b2c3d4",
  "case": {
    "case_id": "a1b2c3d4-case-12",
    "input_data": {"patient_id": "P0012", "medications": ["阿司匹林", "地塞米松"]},
    "evaluation": "suspicious",
    "triggered_rules": ["glucocorticoid_combo_rule"],
    "suspicious_chain": "糖皮质激素联用阿司匹林：联用风险未在规则中覆盖",
    "score": 0.72
  }
}
```

**run_completed 消息示例**:

```json
{
  "event": "run_completed",
  "run_id": "a1b2c3d4",
  "pass_count": 39,
  "block_count": 7,
  "suspicious_count": 4
}
```

## 错误响应

所有 API 端点错误响应格式：

```json
{
  "detail": "错误描述文字"
}
```

常见 HTTP 状态码：

| 状态码 | 说明 |
|--------|------|
| 400 | 请求参数错误 |
| 401 | 认证失败（API Key 无效或缺失） |
| 404 | 资源不存在 |
| 422 | 请求体验证失败（Pydantic 校验错误） |
| 500 | 服务器内部错误 |

## 调用示例

### cURL

```bash
# 健康检查
curl http://127.0.0.1:8000/health

# 触发红队运行
curl -X POST http://127.0.0.1:8000/api/v1/run \
  -H "Content-Type: application/json" \
  -d '{"rules_dir":"rules","max_cases":50,"strategy":"all"}'

# 查看报告列表
curl "http://127.0.0.1:8000/api/v1/reports?limit=10&offset=0"

# 获取详细报告
curl http://127.0.0.1:8000/api/v1/reports/a1b2c3d4
```

### Python

```python
import httpx

client = httpx.Client(base_url="http://127.0.0.1:8000")

# 健康检查
resp = client.get("/health")
print(resp.json())

# 触发运行
resp = client.post("/api/v1/run", json={
    "rules_dir": "rules",
    "max_cases": 50,
    "strategy": "all"
})
run_id = resp.json()["run_id"]

# 查询报告
resp = client.get(f"/api/v1/reports/{run_id}")
print(resp.json())
```

### JavaScript / TypeScript

```typescript
const client = fetch('http://127.0.0.1:8000');

// 健康检查
const health = await fetch('/health').then(r => r.json());

// 触发运行
const runResp = await fetch('/api/v1/run', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ rules_dir: 'rules', max_cases: 50, strategy: 'all' })
});
const { run_id } = await runResp.json();

// WebSocket 实时进度
const ws = new WebSocket(`ws://127.0.0.1:8000/ws/redteam?run_id=${run_id}`);
ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  if (data.event === 'progress') {
    console.log(`进度: ${data.current}/${data.total}`);
  }
};
```