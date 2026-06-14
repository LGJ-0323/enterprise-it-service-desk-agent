USE company_it_problem;

SET @db_name = DATABASE();

SET @has_request_type = (
    SELECT COUNT(*) FROM information_schema.columns
    WHERE table_schema = @db_name AND table_name = 'it_tickets' AND column_name = 'request_type'
);
SET @sql = IF(
    @has_request_type = 0,
    "ALTER TABLE it_tickets ADD COLUMN request_type VARCHAR(40) NOT NULL DEFAULT 'incident' COMMENT 'ITSM请求类型'",
    "SELECT 1"
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @has_catalog_item_id = (
    SELECT COUNT(*) FROM information_schema.columns
    WHERE table_schema = @db_name AND table_name = 'it_tickets' AND column_name = 'catalog_item_id'
);
SET @sql = IF(
    @has_catalog_item_id = 0,
    "ALTER TABLE it_tickets ADD COLUMN catalog_item_id VARCHAR(32) DEFAULT NULL COMMENT '服务目录项ID'",
    "SELECT 1"
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @has_sla_policy_id = (
    SELECT COUNT(*) FROM information_schema.columns
    WHERE table_schema = @db_name AND table_name = 'it_tickets' AND column_name = 'sla_policy_id'
);
SET @sql = IF(
    @has_sla_policy_id = 0,
    "ALTER TABLE it_tickets ADD COLUMN sla_policy_id VARCHAR(32) DEFAULT NULL COMMENT 'SLA策略ID'",
    "SELECT 1"
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @has_response_due_at = (
    SELECT COUNT(*) FROM information_schema.columns
    WHERE table_schema = @db_name AND table_name = 'it_tickets' AND column_name = 'response_due_at'
);
SET @sql = IF(
    @has_response_due_at = 0,
    "ALTER TABLE it_tickets ADD COLUMN response_due_at DATETIME DEFAULT NULL COMMENT '首次响应截止时间'",
    "SELECT 1"
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @has_resolve_due_at = (
    SELECT COUNT(*) FROM information_schema.columns
    WHERE table_schema = @db_name AND table_name = 'it_tickets' AND column_name = 'resolve_due_at'
);
SET @sql = IF(
    @has_resolve_due_at = 0,
    "ALTER TABLE it_tickets ADD COLUMN resolve_due_at DATETIME DEFAULT NULL COMMENT '解决截止时间'",
    "SELECT 1"
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @has_escalation_level = (
    SELECT COUNT(*) FROM information_schema.columns
    WHERE table_schema = @db_name AND table_name = 'it_tickets' AND column_name = 'escalation_level'
);
SET @sql = IF(
    @has_escalation_level = 0,
    "ALTER TABLE it_tickets ADD COLUMN escalation_level INT NOT NULL DEFAULT 0 COMMENT '升级层级'",
    "SELECT 1"
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @has_problem_id = (
    SELECT COUNT(*) FROM information_schema.columns
    WHERE table_schema = @db_name AND table_name = 'it_tickets' AND column_name = 'problem_id'
);
SET @sql = IF(
    @has_problem_id = 0,
    "ALTER TABLE it_tickets ADD COLUMN problem_id VARCHAR(32) DEFAULT NULL COMMENT '关联问题记录ID'",
    "SELECT 1"
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @has_change_scope = (
    SELECT COUNT(*) FROM information_schema.columns
    WHERE table_schema = @db_name AND table_name = 'it_tickets' AND column_name = 'change_scope'
);
SET @sql = IF(
    @has_change_scope = 0,
    "ALTER TABLE it_tickets ADD COLUMN change_scope VARCHAR(40) DEFAULT NULL COMMENT '变更范围'",
    "SELECT 1"
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS service_catalog_items (
    catalog_item_id VARCHAR(32) PRIMARY KEY COMMENT '服务目录项ID',
    item_name VARCHAR(120) NOT NULL COMMENT '目录项名称',
    request_type VARCHAR(40) NOT NULL COMMENT '请求类型',
    category VARCHAR(60) NOT NULL COMMENT '问题分类',
    match_keywords VARCHAR(255) NOT NULL DEFAULT '' COMMENT '匹配关键词',
    fulfillment_group VARCHAR(80) NOT NULL COMMENT '默认处理组',
    approval_rule VARCHAR(40) NOT NULL DEFAULT 'none' COMMENT '审批规则',
    request_mode VARCHAR(40) NOT NULL DEFAULT 'standard' COMMENT '履约模式',
    required_fields VARCHAR(255) NOT NULL DEFAULT '' COMMENT '必填字段',
    default_priority VARCHAR(10) NOT NULL DEFAULT 'P3' COMMENT '默认优先级',
    is_active TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否启用',
    description TEXT NOT NULL COMMENT '目录项说明',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_service_catalog_lookup (request_type, category, is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='企业IT服务目录';

CREATE TABLE IF NOT EXISTS sla_policies (
    sla_policy_id VARCHAR(32) PRIMARY KEY COMMENT 'SLA策略ID',
    policy_name VARCHAR(120) NOT NULL COMMENT '策略名称',
    request_type VARCHAR(40) NOT NULL COMMENT '请求类型',
    category VARCHAR(60) NOT NULL DEFAULT '' COMMENT '问题分类',
    priority VARCHAR(10) NOT NULL COMMENT '优先级',
    first_response_minutes INT NOT NULL COMMENT '首次响应分钟数',
    resolve_minutes INT NOT NULL COMMENT '解决分钟数',
    escalate_after_minutes INT NOT NULL DEFAULT 0 COMMENT '升级触发分钟数',
    escalation_group VARCHAR(80) NOT NULL DEFAULT '' COMMENT '升级处理组',
    notify_manager TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否通知直属经理',
    is_active TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否启用',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_sla_lookup (request_type, category, priority, is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='IT服务台SLA策略';

CREATE TABLE IF NOT EXISTS problem_records (
    problem_id VARCHAR(32) PRIMARY KEY COMMENT '问题记录ID',
    source_ticket_id VARCHAR(32) DEFAULT NULL COMMENT '来源工单ID',
    affected_category VARCHAR(60) NOT NULL COMMENT '受影响分类',
    summary VARCHAR(180) NOT NULL COMMENT '问题摘要',
    symptoms TEXT NOT NULL COMMENT '问题症状',
    impact_scope VARCHAR(40) NOT NULL DEFAULT 'single_user' COMMENT '影响范围',
    root_cause TEXT DEFAULT NULL COMMENT '根因',
    workaround TEXT DEFAULT NULL COMMENT '临时绕过方案',
    problem_status VARCHAR(30) NOT NULL DEFAULT 'investigating' COMMENT '问题状态',
    priority VARCHAR(10) NOT NULL COMMENT '问题优先级',
    owner_group VARCHAR(80) NOT NULL COMMENT '负责组',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_problem_lookup (affected_category, priority, problem_status),
    CONSTRAINT fk_problem_source_ticket FOREIGN KEY (source_ticket_id) REFERENCES it_tickets(ticket_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='问题管理记录';

INSERT INTO service_catalog_items (
    catalog_item_id, item_name, request_type, category, match_keywords, fulfillment_group,
    approval_rule, request_mode, required_fields, default_priority, is_active, description
) VALUES
('SC-SW-001', '标准开发软件安装', 'service_request', 'software_install', 'pycharm,vscode,node,python,anaconda,docker,postman,安装', 'Endpoint Support', 'none', 'standard', 'resource_name', 'P3', 1, '适用于标准开发软件安装与重装。'),
('SC-SW-002', '商业软件许可证申请', 'service_request', 'software_install', 'visio,project,license,licence,许可证,授权', 'Endpoint Support', 'manager', 'approval_fulfillment', 'resource_name,request_reason', 'P2', 1, '适用于需要采购或分配商业许可证的软件申请。'),
('SC-ACC-001', 'GitLab 权限申请', 'access_request', 'access_request', 'gitlab,repo,repository,仓库,权限', 'IAM Support', 'manager', 'approval_fulfillment', 'resource_name,request_reason', 'P2', 1, '标准 GitLab 权限开通。'),
('SC-ACC-002', 'Jira 项目权限申请', 'access_request', 'access_request', 'jira,project,key,项目权限', 'IAM Support', 'manager', 'approval_fulfillment', 'resource_name,request_reason', 'P2', 1, '标准 Jira 项目角色权限申请。'),
('SC-ACC-003', '生产数据库只读权限申请', 'access_request', 'access_request', 'database,db,readonly,生产库,数据库,只读', 'IAM Support', 'manager_and_app_owner', 'approval_fulfillment', 'resource_name,request_reason', 'P2', 1, '高风险生产数据访问申请。'),
('SC-MSG-001', '共享邮箱与通讯组开通', 'service_request', 'general_it', '共享邮箱,通讯组,邮件列表,distribution,list', 'Messaging Support', 'manager', 'approval_fulfillment', 'resource_name,request_reason', 'P2', 1, '适用于共享邮箱、通讯组和邮件列表申请。'),
('SC-PRN-001', '企业打印机开通', 'service_request', 'general_it', '打印机,工牌打印,printer,badge', 'Office IT', 'none', 'standard', 'resource_name', 'P3', 1, '适用于办公区打印机映射和安全打印权限。'),
('SC-CHG-001', '标准办公软件变更', 'change', 'software_install', '升级,变更,版本升级,office升级', 'Endpoint Support', 'cab', 'change_review', 'resource_name,request_reason', 'P2', 1, '适用于受管软件版本升级或客户端配置变更。'),
('SC-CHG-002', '生产系统变更申请', 'change', 'general_it', '上线,生产,变更窗口,配置变更,发布', 'Change Advisory', 'cab', 'change_review', 'resource_name,request_reason,change_scope', 'P1', 1, '适用于影响生产或多部门的配置与发布变更。')
ON DUPLICATE KEY UPDATE
    item_name = VALUES(item_name),
    request_type = VALUES(request_type),
    category = VALUES(category),
    match_keywords = VALUES(match_keywords),
    fulfillment_group = VALUES(fulfillment_group),
    approval_rule = VALUES(approval_rule),
    request_mode = VALUES(request_mode),
    required_fields = VALUES(required_fields),
    default_priority = VALUES(default_priority),
    is_active = VALUES(is_active),
    description = VALUES(description);

INSERT INTO sla_policies (
    sla_policy_id, policy_name, request_type, category, priority, first_response_minutes,
    resolve_minutes, escalate_after_minutes, escalation_group, notify_manager, is_active
) VALUES
('SLA-INC-P1', '重大故障 P1', 'incident', '', 'P1', 30, 240, 15, 'Major Incident Desk', 1, 1),
('SLA-INC-P2', '标准故障 P2', 'incident', '', 'P2', 240, 1440, 480, 'IT Service Desk', 0, 1),
('SLA-INC-P3', '低优先级故障 P3', 'incident', '', 'P3', 480, 2880, 1440, 'IT Service Desk', 0, 1),
('SLA-SRQ-P2', '标准服务请求 P2', 'service_request', '', 'P2', 240, 2880, 1440, 'IT Service Desk', 0, 1),
('SLA-SRQ-P3', '标准服务请求 P3', 'service_request', '', 'P3', 480, 4320, 2880, 'IT Service Desk', 0, 1),
('SLA-ACC-P2', '权限申请 P2', 'access_request', '', 'P2', 240, 2880, 1440, 'IAM Lead', 1, 1),
('SLA-PRB-P1', '问题管理 P1', 'problem', '', 'P1', 60, 2880, 30, 'Problem Management', 1, 1),
('SLA-PRB-P2', '问题管理 P2', 'problem', '', 'P2', 240, 4320, 1440, 'Problem Management', 0, 1),
('SLA-CHG-P1', '紧急变更 P1', 'change', '', 'P1', 60, 1440, 30, 'Change Advisory', 1, 1),
('SLA-CHG-P2', '标准变更 P2', 'change', '', 'P2', 240, 4320, 1440, 'Change Advisory', 1, 1)
ON DUPLICATE KEY UPDATE
    policy_name = VALUES(policy_name),
    request_type = VALUES(request_type),
    category = VALUES(category),
    priority = VALUES(priority),
    first_response_minutes = VALUES(first_response_minutes),
    resolve_minutes = VALUES(resolve_minutes),
    escalate_after_minutes = VALUES(escalate_after_minutes),
    escalation_group = VALUES(escalation_group),
    notify_manager = VALUES(notify_manager),
    is_active = VALUES(is_active);

INSERT INTO problem_records (
    problem_id, source_ticket_id, affected_category, summary, symptoms, impact_scope,
    root_cause, workaround, problem_status, priority, owner_group
) VALUES
('PR202606140001', 'IT202606110002', 'device_issue', '财务部门笔记本蓝屏反复出现', '结账期间多次出现蓝屏并影响报表处理。', 'department', NULL, '建议先启用备用设备并收集 Stop Code。', 'investigating', 'P1', 'Problem Management')
ON DUPLICATE KEY UPDATE
    affected_category = VALUES(affected_category),
    summary = VALUES(summary),
    symptoms = VALUES(symptoms),
    impact_scope = VALUES(impact_scope),
    workaround = VALUES(workaround),
    problem_status = VALUES(problem_status),
    priority = VALUES(priority),
    owner_group = VALUES(owner_group);

UPDATE it_tickets
SET request_type = CASE
    WHEN ticket_id = 'IT202606110001' THEN 'service_request'
    WHEN ticket_id = 'IT202606110002' THEN 'incident'
    ELSE request_type
END,
catalog_item_id = CASE
    WHEN ticket_id = 'IT202606110001' THEN 'SC-SW-001'
    ELSE catalog_item_id
END,
sla_policy_id = CASE
    WHEN ticket_id = 'IT202606110001' THEN 'SLA-SRQ-P3'
    WHEN ticket_id = 'IT202606110002' THEN 'SLA-INC-P1'
    ELSE sla_policy_id
END,
problem_id = CASE
    WHEN ticket_id = 'IT202606110002' THEN 'PR202606140001'
    ELSE problem_id
END
WHERE ticket_id IN ('IT202606110001', 'IT202606110002');
