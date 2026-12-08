# FoundF 中文文档

**基于 Python + DuckDB、强调可审计证据的本地投研框架。**

[English README](README.md) · [可复现 Demo](docs/DEMO.md) · [贡献指南](CONTRIBUTING.md) · [路线图](ROADMAP.md)

> 当前为 pre-1.0 开发快照。合成数据 Demo 与对应测试已经可以运行，但这不等于生产投资流程已经验收。项目尚未发布正式 Release。FoundF 采用 [Apache-2.0](LICENSE) 许可证，详见[许可证](#许可证)与 [NOTICE](NOTICE)。

## 解决什么问题

投研流程经常散落在行情下载、Notebook、回测脚本和人工日报之间：数据来源时间丢失、缺失值被补零、回测意外读到未来数据，最后无法复现。

FoundF 试图在个人电脑或 NAS 上把这条链路变成可检查的合同：

- 用本地 DuckDB 持续保存行情、财务、事件、组合和研究证据；
- 显式记录数据源、历史成分、价格口径、成本、基准和决策时点；
- 缺数据、非有限数值、口径不一致或对账失败时 fail-closed，不猜值、不补零；
- 严格区分研究、模拟账户观察和任何私有生产部署；
- 通过只读 API 与 Dashboard 展示结果，而不是自动代替用户交易。

FoundF 不是投资建议工具。合成指标只是软件测试输出，不是预期收益。

## 已实现的公开能力

| 模块 | 当前能力 |
| --- | --- |
| 数据仓库 | DuckDB Schema、幂等写入、分析视图、Raw 与备份边界 |
| 数据接入 | 公共数据源与需凭据数据源的 Provider 合同和适配器；不附带任何凭据 |
| 因子 | 价值、质量、成长、动量、风险计算；明确标记价格代理口径 |
| Walk-Forward | 历史成分、训练截止日、下一交易日执行、非零成本和基准证据 |
| 组合与风险 | 现金流调整单位净值、回撤、集中度和交易前风险投影 |
| 策略治理 | 候选、冻结和严格证据适配；不会自动修改生产权重 |
| Dashboard | FastAPI 只读接口、组合投影和合成研究控制台 |
| Demo | 确定性合成数据、真实因子计算、真实 Walk-Forward 执行与健康检查 |

“存在模块”不代表投资收益或生产能力已验证。真实限制见下文和 [ROADMAP.md](ROADMAP.md)。

## 快速开始：不需要 API Key

### Linux / macOS

```bash
git clone https://github.com/chengfengxu1994/foundf.git
cd foundf
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m foundf_demo run
python -m foundf_demo health
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

### Windows PowerShell

```powershell
git clone https://github.com/chengfengxu1994/foundf.git
Set-Location foundf
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m foundf_demo run
python -m foundf_demo health
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

浏览器打开 **http://127.0.0.1:8000/demo**。

默认只创建 `data/demo/demo.duckdb`、`data/demo/latest.json` 和 `data/demo/walk_forward_evidence.json`，不会打开 `data/finance.duckdb`。当前 Demo 生成 **7,038 条合成行情**，通过真实的 `quant_strategy.kernel` 和 `backtest_engine.v2` 执行 **7 个样本外窗口**；这些数量只是冒烟验收条件，不是历史市场覆盖声明。

## Docker Compose 一键运行

不需要宿主机 Python，也不需要创建 `.env`：

```bash
docker compose -f docker-compose.yml -f compose.demo.yaml up --build
```

打开 **http://127.0.0.1:8000/demo**。Compose 会先运行 `demo-init`，成功后才启动 `api`；数据放在独立命名卷中，外部采集默认关闭，端口只绑定回环地址。端口占用时可设置 `FOUNDF_API_PORT`。

```bash
docker compose -f docker-compose.yml -f compose.demo.yaml ps
# 停止服务但保留合成数据卷：
docker compose -f docker-compose.yml -f compose.demo.yaml down
```

镜像默认使用官方 PyPI。网络环境需要其他公共包索引时，可在构建阶段显式传入 `--build-arg PIP_INDEX_URL=https://your-index.example/simple`，不依赖任何维护者私有服务器。

## 实际 Dashboard 截图

以下是运行中的 Docker Demo 经 Chromium 实际截取的页面，不是设计稿。所有标的与数值均为合成数据。

![FoundF 合成研究 Dashboard 的真实运行截图](docs/assets/dashboard-demo.png)

## 模块架构

```mermaid
flowchart LR
    A[数据源适配器] --> B[Raw 证据与数据校验]
    B --> C[(DuckDB 数据仓库)]
    S[确定性合成数据生成器] --> D[(隔离的 demo.duckdb)]
    C --> E[因子与组合引擎]
    D --> E
    E --> F[Walk-Forward 引擎]
    E --> G[风险与绩效合同]
    F --> H[策略证据治理]
    G --> I[只读 FastAPI / Dashboard]
    H --> I
    D --> I
    J[私有使用者输入] -. 不进入公开仓库 .-> C
```

主要源码路由：

```text
foundf_db → data_provider → factor_engine / quant_strategy / risk_engine
          → portfolio_manager → portfolio_ai / strategy_manager
```

`backtest_engine/v2` 是严格 Walk-Forward 证据引擎。`foundf_demo` 只负责编排，调用真实实现，不用 Mock 替代核心计算。

## 与其他开源量化工具的差异

FoundF 不试图替代 Qlib、LEAN、Backtrader 或券商执行框架。这些项目拥有更广泛的投研或交易生态；FoundF 的范围更窄：本地 DuckDB 数据资产、显式证据/失败合同、个人组合风险，以及可在 NAS 上运行的小规模部署。

它目前不具备这些成熟工具的标的覆盖、执行渠道、分布式扩展和社区验证广度。适合希望研究和改进 fail-closed 投研链路的开发者，不是机构交易系统的直接替代品。

## 研究、模拟与真实账户边界

| 模式 | 数据与副作用 | 公开仓库状态 |
| --- | --- | --- |
| 研究 Demo | 确定性合成数据，只写本地 Demo 文件 | 已支持并测试 |
| 外部数据研究 | 使用者自行准备的公共数据或合法凭据 | 提供适配器；可用性与条款因来源而异 |
| 模拟账户观察 | 明确标识的模拟页面与对账合同 | 仅提供适配器；需要操作者自有设备和独立工具 |
| 真实账户执行 | 真实资金、券商登录或订单 | **公开仓库不包含也不启用** |

Demo 和测试不得连接券商、提交订单、读取私人账户或开启生产自动化。

## 可选真实数据源

Demo 完全不需要它们。使用外部数据时，每位使用者必须自行取得凭据，并确认服务条款、配额、存储权和再分发权。见 [数据源配置](docs/DATA_SOURCE_SETUP.md) 与 [第三方声明](THIRD_PARTY_NOTICES.md)。

```bash
cp .env.example .env
# 真实值仅保留在本机，绝不提交 .env。
```

## Python 包 API

使用 `python -m pip install .` 安装带类型标记的公开 API；开发工具使用 `python -m pip install '.[dev]'`，跨引擎适配器使用 `python -m pip install '.[benchmark]'`。

```python
from foundf import simple_returns, annualized_sharpe

returns = simple_returns([100.0, 101.0, 99.0, 104.0])
print(annualized_sharpe(returns))
```

参见 [API 参考](docs/API_REFERENCE.md)、[最小脚本](examples/minimal_research.py)和 [Notebook 示例](examples/minimal_research.ipynb)。使用 `python -m build --wheel --sdist` 构建发行包。

[跨引擎 Benchmark](benchmarks/README.md) 公开执行合同、固定可选依赖、逐点 NAV/费用及原始耗时。外部引擎保留各自许可证；核心 Demo 不需要安装 benchmark 额外依赖。

## 开发与验证

```bash
ruff check .
mypy foundf
python scripts/audit_repository.py --root . --fail-on-cycles
python -m pytest -q -m "not integration"
python -m pytest -q -m integration
python scripts/check_public_snapshot.py
pip-audit --vulnerability-service osv -r requirements.txt
docker compose config --quiet
git diff --check
```

CI 会发布实际测得的全仓库覆盖率工件，不设粉饰数字的高门槛，也不使用编造的覆盖率 Badge。改动约束见 [贡献指南](CONTRIBUTING.md)，模块入口见 [开发文档](docs/DEVELOPMENT.md)。

## 当前限制

- 多个名称看似基本面的因子仍是价格/成交量代理；Demo 明确标记，不把它们冒充财务真值。
- 生产级证据仍需要经批准的逐时点历史成分、总回报价格与合格基准。
- 多套研究/回测模块仍待收敛，不同引擎结果不能自动视为同口径。
- 缺完整持仓、汇率、费用或对账时，跨币种组合不能称为精确家庭 NAV。
- 公开快照不会直接同步私有生产修复和运行历史；每条路径必须经过白名单与安全审查。
- Dashboard 不是实时交易终端，外部采集默认关闭。
- 公开测试套件刚建立，尚未覆盖所有 Provider 与旧模块。

## 社区与维护

- [贡献指南](CONTRIBUTING.md)
- [社区行为规范](CODE_OF_CONDUCT.md)
- [安全策略](SECURITY.md)
- [变更记录](CHANGELOG.md)
- [开发路线图](ROADMAP.md)
- [版本发布流程](docs/RELEASING.md)
- [私有生产到公开仓库的同步边界](docs/PUBLIC_SYNC.md)
- [引用信息](CITATION.cff)

维护者：[@chengfengxu1994](https://github.com/chengfengxu1994)。

## 许可证

FoundF 源码与文档采用 [Apache License 2.0](LICENSE)。维护者已明确选择 Apache-2.0，并已完成公开源码归属与第三方许可复核。归属与必要声明见 [NOTICE](NOTICE) 和 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。第三方依赖与数据服务的许可证仍归各自项目所有；本项目许可证不授予市场数据或券商记录的使用权。
