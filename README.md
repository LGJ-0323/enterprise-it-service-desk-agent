# Enterprise IT Service Desk Agent

一个面向企业内部 IT 支持场景的 Agent 项目，用来处理员工常见服务台问题，例如：

- VPN / 内网访问异常
- GitLab / Jira / 数据库权限申请
- 软件安装与许可证问题
- 设备故障、外接显示器、扩展坞问题
- Outlook / Teams / OneDrive / 共享邮箱问题
- 工单创建、审批流转、工单进度查询

这个项目的重点不是“聊天”，而是把企业 IT 服务台常见流程拆成可组合的 Agent 工作流：`路由 -> 上下文获取 -> 知识库检索 -> 是否建单 -> 审批/通知 -> 最终回复`。

## Why This Project

相比一个普通的天气 Agent 或简单工具调用 Demo，这个项目更接近真实企业场景：

- 有明确业务域：企业 IT 服务台
- 有路由层：LLM Router 负责意图识别和槽位提取
- 有工作流层：LangGraph 串联上下文、检索、决策和执行
- 有 MCP 微服务层：把员工信息、知识库、工单能力拆成独立服务
- 有数据层：MySQL 中维护员工、资产、知识库、工单、审批和通知
- 有前端界面：可以直接用浏览器测试完整链路

## Architecture

```text
Browser UI / API
  -> FastAPI Gateway :6500
  -> A2A Route Agent :6602
  -> LangGraph Workflow
  -> LLM Router
  -> MCP microservices
       - EmployeeContextMCP :6611
       - ITKnowledgeMCP     :6612
       - TicketWorkflowMCP  :6613
  -> MySQL company_it_problem
```

## Core Capabilities

### 1. LLM Router

使用 `langchain-openai` 接 OpenAI-compatible 模型，对用户请求进行：

- 意图识别
- 问题分类
- 紧急程度判断
- 关键槽位抽取

当前支持的主要意图：

- `incident`
- `access_request`
- `ticket_status`
- `unresolved_followup`
- `general_it_help`

### 2. LangGraph Workflow

核心工作流位于 [workflow.py](workflow.py)，主链路包括：

1. `route_request`
2. `load_employee_context`
3. `retrieve_context`
4. `decide_action`
5. `execute_action`
6. `generate_final_answer`

### 3. MCP 微服务拆分

当前保留 3 个核心 MCP 服务：

- `EmployeeContextMCP`
  - `get_employee_it_context`
- `ITKnowledgeMCP`
  - `retrieve_it_knowledge`
- `TicketWorkflowMCP`
  - `create_service_request`
  - `get_ticket_status`

这样做的目的是让 Route Agent 不直接碰数据库，而是通过工具边界访问业务能力。

### 4. 混合知识库检索

知识库检索不是纯关键词，而是：

- `关键词 / 分类打分`
- `sentence-transformers 本地向量召回`

数据量小时直接做本地混合检索；如果 embedding 模型不可用，会回退到关键词模式。

### 5. 工单与审批

当知识库无法解决问题，或者请求属于权限申请 / 未解决跟进时，系统会：

- 创建工单
- 写入工单事件
- 需要时创建审批单
- 写入通知记录

## Project Structure

```text
api_server.py              FastAPI 接口与前端入口
route_agent.py             A2A Route Agent
workflow.py                LangGraph 工作流
llm_router.py              LLM Router 封装
tools.py                   MySQL 工具层
mcp_client_tools.py        Route Agent -> MCP 客户端适配

employee_mcp_server.py     员工上下文 MCP
knowledge_mcp_server.py    知识库检索 MCP
ticket_mcp_server.py       工单与审批 MCP

sql/                       建表与知识库初始化 SQL
static/                    简易前端页面
tests/                     单元测试
scripts/start_services.ps1 一键启动脚本
```

## Knowledge Base Coverage

当前知识库已经覆盖 30+ 条企业常见场景，包括：

- VPN 登录失败 / 已连 VPN 但系统打不开
- 办公 Wi-Fi 断连
- GitLab / Jira / 数据库权限申请
- Outlook 收发异常 / 日历同步异常 / 邮箱配额满
- Teams 摄像头 / 麦克风 / 会议异常
- OneDrive 同步失败
- 共享盘 / 网络驱动器无法访问
- 共享邮箱 / 通讯组权限问题
- 浏览器 SSO / 单点登录异常
- 软件安装 / Docker / 许可证激活
- 蓝屏 / 设备故障 / 遗失设备 / 外接显示器问题
- 工单状态查询

## Quick Start

### 1. Install Dependencies

```powershell
pip install -r requirements.txt
```

### 2. Configure Environment Variables

至少需要配置：

```powershell
$env:MYSQL_HOST="localhost"
$env:MYSQL_PORT="3306"
$env:MYSQL_USER="root"
$env:MYSQL_PASSWORD="your_mysql_password"
$env:MYSQL_DATABASE="company_it_problem"

$env:IT_AGENT_ROUTER_API_KEY="your_api_key"
```

如果是 OpenAI 官方接口，可选：

```powershell
$env:IT_AGENT_ROUTER_BASE_URL="https://api.openai.com/v1"
$env:IT_AGENT_ROUTER_MODEL="gpt-4.1-mini"
```

如果是阿里云 DashScope 兼容接口，可配置：

```powershell
$env:IT_AGENT_ROUTER_BASE_URL="https://dashscope.aliyuncs.com/compatible-mode/v1"
$env:IT_AGENT_ROUTER_MODEL="qwen-plus"
```

也可以参考 [.env.example](.env.example) 自己创建本地环境变量文件。

### 3. Initialize Database

```powershell
python init_db.py
```

### 4. Start Services

```powershell
.\scripts\start_services.ps1
```

启动后可访问：

- API / UI: [http://localhost:6500](http://localhost:6500)
- Route Agent: [http://localhost:6602](http://localhost:6602)
- Employee MCP: [http://localhost:6611](http://localhost:6611)
- Knowledge MCP: [http://localhost:6612](http://localhost:6612)
- Ticket MCP: [http://localhost:6613](http://localhost:6613)

## Example Requests

可以直接在前端输入这些示例：

```text
我的 VPN 已连接，但 Jira 打不开
我想申请 GitLab 权限，因为要参与支付系统开发
Outlook 一直收不到邮件
OneDrive 一直同步失败
共享邮箱打不开，Outlook 里也没有自动显示
访问 OA 时一直跳登录页
查询我的工单进度
未解决
你好
```

其中：

- `你好 / 在吗 / 谢谢 / 再见` 这类闲聊会直接返回固定短语
- `未解决` 会触发 unresolved follow-up 逻辑，继续建单

## Tests

```powershell
python -m unittest discover -s tests -v
```

## Before Pushing to GitHub

不要提交这些内容：

- 真实 API Key
- 真实 MySQL 密码
- `.env`
- `work/` 日志
- `.idea/`
- `.vscode/`
- 本地缓存文件

推荐先检查：

```powershell
git status
```

## Current Limitations

- 路由类别还比较粗，像 SSO / Outlook / 共享邮箱 仍可能落到更泛的 `general_it`
- 知识库目前适合中小规模数据，尚未做 FAISS / 向量库持久化索引
- 工单流转仍是 Demo 级模拟，没有接入真实企业 IAM / 邮件 / 工单平台
- 前端界面是测试型页面，不是正式服务台门户

## Tech Stack

- Python
- FastAPI
- LangChain
- LangGraph
- python-a2a
- MySQL
- sentence-transformers
- PowerShell
