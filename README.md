# 企业硬件销售智能体 Demo

在本机体验企业硬件选型报价、逐设备商务审批、投标归档和用印，以及政策检索与问答。商品、库存、成交记录、合同、政策和人员均为虚构样例。工作台使用 Flask、LangGraph 和 SQLite，首次启动会自动初始化产品和政策库。

## 1. 下载并安装

在仓库页面选择 **Code → Download ZIP** 并解压，或复制 **Code → HTTPS** 地址用 Git 克隆。进入包含 `app.py` 的目录。需要 Python 3.11 或更新版本。

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**macOS / Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## 2. 配置 AI 后端

### Codex CLI（默认）

已经安装 Codex CLI 时可直接登录。用 npm 安装时，先准备 Node.js 和 npm，再执行以下命令。在浏览器完成 ChatGPT 登录，然后回到终端确认状态。Windows 上若命令无法找到，重新打开终端并确认 Codex CLI 在 `PATH` 中。

```text
npm install -g @openai/codex
codex --version
codex login
codex login status
```

工作台使用当前 CLI 登录的账号额度。可参考 [Codex CLI 安装说明](https://learn.chatgpt.com/docs/codex/cli) 和 [Codex 非交互模式](https://developers.openai.com/codex/noninteractive)。

### WorkBuddy PC 本地助理（可选）

1. 安装并登录 WorkBuddy PC 客户端，连接本地助理并保持在线。
2. 使用已获审批的 WorkBuddy 开放平台应用，为同一 WorkBuddy 账号完成 OAuth 2.1 授权并获取访问令牌。授权范围需包含 `user.localassistant.readable` 和 `user.localassistant.invokable`，分别用于检查状态、查询回复和发送消息。应用注册和获取令牌见 [WorkBuddy 第三方应用接入](https://open.workbuddy.cn/docs/third-party-app) 和 [本地助理 Open API](https://open.workbuddy.cn/docs/openapi#本地助理-api)。
3. 将有效的 OAuth 访问令牌注入启动 Demo 的环境变量 `WORKBUDDY_ACCESS_TOKEN`。例如，在 PowerShell 7 中执行下面的命令，根据提示输入令牌。在 macOS / Linux 可通过 shell 或本机凭据管理工具注入同名变量。访问令牌到期时换取新令牌并重启服务。
4. 在工作台发送框下方的 **AI 后端** 选择 **WorkBuddy**，然后发送问题。工作台经官方 HTTPS 网关把请求交给在线的 PC 本地助理，并读取对应回复。PC 客户端登录和开放平台授权都需要完成。

```powershell
$env:WORKBUDDY_ACCESS_TOKEN = Read-Host -MaskInput 'WorkBuddy 访问令牌'
```

两种后端共用配置校验和政策引用逻辑。应用负责价格、交期、审批、归档和权限判断。使用自己的本机账号和虚构资料体验即可。

## 3. 启动 Demo

在安装依赖的目录启动服务。保持终端运行，打开 [本地工作台](http://127.0.0.1:8765/)。

```powershell
# Windows
.\.venv\Scripts\python.exe app.py
```

```bash
# macOS / Linux
.venv/bin/python app.py
```

应用监听 `127.0.0.1`。SQLite 业务库和流程检查点默认存放在 `.demo-data/`，重启后可继续办理。端口占用时加上 `--port 8766`。使用独立的演示库可追加 `--data-dir .demo-data/fresh-run`。未配置任何 AI 后端时，仍可手动完成下列业务流程和政策检索。

## 4. 体验业务流程

### 配置报价与逐设备审批

1. 保持初始身份 **林晓 · 销售经理 · 东区智算扩容**。在 **AI 对话** 输入“政企客户采购 2 台智算服务器，预算 300 万，两台背靠背参数面互联，请生成配置方案”。收到可用方案后会打开配置草稿。在草稿中查看或编辑 SKU、数量、申请单价和到货要求。
2. 要稳定复现商务审批，在 **配置报价** 选择 **24 天逐行签批** 样例并提交。展开报价行可查看目录单价、客群均价、拟售单价、预计审批人及生产和物流周期。
3. 用右上角身份菜单依次切换到 **销售负责人** 和 **商务总监**。每次从 **我的待办** 打开事项，点击 **处理审批 → 批准 → 确认批准**。普通商务价由销售负责人审批，低于同客群均价的申请由商务总监审批。全部设备行获批后生成授权清单，后续可供同项目的投标引用。

### 投标归档与用印

1. 切回东区销售经理，进入 **招投标**，使用 **可交付合同** 样例，并关联上一步的已批准东区报价。提交后可查看合同条款、偏离情况、竞争分析和证明材料。也可以先用 **风险合同预审** 样例体验条款拦截。
2. 审查通过并显示 **待归档** 时，点击 **归档并发起用印**。系统冻结标书归档包，并生成绑定该版本的用印待办。
3. 切换为 **用印审批人**，从 **我的待办** 打开事项，点击 **处理审批 → 批准 → 确认批准**，随后可下载带校验值的 JSON 归档包。上传标书可使用 UTF-8 TXT、可提取文字的 PDF 或无宏 DOCX，单份上限 2 MB。

### 政策检索、问答与发布

1. 在 **政策中心** 搜索“背靠背”“均价”或“用印”，点击结果查看发文或政策邮件。内置 50 余份演示政策，按项目控制查阅范围。
2. 在同页的 **政策问答** 选择 Codex 或 WorkBuddy，输入“东区项目验收后 70 天付款符合现行政策吗？请给出正式发文链接。”点击回复里的来源即可打开原文。初始全局 v2.0 上限为 75 天。
3. 体验发布时，在身份菜单切换到 **宋扬**，输入本机政策演示口令（默认 `2601`，可用 `DEMO_POLICY_PIN` 覆盖），发起东区 v2.1。切换到 **陈澄** 完成审批，再以东区销售身份重问。东区上限变为 60 天，北区继续使用全局 v2.0。

首页的 **新建对话** 与 **历史记录** 按本机演示身份保存。历史中的配置方案链接可重新打开。

## 自检与架构

使用安装依赖的 Python 运行 `python -m unittest discover -s tests -v`。测试使用临时数据库，WorkBuddy 测试模拟官方 API 消息回包。设计见 [架构设计](企业硬件销售智能体Demo-架构设计.md)。
