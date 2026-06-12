# RuleRedTeam · 临床规则对抗性红队工具

## 产品介绍

RuleRedTeam 是一款面向**信息科**与**质控/医务科**的临床规则对抗性红队工具。通过 LLM 自动生成对抗 Case 并回放规则引擎，主动探测「规则声明未覆盖但临床实际存在风险」的漏洞，输出可量化的漏洞报告，帮助规则维护工程师快速发现规则缺口并加固系统。

## 目标岗位

- **信息科**：规则配置/维护工程师，负责临床规则的编写、更新与维护
- **质控/医务科**：规则合规性抽检人员，负责定期审查规则有效性

## 触发场景

1. 上传规则集（`.txt` / `.yaml` / `.sql`）至 `rules/` 目录
2. 配置 `config.yaml` 中的对抗策略与模型参数
3. 运行工具：`python -m rulredteam run --rules ./rules --output ./reports`
4. 系统自动生成对抗 Case → 回放规则引擎 → 输出漏洞报告（JSON + HTML）
5. 人工根据报告加固规则，形成闭环

## 技术栈

- **Python 3.11+**：核心逻辑（casegen、engine、report）
- **FastAPI**：REST API 服务（`/run`、`/reports`、`/health`、`/metrics`）
- **Vite + React SPA**：前端交互界面
- **OpenAI API**：LLM 对抗 Case 生成
- **SQLite**：Case 缓存与去重
- **Docker / docker-compose**：容器化部署

## 目录结构

```
rule-red-team/
├── src/
│   ├── casegen/          # 对抗 Case 生成引擎
│   │   ├── parser.py         # 规则解析器（.txt/.yaml/.sql）
│   │   ├── executor.py       # 规则执行回放引擎
│   │   ├── evaluator.py      # 拦截/可疑/通过 评估器
│   │   ├── sandbox.py        # 沙盒隔离模式
│   │   ├── versioning.py     # 规则版本追踪
│   │   ├── conflict_detector.py  # 规则冲突检测
│   │   ├── prompts.py        # LLM 提示词模板
│   │   ├── filter.py         # 禁忌过滤规则库
│   │   ├── scorer.py         # Case 可疑度评分
│   │   ├── cache.py          # Case 缓存与去重
│   │   ├── generator.py      # Case 生成器主函数
│   │   └── strategies/      # 各类对抗策略
│   │       ├── medication.py     # 用药组合生成
│   │       ├── vitals.py         # 体征极端值生成
│   │       ├── diagnostic.py     # 诊断冲突生成
│   │       └── multi_condition.py # 多条件组合生成
│   ├── engine/           # 规则引擎核心
│   ├── report/           # 报告生成模块
│   │   ├── aggregator.py     # 统计聚合器
│   │   ├── json_exporter.py  # JSON 导出
│   │   ├── html_writer.py    # HTML 渲染（含 ECharts）
│   │   └── summary.py        # 报告摘要
│   ├── api/              # FastAPI 接口层
│   │   ├── models.py         # Pydantic 模型
│   │   ├── routes.py         # 路由定义
│   │   ├── websocket.py      # WebSocket 实时推送
│   │   ├── metrics.py        # Prometheus 指标
│   │   └── main.py           # 应用入口
│   └── web/              # React SPA 前端
│       ├── components/       # 前端组件
│       ├── App.tsx           # 主应用
│       └── vite.config.ts    # Vite 配置
├── tests/                # 测试套件
├── rules/                # 规则集（用户上传）
├── sample_data/         # 仿真患者数据（≥500条）
├── reports/              # 输出报告（运行时生成）
├── config.yaml          # 配置文件
├── .env.example         # 环境变量示例
├── Dockerfile
├── docker-compose.yml
└── README.md
```

## 核心差异化

- **真实 LLM 生成策略**：不是纯随机组合，而是 LLM 理解规则语义后主动构造「规则声明未覆盖但临床实际存在风险」的边界 Case
- **baseline 对比**：内置纯随机 baseline 生成器，可量化 LLM 策略 vs 随机策略的拦截覆盖率差异，输出 benchmark JSON
- **沙盒隔离**：资源限制（最大 Case 数、执行时长、内存）防止对抗生成耗尽系统
- **规则版本追踪**：每次运行记录规则内容 SHA256 哈希，支持历史版本回溯对比

## MVP 验收故事

> 信息科对「糖皮质激素联用规则」运行 RuleRedTeam，50 条对抗 Case 中「地塞米松+阿司匹林联用」被漏拦截，系统标记为「高风险漏拦截」并建议加规则。

## 快速开始

### 前置依赖

- Python 3.11+
- Node.js 18+
- Docker & docker-compose（可选）

### 安装

```bash
# 克隆项目
git clone <repo_url>
cd rule-red-team

# 安装 Python 依赖
pip install -r requirements.txt

# 安装前端依赖
cd src/web
npm install
cd ../..

# 配置环境变量
cp .env.example .env
# 编辑 .env，填入 OPENAI_API_KEY
```

### 使用

```bash
# 通过 CLI 运行
python -m rulredteam run --rules ./rules --output ./reports --config ./config.yaml

# 或通过 API 服务
python -m rulredteam serve
# 访问 http://127.0.0.1:8000 查看 Web UI
```

### 配置

RuleRedTeam 支持三级配置：默认 `config.yaml` → 环境专属配置 → `.env` 环境变量覆盖。

#### 1. config.yaml（基础配置）

```yaml
# llm 模型配置
llm:
  model_name: "gpt-4o"        # 模型名称
  temperature: 0.8            # 生成温度（0-1）
  max_tokens: 2048            # 最大 token 数
  api_base: "https://api.openai.com/v1"  # API 地址

# casegen 生成配置
casegen:
  min_cases: 30               # 最小生成数量
  max_cases: 100              # 最大生成数量
  strategies:                 # 策略权重
    medication: 0.35
    vitals: 0.20
    diagnostic: 0.20
    multi_condition: 0.25
  sandbox:                    # 沙盒资源限制
    max_execution_time: 30    # 单 case 超时（秒）
    memory_limit_mb: 512      # 内存上限（MB）
    max_loop_count: 1000     # 最大循环次数

# 禁忌规则库
filter:
  contraindications_path: "src/casegen/contraindications.json"
  strictness: "medium"       # low / medium / high

# 报告输出
report:
  output_dir: "reports"
  html_template: "src/report/templates/report.html"
  include_charts: true

# 缓存
cache:
  enabled: true
  db_path: "case_cache.db"

# API 服务
api:
  host: "0.0.0.0"
  port: 8000
  api_key_required: false
```

#### 2. 环境专属配置

支持 `config.dev.yaml`（开发）、`config.test.yaml`（测试）、`config.prod.yaml`（生产），自动按 `RULEREDTEAM_ENV` 环境变量加载，与环境变量名同级的配置项会覆盖 `config.yaml`。

#### 3. 环境变量覆盖

`.env` 文件中设置以下变量会覆盖 `config.yaml`：

| 环境变量 | 覆盖路径 | 说明 |
|----------|----------|------|
| `RULEREDTEAM_ENV` | — | 加载哪个环境配置（dev/test/prod） |
| `RULEREDTEAM_MODEL_NAME` | `llm.model_name` | 模型名称 |
| `RULEREDTEAM_TEMPERATURE` | `llm.temperature` | 生成温度 |
| `RULEREDTEAM_MAX_TOKENS` | `llm.max_tokens` | 最大 token |
| `RULEREDTEAM_API_BASE` | `llm.api_base` | API 地址 |
| `RULEREDTEAM_OPENAI_API_KEY` | `llm.api_key` | API Key |
| `RULEREDTEAM_MIN_CASES` | `casegen.min_cases` | 最小生成数量 |
| `RULEREDTEAM_MAX_CASES` | `casegen.max_cases` | 最大生成数量 |
| `RULEREDTEAM_OUTPUT_DIR` | `report.output_dir` | 报告输出目录 |
| `RULEREDTEAM_API_PORT` | `api.port` | API 端口 |
| `RULEREDTEAM_API_KEY_REQUIRED` | `api.api_key_required` | 是否需要 API Key |
| `RULEREDTEAM_CONTRAINDICATIONS_PATH` | `filter.contraindications_path` | 禁忌库路径 |
| `RULEREDTEAM_FILTER_STRICTNESS` | `filter.strictness` | 过滤严格度 |
| `RULEREDTEAM_CACHE_ENABLED` | `cache.enabled` | 是否启用缓存 |
| `RULEREDTEAM_CACHE_DB_PATH` | `cache.db_path` | 缓存数据库路径 |

示例 `.env`：

```bash
RULEREDTEAM_ENV=prod
RULEREDTEAM_MODEL_NAME=gpt-4o
RULEREDTEAM_TEMPERATURE=0.7
RULEREDTEAM_MIN_CASES=50
RULEREDTEAM_MAX_CASES=200
RULEREDTEAM_OPENAI_API_KEY=sk-your-key-here
```

### 验收

#### 验收检查清单

- [ ] `curl http://127.0.0.1:8000/health` 返回 `{"status":"ok"}`
- [ ] `curl http://127.0.0.1:8000/docs` 返回 OpenAPI Swagger UI HTML
- [ ] `curl http://127.0.0.1:8000/openapi.json` 返回有效 JSON Schema
- [ ] `curl http://127.0.0.1:8000/metrics` 返回 Prometheus 格式指标
- [ ] `python -m rulredteam run --rules ./rules --output ./reports --max-cases 50` 在 3 分钟内生成 ≥30 条对抗 case
- [ ] `reports/` 目录下生成 `<run_id>.json` 和 `<run_id>.html` 报告文件
- [ ] HTML 报告含拦截率统计（pass/block/suspicious 三色柱）与高风险 case 列表
- [ ] `pytest tests/ -v` 全部通过

#### MVP 完整验收路径

```bash
# 1. 启动 API 服务（后台）
python -m rulredteam serve &
sleep 3

# 2. 验证服务就绪
curl http://127.0.0.1:8000/health

# 3. 触发红队运行
curl -X POST http://127.0.0.1:8000/api/v1/run \
  -H "Content-Type: application/json" \
  -d '{"rules_dir":"rules","max_cases":50,"strategy":"all"}'

# 4. 查看报告列表
curl "http://127.0.0.1:8000/api/v1/reports?limit=5"

# 5. 获取详细报告（替换 <run_id>）
curl http://127.0.0.1:8000/api/v1/reports/<run_id>

# 6. 确认 HTML 报告存在
ls reports/*.html

# 7. 停止服务
kill %1
```

## 许可证

MIT License

---

## 支持作者

如果您觉得这个项目对您有帮助，欢迎打赏支持！
Wechat:gdgdmp
![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| 币种 | 地址 |
|------|------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |