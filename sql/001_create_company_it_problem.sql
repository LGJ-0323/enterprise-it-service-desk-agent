CREATE DATABASE IF NOT EXISTS company_it_problem
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE company_it_problem;

CREATE TABLE IF NOT EXISTS it_employees (
    employee_id VARCHAR(32) PRIMARY KEY COMMENT '员工ID',
    employee_name VARCHAR(50) NOT NULL COMMENT '员工姓名',
    department VARCHAR(80) NOT NULL COMMENT '部门',
    job_title VARCHAR(80) NOT NULL COMMENT '岗位',
    manager_id VARCHAR(32) DEFAULT NULL COMMENT '直属主管员工ID',
    email VARCHAR(120) NOT NULL COMMENT '企业邮箱',
    office_location VARCHAR(80) NOT NULL COMMENT '办公地点',
    employment_status VARCHAR(30) NOT NULL DEFAULT 'active' COMMENT '在职状态',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_it_employees_manager (manager_id),
    KEY idx_it_employees_department (department)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='企业员工信息表';

CREATE TABLE IF NOT EXISTS it_assets (
    asset_id VARCHAR(32) PRIMARY KEY COMMENT '资产ID',
    employee_id VARCHAR(32) NOT NULL COMMENT '使用人',
    device_type VARCHAR(50) NOT NULL COMMENT '设备类型',
    device_model VARCHAR(120) NOT NULL COMMENT '设备型号',
    os_name VARCHAR(80) NOT NULL COMMENT '操作系统',
    asset_status VARCHAR(30) NOT NULL DEFAULT 'active' COMMENT '资产状态',
    purchase_date DATE DEFAULT NULL COMMENT '采购日期',
    warranty_expire_date DATE DEFAULT NULL COMMENT '保修到期日',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_it_assets_employee (employee_id),
    KEY idx_it_assets_type_status (device_type, asset_status),
    CONSTRAINT fk_it_assets_employee FOREIGN KEY (employee_id) REFERENCES it_employees(employee_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='企业IT资产表';

CREATE TABLE IF NOT EXISTS it_knowledge_articles (
    article_id VARCHAR(32) PRIMARY KEY COMMENT '知识库文章ID',
    category VARCHAR(60) NOT NULL COMMENT '问题分类',
    title VARCHAR(180) NOT NULL COMMENT '标题',
    content TEXT NOT NULL COMMENT '排查步骤或规范内容',
    tags VARCHAR(255) NOT NULL COMMENT '检索标签',
    confidence_hint DECIMAL(4, 2) NOT NULL DEFAULT 0.80 COMMENT '模拟命中置信度',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_it_knowledge_category (category),
    FULLTEXT KEY ft_it_knowledge_text (title, content, tags)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='IT服务台知识库表';

CREATE TABLE IF NOT EXISTS it_tickets (
    ticket_id VARCHAR(32) PRIMARY KEY COMMENT '工单ID',
    employee_id VARCHAR(32) NOT NULL COMMENT '提单员工',
    category VARCHAR(60) NOT NULL COMMENT '工单分类',
    title VARCHAR(180) NOT NULL COMMENT '工单标题',
    description TEXT NOT NULL COMMENT '问题描述',
    priority VARCHAR(10) NOT NULL COMMENT '优先级 P1/P2/P3',
    ticket_status VARCHAR(30) NOT NULL DEFAULT 'open' COMMENT '工单状态',
    assignee_group VARCHAR(80) NOT NULL COMMENT '处理组',
    assignee_user VARCHAR(32) DEFAULT NULL COMMENT '处理人',
    source_channel VARCHAR(40) NOT NULL DEFAULT 'agent' COMMENT '来源渠道',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_it_tickets_employee (employee_id, created_at),
    KEY idx_it_tickets_status_priority (ticket_status, priority),
    KEY idx_it_tickets_group (assignee_group),
    CONSTRAINT fk_it_tickets_employee FOREIGN KEY (employee_id) REFERENCES it_employees(employee_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='IT服务台工单表';

CREATE TABLE IF NOT EXISTS it_ticket_events (
    event_id BIGINT AUTO_INCREMENT PRIMARY KEY COMMENT '事件ID',
    ticket_id VARCHAR(32) NOT NULL COMMENT '工单ID',
    event_type VARCHAR(50) NOT NULL COMMENT '事件类型',
    event_content TEXT NOT NULL COMMENT '事件内容',
    operator_id VARCHAR(32) DEFAULT NULL COMMENT '操作人',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_it_ticket_events_ticket (ticket_id, created_at),
    CONSTRAINT fk_it_ticket_events_ticket FOREIGN KEY (ticket_id) REFERENCES it_tickets(ticket_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='IT工单流转记录表';

CREATE TABLE IF NOT EXISTS it_approval_requests (
    approval_id VARCHAR(32) PRIMARY KEY COMMENT '审批ID',
    employee_id VARCHAR(32) NOT NULL COMMENT '申请人',
    request_type VARCHAR(60) NOT NULL COMMENT '审批类型',
    resource_name VARCHAR(120) NOT NULL COMMENT '申请资源',
    reason TEXT NOT NULL COMMENT '申请原因',
    approval_status VARCHAR(30) NOT NULL DEFAULT 'pending' COMMENT '审批状态',
    approver_id VARCHAR(32) DEFAULT NULL COMMENT '审批人',
    ticket_id VARCHAR(32) DEFAULT NULL COMMENT '关联工单',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_it_approval_employee (employee_id, created_at),
    KEY idx_it_approval_status (approval_status),
    CONSTRAINT fk_it_approval_employee FOREIGN KEY (employee_id) REFERENCES it_employees(employee_id),
    CONSTRAINT fk_it_approval_ticket FOREIGN KEY (ticket_id) REFERENCES it_tickets(ticket_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='权限与资源申请审批表';

CREATE TABLE IF NOT EXISTS it_notifications (
    notification_id BIGINT AUTO_INCREMENT PRIMARY KEY COMMENT '通知ID',
    target VARCHAR(120) NOT NULL COMMENT '通知目标',
    channel VARCHAR(40) NOT NULL COMMENT '通知渠道',
    subject VARCHAR(180) NOT NULL COMMENT '通知标题',
    body TEXT NOT NULL COMMENT '通知内容',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_it_notifications_target (target, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='模拟通知记录表';

INSERT IGNORE INTO it_employees (
    employee_id, employee_name, department, job_title, manager_id, email, office_location, employment_status
) VALUES
('E1001', '李明', '研发部', '后端工程师', 'E9001', 'liming@example.com', '上海张江', 'active'),
('E1002', '张敏', '销售部', '客户经理', 'E9002', 'zhangmin@example.com', '北京望京', 'active'),
('E1003', '陈晨', '财务部', '财务专员', 'E9002', 'chenchen@example.com', '上海张江', 'active'),
('E1004', '周颖', '产品部', '产品经理', 'E9003', 'zhouying@example.com', '深圳南山', 'active'),
('E9001', '王主管', '研发部', '研发经理', NULL, 'wang@example.com', '上海张江', 'active'),
('E9002', '赵主管', '综合管理部', '运营经理', NULL, 'zhao@example.com', '北京望京', 'active'),
('E9003', '孙主管', '产品部', '产品总监', NULL, 'sun@example.com', '深圳南山', 'active');

INSERT IGNORE INTO it_assets (
    asset_id, employee_id, device_type, device_model, os_name, asset_status, purchase_date, warranty_expire_date
) VALUES
('LT-1001', 'E1001', 'laptop', 'ThinkPad T14 Gen4', 'Windows 11', 'active', '2025-04-10', '2028-04-09'),
('MB-1002', 'E1002', 'laptop', 'MacBook Air M3', 'macOS 15', 'active', '2025-09-01', '2028-08-31'),
('LT-1003', 'E1003', 'laptop', 'Dell Latitude 7440', 'Windows 11', 'active', '2024-12-15', '2027-12-14'),
('LT-1004', 'E1004', 'laptop', 'ThinkPad X1 Carbon', 'Windows 11', 'active', '2025-03-02', '2028-03-01'),
('PH-2001', 'E1001', 'phone', 'iPhone 15', 'iOS 18', 'active', '2025-05-20', '2027-05-19');

INSERT IGNORE INTO it_knowledge_articles (
    article_id, category, title, content, tags, confidence_hint
) VALUES
('KA-VPN-001', 'network_vpn', 'VPN 连接失败排查 SOP',
'1. 确认当前网络可以正常访问外网。\n2. 退出 VPN 客户端并重新登录。\n3. 检查 MFA 验证是否通过。\n4. Windows 用户执行 ipconfig /flushdns 后重试。\n5. 若仍失败，提交网络组工单并附上错误截图。',
'vpn,network,mfa,remote,出差,连不上,网络', 0.92),
('KA-ACC-001', 'access_request', 'GitLab 权限申请规范',
'GitLab 项目权限需要提供项目名称、权限级别、申请原因和预计使用周期。研发项目默认由直属主管审批，Owner 权限需要项目负责人二次确认。',
'gitlab,permission,access,approval,权限,审批,仓库', 0.90),
('KA-SW-001', 'software_install', '开发软件安装流程',
'PyCharm、VS Code、Node.js、Anaconda 等开发工具可通过软件中心自助安装。若软件中心无权限或安装失败，请提交终端支持工单并注明软件名称和版本。',
'software,pycharm,vscode,install,软件,安装,开发工具', 0.86),
('KA-DEV-001', 'device_issue', 'Windows 蓝屏与设备故障处理',
'1. 记录蓝屏错误码并拍照。\n2. 重启后检查 Windows Update。\n3. 备份桌面和项目文件。\n4. 若蓝屏重复出现或影响会议，提交 P1/P2 设备工单。',
'blue screen,laptop,device,windows,蓝屏,电脑,设备,故障', 0.88),
('KA-MAIL-001', 'account_mail', '企业邮箱登录异常处理',
'先确认账号未被锁定，再尝试重置密码。若 MFA 手机不可用，需要发起身份核验工单，由 IAM Support 处理。',
'mail,email,mfa,password,邮箱,密码,账号', 0.82);

INSERT IGNORE INTO it_tickets (
    ticket_id, employee_id, category, title, description, priority, ticket_status, assignee_group, assignee_user, source_channel
) VALUES
('IT202606110001', 'E1002', 'software_install', '安装 PyCharm 专业版', '销售工程演示环境需要 PyCharm 专业版。', 'P3', 'resolved', 'Endpoint Support', 'IT2001', 'manual'),
('IT202606110002', 'E1003', 'device_issue', '电脑频繁蓝屏', '财务结账期间电脑蓝屏，影响报表处理。', 'P1', 'in_progress', 'Device Support', 'IT2002', 'manual');

INSERT IGNORE INTO it_ticket_events (
    ticket_id, event_type, event_content, operator_id
) VALUES
('IT202606110001', 'created', '用户提交软件安装请求。', 'E1002'),
('IT202606110001', 'resolved', '已通过软件中心授权安装。', 'IT2001'),
('IT202606110002', 'created', '用户提交设备故障请求。', 'E1003'),
('IT202606110002', 'assigned', '已分配给终端设备组。', 'IT2002');
