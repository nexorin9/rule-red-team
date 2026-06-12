# RuleRedTeam · Clinical Rule Adversarial Red Team Tool

## Overview

RuleRedTeam is an adversarial red team tool designed for **IT Departments** and **Quality Control / Medical Affairs Departments**. It uses LLMs to automatically generate adversarial cases and replay them against the rule engine, proactively detecting gaps where "rules claim coverage but clinical practice harbors actual risks," outputting quantifiable vulnerability reports to help rule maintenance engineers quickly identify rule gaps and reinforce the system.

## Target Roles

- **IT Department**: Rule configuration / maintenance engineers responsible for authoring, updating, and maintaining clinical rules
- **Quality Control / Medical Affairs Department**: Rule compliance reviewers responsible for periodically auditing rule effectiveness

## Trigger Scenarios

1. Upload a rule set (`.txt` / `.yaml` / `.sql`) to the `rules/` directory
2. Configure adversarial strategies and model parameters in `config.yaml`
3. Run the tool: `python -m rulredteam run --rules ./rules --output ./reports`
4. System automatically generates adversarial cases → replays rule engine → outputs vulnerability report (JSON + HTML)
5. Human reviews the report and reinforces rules, closing the loop

## Tech Stack

- **Python 3.11+**: Core logic (casegen, engine, report)
- **FastAPI**: REST API (`/run`, `/reports`, `/health`, `/metrics`)
- **Vite + React SPA**: Frontend interactive UI
- **OpenAI API**: LLM-powered adversarial case generation
- **SQLite**: Case caching and deduplication
- **Docker / docker-compose**: Containerized deployment

## Directory Structure

```
rule-red-team/
├── src/
│   ├── casegen/          # Adversarial case generation engine
│   │   ├── parser.py         # Rule parser (.txt/.yaml/.sql)
│   │   ├── executor.py       # Rule execution replay engine
│   │   ├── evaluator.py      # Block/suspicious/pass evaluator
│   │   ├── sandbox.py        # Sandbox isolation mode
│   │   ├── versioning.py     # Rule version tracking
│   │   ├── conflict_detector.py  # Rule conflict detection
│   │   ├── prompts.py        # LLM prompt templates
│   │   ├── filter.py         # Contraindication filter rules
│   │   ├── scorer.py         # Case suspiciousness scoring
│   │   ├── cache.py          # Case caching and deduplication
│   │   ├── generator.py      # Case generator main function
│   │   └── strategies/      # Adversarial strategies
│   │       ├── medication.py     # Medication combination generation
│   │       ├── vitals.py         # Vital sign extreme value generation
│   │       ├── diagnostic.py     # Diagnostic conflict generation
│   │       └── multi_condition.py # Multi-condition combination generation
│   ├── engine/           # Rule engine core
│   ├── report/           # Report generation module
│   │   ├── aggregator.py     # Statistics aggregator
│   │   ├── json_exporter.py  # JSON export
│   │   ├── html_writer.py    # HTML rendering (with ECharts)
│   │   └── summary.py        # Report summary
│   ├── api/              # FastAPI interface layer
│   │   ├── models.py         # Pydantic models
│   │   ├── routes.py         # Route definitions
│   │   ├── websocket.py      # WebSocket real-time push
│   │   ├── metrics.py        # Prometheus metrics
│   │   └── main.py           # Application entry
│   └── web/              # React SPA frontend
│       ├── components/       # Frontend components
│       ├── App.tsx           # Main application
│       └── vite.config.ts    # Vite configuration
├── tests/                # Test suite
├── rules/                # Rule sets (user-uploaded)
├── sample_data/         # Synthetic patient data (≥500 records)
├── reports/              # Output reports (runtime-generated)
├── config.yaml          # Configuration file
├── .env.example         # Environment variable example
├── Dockerfile
├── docker-compose.yml
└── README.md
```

## Key Differentiators

- **Real LLM Generation Strategy**: Not pure random combinations — the LLM understands rule semantics and proactively constructs edge cases where "rules claim coverage but clinical practice harbors actual risks"
- **Baseline Comparison**: Built-in pure-random baseline generator enables quantifiable comparison of block-rate coverage between LLM strategy vs. random strategy, outputting benchmark JSON
- **Sandbox Isolation**: Resource limits (max cases, execution time, memory) prevent adversarial generation from exhausting the system
- **Rule Version Tracking**: Each run records SHA256 hash of rule content, supporting historical version comparison

## MVP Acceptance Story

> The IT Department runs RuleRedTeam against the "Glucocorticoid Combination Rule," and among 50 adversarial cases, "Dexamethasone + Aspirin combination" is missed by the engine. The system flags it as "high-risk missed block" and recommends adding a rule.

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+
- Docker & docker-compose (optional)

### Installation

```bash
# Clone the project
git clone <repo_url>
cd rule-red-team

# Install Python dependencies
pip install -r requirements.txt

# Install frontend dependencies
cd src/web
npm install
cd ../..

# Configure environment variables
cp .env.example .env
# Edit .env and fill in OPENAI_API_KEY
```

### Usage

```bash
# Run via CLI
python -m rulredteam run --rules ./rules --output ./reports --config ./config.yaml

# Or via API service
python -m rulredteam serve
# Visit http://127.0.0.1:8000 for the Web UI
```

### Configuration

RuleRedTeam supports three-tier configuration: default `config.yaml` → environment-specific config → `.env` environment variable override.

#### 1. config.yaml (Base Configuration)

```yaml
# LLM model configuration
llm:
  model_name: "gpt-4o"        # Model name
  temperature: 0.8            # Generation temperature (0-1)
  max_tokens: 2048            # Max tokens
  api_base: "https://api.openai.com/v1"  # API address

# casegen generation configuration
casegen:
  min_cases: 30               # Minimum generated count
  max_cases: 100              # Maximum generated count
  strategies:                 # Strategy weights
    medication: 0.35
    vitals: 0.20
    diagnostic: 0.20
    multi_condition: 0.25
  sandbox:                    # Sandbox resource limits
    max_execution_time: 30   # Single case timeout (seconds)
    memory_limit_mb: 512      # Memory limit (MB)
    max_loop_count: 1000      # Max loop count

# Contraindication rules
filter:
  contraindications_path: "src/casegen/contraindications.json"
  strictness: "medium"       # low / medium / high

# Report output
report:
  output_dir: "reports"
  html_template: "src/report/templates/report.html"
  include_charts: true

# Cache
cache:
  enabled: true
  db_path: "case_cache.db"

# API service
api:
  host: "0.0.0.0"
  port: 8000
  api_key_required: false
```

#### 2. Environment-Specific Configuration

Supports `config.dev.yaml` (development), `config.test.yaml` (testing), `config.prod.yaml` (production), automatically loaded based on the `RULEREDTEAM_ENV` environment variable. Configuration keys at the same level as the environment variable name override `config.yaml`.

#### 3. Environment Variable Override

Setting the following variables in `.env` overrides `config.yaml`:

| Environment Variable | Override Path | Description |
|---|---|---|
| `RULEREDTEAM_ENV` | — | Which environment config to load (dev/test/prod) |
| `RULEREDTEAM_MODEL_NAME` | `llm.model_name` | Model name |
| `RULEREDTEAM_TEMPERATURE` | `llm.temperature` | Generation temperature |
| `RULEREDTEAM_MAX_TOKENS` | `llm.max_tokens` | Max tokens |
| `RULEREDTEAM_API_BASE` | `llm.api_base` | API address |
| `RULEREDTEAM_OPENAI_API_KEY` | `llm.api_key` | API Key |
| `RULEREDTEAM_MIN_CASES` | `casegen.min_cases` | Minimum generated count |
| `RULEREDTEAM_MAX_CASES` | `casegen.max_cases` | Maximum generated count |
| `RULEREDTEAM_OUTPUT_DIR` | `report.output_dir` | Report output directory |
| `RULEREDTEAM_API_PORT` | `api.port` | API port |
| `RULEREDTEAM_API_KEY_REQUIRED` | `api.api_key_required` | Whether API Key is required |
| `RULEREDTEAM_CONTRAINDICATIONS_PATH` | `filter.contraindications_path` | Contraindication library path |
| `RULEREDTEAM_FILTER_STRICTNESS` | `filter.strictness` | Filter strictness |
| `RULEREDTEAM_CACHE_ENABLED` | `cache.enabled` | Whether cache is enabled |
| `RULEREDTEAM_CACHE_DB_PATH` | `cache.db_path` | Cache database path |

Example `.env`:

```bash
RULEREDTEAM_ENV=prod
RULEREDTEAM_MODEL_NAME=gpt-4o
RULEREDTEAM_TEMPERATURE=0.7
RULEREDTEAM_MIN_CASES=50
RULEREDTEAM_MAX_CASES=200
RULEREDTEAM_OPENAI_API_KEY=sk-your-key-here
```

### Acceptance

#### Acceptance Checklist

- [ ] `curl http://127.0.0.1:8000/health` returns `{"status":"ok"}`
- [ ] `curl http://127.0.0.1:8000/docs` returns OpenAPI Swagger UI HTML
- [ ] `curl http://127.0.0.1:8000/openapi.json` returns a valid JSON Schema
- [ ] `curl http://127.0.0.1:8000/metrics` returns Prometheus-formatted metrics
- [ ] `python -m rulredteam run --rules ./rules --output ./reports --max-cases 50` generates ≥30 adversarial cases within 3 minutes
- [ ] `<run_id>.json` and `<run_id>.html` report files are generated in `reports/`
- [ ] HTML report contains block-rate statistics (pass/block/suspicious three-color bars) and high-risk case list
- [ ] `pytest tests/ -v` all tests pass

#### MVP Complete Acceptance Path

```bash
# 1. Start API service (background)
python -m rulredteam serve &
sleep 3

# 2. Verify service is ready
curl http://127.0.0.1:8000/health

# 3. Trigger red team run
curl -X POST http://127.0.0.1:8000/api/v1/run \
  -H "Content-Type: application/json" \
  -d '{"rules_dir":"rules","max_cases":50,"strategy":"all"}'

# 4. View report list
curl "http://127.0.0.1:8000/api/v1/reports?limit=5"

# 5. Get detailed report (replace <run_id>)
curl http://127.0.0.1:8000/api/v1/reports/<run_id>

# 6. Confirm HTML report exists
ls reports/*.html

# 7. Stop service
kill %1
```

## License

MIT License

---

## Support the Author

If you find this project helpful, feel free to buy me a coffee! ☕

![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| Chain | Address |
|-------|---------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |
