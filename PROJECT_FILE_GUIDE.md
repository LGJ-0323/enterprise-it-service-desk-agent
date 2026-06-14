# Enterprise IT Service Desk Agent 文件说明

这份文档用于说明当前项目中各个核心脚本、SQL 文件和前端文件的主要职责，帮助快速理解整套系统的结构与调用链路。

## 一、项目整体分层

从结构上看，这个项目可以拆成 6 层：

1. 前端展示层  
   `static/*`

2. HTTP 网关层  
   `api_server.py`

3. Agent 工作流层  
   `route_agent.py` + `workflow.py` + `llm_router.py`

4. MCP 调用适配层  
   `mcp_client_tools.py`

5. MCP 微服务层  
   `employee_mcp_server.py` / `knowledge_mcp_server.py` / `ticket_mcp_server.py`

6. 业务规则与数据层  
   `tools.py` + `sql/*`

---

## 二、核心后端文件

### 1. `api_server.py`

作用：前端和外部测试请求的统一入口。

主要职责：

- 基于 `FastAPI` 提供 HTTP 接口
- 提供 `/api/health` 健康检查接口
- 提供 `/api/chat` 对话接口
- 接收前端传入的 `query / employee_id / session_id`
- 把请求封装为 A2A task，发送给 `route_agent.py`
- 接收 Route Agent 返回结果，再回传给前端

这一层可以理解为：

**浏览器 / 前端 -> Agent 系统的网关**

---

### 2. `route_agent.py`

作用：整套系统的主 Agent 服务入口。

主要职责：

- 启动 A2A Route Agent 服务，默认端口 `6602`
- 接收来自 `api_server.py` 的任务
- 对简单闲聊做短路处理，例如“你好”“谢谢”“再见”
- 维护会话状态 `ROUTER_SESSION_STATE`
- 调用 `workflow.py` 执行完整工作流
- 把最终结果写回 A2A task

这一层可以理解为：

**总调度 Agent / 主入口 Agent**

---

### 3. `workflow.py`

作用：项目最核心的业务编排文件。

主要职责：

- 定义全局工作流状态 `ITServiceState`
- 使用 `LangGraph` 构建工作流
- 串联以下节点：
  - `route_request`
  - `load_employee_context`
  - `retrieve_context`
  - `decide_action`
  - `execute_action`
  - `generate_final_answer`
- 对请求进行业务分流：
  - `incident`
  - `service_request`
  - `access_request`
  - `change`
  - `problem`
  - `ticket_status`
  - `unresolved_followup`
  - `general_it_help`
- 决定当前请求应该：
  - 直接命中知识库自助处理
  - 创建工单
  - 创建审批
  - 创建变更申请
  - 创建 problem record

这是项目里的：

**工作流引擎层 / 业务编排层**

---

### 4. `llm_router.py`

作用：LLM 路由器，负责意图识别与字段抽取。

主要职责：

- 调用 OpenAI-compatible 模型完成路由识别
- 输出结构化字段：
  - `intent`
  - `category`
  - `urgency`
  - `resource_name`
  - `request_reason`
  - `ticket_id`
  - `change_scope`
- 解析并校验 JSON 输出
- 对模型输出做归一化
- 增加 guardrail 规则兜底，例如：
  - `Visio / 许可证` -> `service_request`
  - `生产环境 / 变更 / 上线` -> `change`
  - `未解决 / not resolved` -> `unresolved_followup`
  - `工单状态 / ticket status` -> `ticket_status`

这一层可以理解为：

**LLM 路由与槽位抽取层**

---

### 5. `tools.py`

作用：数据库工具层，也是当前业务能力最重的文件。

主要职责：

- 管理 MySQL 连接池
- 查询员工、主管、资产信息
- 查询近期工单
- 执行知识库检索
- 支持关键词 + 向量的混合检索
- 匹配服务目录 `service_catalog_items`
- 匹配 SLA 策略 `sla_policies`
- 创建工单
- 创建审批单
- 创建 problem record
- 写入工单事件流
- 生成 escalation 信息
- 记录通知

这是项目里的：

**业务能力层 + 数据访问层**

它本质上承载了“企业 IT 服务台”最核心的数据库操作与规则逻辑。

---

## 三、MCP 微服务

### 6. `employee_mcp_server.py`

作用：员工上下文 MCP 服务。

主要职责：

- 暴露 `get_employee_it_context`
- 返回：
  - 员工信息
  - 主管信息
  - 资产信息
  - 近期工单与风险信号

这一层的意义是：

**给 Agent 提供员工上下文能力，而不是让主 Agent 直接查数据库**

---

### 7. `knowledge_mcp_server.py`

作用：知识库检索 MCP 服务。

主要职责：

- 暴露 `retrieve_it_knowledge`
- 返回知识库命中结果
- 返回检索分数
- 返回命中文章 ID
- 返回是否适合自助处理的提示

这一层的意义是：

**给 Agent 提供知识库检索能力**

---

### 8. `ticket_mcp_server.py`

作用：工单工作流 MCP 服务。

主要职责：

- 暴露 `get_service_catalog_item`
- 暴露 `get_sla_policy`
- 暴露 `create_service_request`
- 暴露 `get_ticket_status`

支持的能力包括：

- 标准工单创建
- 审批创建
- SLA 匹配
- 升级信息生成
- 变更申请
- 问题记录关联

这一层的意义是：

**把工单、审批、SLA、升级等企业流程能力封装成独立 MCP 服务**

---

### 9. `mcp_client_tools.py`

作用：MCP 客户端适配层。

主要职责：

- 主 Agent 不直接查数据库
- 而是通过这个文件调用：
  - Employee MCP
  - Knowledge MCP
  - Ticket MCP
- 对返回结果做统一 JSON 解析

这一层的意义是：

**连接 Route Agent 与各个 MCP 微服务**

---

## 四、配置与初始化

### 10. `config.py`

作用：项目统一配置入口。

主要职责：

- 读取 MySQL 环境变量
- 读取 API Key / Base URL / Model
- 读取各服务端口
- 读取向量检索相关参数

这一层可以理解为：

**项目的统一配置中心**

---

### 11. `init_db.py`

作用：数据库初始化脚本。

主要职责：

- 扫描 `sql/` 目录
- 顺序执行 SQL 文件
- 初始化表结构和种子数据

这一层的意义是：

**一键重建数据库**

---

## 五、SQL 文件说明

### 12. `sql/001_create_company_it_problem.sql`

作用：第一版基础建表脚本。

主要职责：

- 创建基础表：
  - 员工表
  - 资产表
  - 知识库表
  - 工单表
  - 工单事件表
  - 审批表
  - 通知表
- 插入基础测试数据

---

### 13. `sql/002_seed_realistic_knowledge.sql`

作用：真实感知识库种子数据脚本。

主要职责：

- 批量插入企业常见 IT 问题知识库
- 覆盖场景包括：
  - VPN
  - 邮箱
  - Teams
  - OneDrive
  - 共享盘
  - 打印机
  - SSO
  - 远程桌面
  - 设备问题
  - 软件安装

这一层的意义是：

**让系统具备真实的企业知识语料**

---

### 14. `sql/003_enterprise_ticketing_upgrade.sql`

作用：企业化工单升级脚本。

主要职责：

- 扩展 `it_tickets` 表，增加：
  - `request_type`
  - `catalog_item_id`
  - `sla_policy_id`
  - `response_due_at`
  - `resolve_due_at`
  - `escalation_level`
  - `problem_id`
  - `change_scope`
- 新建：
  - `service_catalog_items`
  - `sla_policies`
  - `problem_records`
- 写入服务目录、SLA 策略和问题记录示例数据

这一层的意义是：

**把普通工单 Demo 升级成更接近 ITSM 的企业场景模型**

---

## 六、前端文件

### 15. `static/index.html`

作用：前端页面结构文件。

主要职责：

- 提供输入框
- 提供员工 ID 输入
- 展示对话结果
- 作为本地测试 UI 使用

---

### 16. `static/app.js`

作用：前端交互逻辑文件。

主要职责：

- 监听用户提交
- 调用 `/api/chat`
- 处理返回数据
- 把回复渲染到页面

---

### 17. `static/styles.css`

作用：前端样式文件。

主要职责：

- 页面布局
- 表单样式
- 对话展示样式

---

## 七、启动与评测脚本

### 18. `scripts/start_services.ps1`

作用：本地一键启动脚本。

主要职责：

- 导入 Windows 环境变量
- 执行 `init_db.py`
- 启动以下服务：
  - Employee MCP
  - Knowledge MCP
  - Ticket MCP
  - Route Agent
  - API Server

适合场景：

**本地联调、演示和快速重启整套系统**

---

### 19. `scripts/evaluate_requests.py`

作用：自动评测脚本。

主要职责：

- 读取 `100` 条评测样本
- 批量跑工作流
- 统计：
  - Intent 准确率
  - Category 准确率
  - Top-1 知识库命中率
  - 建单决策准确率
  - 自助处理比例
  - 平均响应时间
- 输出 JSON / CSV 结果

这一层的意义是：

**给项目提供效果评估能力**

---

## 八、测试与评测数据

### 20. `tests/test_workflow.py`

作用：核心单元测试文件。

当前覆盖内容包括：

- 员工上下文查询
- 知识库命中
- `incident` + `unresolved_followup`
- `access_request`
- `service_request`
- `change`
- `small_talk`

这一层的意义是：

**确保工作流改动后核心链路仍然可用**

---

### 21. `data/eval_requests_100.py`

作用：评测样本集。

主要职责：

- 提供 `100` 条人工标注测试请求
- 每条包含：
  - `query`
  - `gold_intent`
  - `gold_category`
  - `should_self_service`
  - `should_create_ticket`
  - `gold_article_id`

这一层的意义是：

**给自动评测脚本提供标准答案**

---

## 九、文档文件

### 22. `README.md`

作用：项目主页说明文档。

主要职责：

- 介绍项目背景
- 介绍架构与技术栈
- 说明如何运行
- 展示主要能力和示例请求

---

## 十、一次请求的典型调用链

以“我需要申请 Visio 许可证画架构图”为例：

1. 前端在 `static/app.js` 中调用 `/api/chat`
2. `api_server.py` 把请求封装成 A2A task
3. `route_agent.py` 收到任务并调用 `workflow.py`
4. `workflow.py` 先调用 `llm_router.py` 判断这是 `service_request`
5. `workflow.py` 再通过 `mcp_client_tools.py` 调用：
   - `employee_mcp_server.py`
   - `knowledge_mcp_server.py`
   - `ticket_mcp_server.py`
6. `ticket_mcp_server.py` 内部再调用 `tools.py`
7. `tools.py` 匹配：
   - `service_catalog_items`
   - `sla_policies`
   - 审批规则
8. 最终创建服务请求工单并回写审批、SLA、事件流
9. `workflow.py` 生成最终答复
10. `api_server.py` 返回给前端显示

---

## 十一、总结

如果用一句话概括各文件关系：

- `api_server.py` 负责接请求
- `route_agent.py` 负责收任务
- `workflow.py` 负责编排流程
- `llm_router.py` 负责识别意图
- `mcp_client_tools.py` 负责调用微服务
- `employee/knowledge/ticket_mcp_server.py` 负责提供独立业务能力
- `tools.py` 负责真正操作数据库和业务规则
- `sql/*` 负责定义数据模型

这套结构的核心特点是：

**Agent 编排层、MCP 服务层、数据库能力层是分开的，便于后续继续扩展更真实的企业工作流。**
