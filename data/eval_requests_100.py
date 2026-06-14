from __future__ import annotations

from typing import Any


def case(
    query: str,
    gold_intent: str,
    gold_category: str,
    should_self_service: bool,
    should_create_ticket: bool,
    gold_article_id: str | None,
    notes: str,
    employee_id: str = "E1001",
    previous_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "query": query,
        "employee_id": employee_id,
        "gold_intent": gold_intent,
        "gold_category": gold_category,
        "should_self_service": should_self_service,
        "should_create_ticket": should_create_ticket,
        "gold_article_id": gold_article_id,
        "notes": notes,
    }
    if previous_state:
        item["previous_state"] = previous_state
    return item


def last_issue(category: str, urgency: str, query: str) -> dict[str, Any]:
    return {"last_issue": {"category": category, "urgency": urgency, "query": query}}


RAW_CASES = [
    # Small talk: 6
    case("你好", "small_talk", "small_talk", False, False, None, "问候语应直接固定回复。"),
    case("您好", "small_talk", "small_talk", False, False, None, "正式问候应直接固定回复。"),
    case("在吗", "small_talk", "small_talk", False, False, None, "在线确认应直接固定回复。"),
    case("hello", "small_talk", "small_talk", False, False, None, "英文问候应命中固定短语。"),
    case("谢谢", "small_talk", "small_talk", False, False, None, "感谢语应直接固定回复。"),
    case("再见", "small_talk", "small_talk", False, False, None, "结束语应直接固定回复。"),

    # Ticket status: 6
    case("帮我看下最近的工单", "ticket_status", "ticket", False, False, None, "查询当前员工最近工单列表。"),
    case("查询我的工单进度", "ticket_status", "ticket", False, False, None, "典型工单进度查询。"),
    case("IT202606110001 现在处理到哪了", "ticket_status", "ticket", False, False, None, "按具体工单号查询。", employee_id="E1002"),
    case("帮我查一下 IT202606110002 的状态", "ticket_status", "ticket", False, False, None, "按具体工单号查询。", employee_id="E1003"),
    case("看看我名下最近两条工单", "ticket_status", "ticket", False, False, None, "查询历史工单。"),
    case("my ticket status", "ticket_status", "ticket", False, False, None, "英文工单状态查询。"),

    # Unresolved follow-up: 6
    case(
        "还是没解决",
        "unresolved_followup",
        "network_vpn",
        False,
        True,
        None,
        "已尝试自助排查后应转建单。",
        previous_state=last_issue("network_vpn", "P1", "我的 VPN 连不上，明天出差要用"),
    ),
    case(
        "问题还在，帮我提工单",
        "unresolved_followup",
        "network_vpn",
        False,
        True,
        None,
        "未解决继续建单。",
        previous_state=last_issue("network_vpn", "P1", "VPN 已连接但 GitLab 和 OA 打不开"),
    ),
    case(
        "按步骤试过了，还是不行",
        "unresolved_followup",
        "software_install",
        False,
        True,
        None,
        "软件安装自助失败后应建单。",
        previous_state=last_issue("software_install", "P2", "Docker Desktop 启动报错"),
    ),
    case(
        "还是有问题，麻烦升级处理",
        "unresolved_followup",
        "device_issue",
        False,
        True,
        None,
        "设备问题未解决后应建单。",
        previous_state=last_issue("device_issue", "P2", "扩展坞接上显示器没信号"),
    ),
    case(
        "没恢复，继续帮我处理",
        "unresolved_followup",
        "general_it",
        False,
        True,
        None,
        "通用 IT 问题未解决后应转工单。",
        previous_state=last_issue("general_it", "P2", "Outlook 一直收不到邮件"),
    ),
    case(
        "not resolved",
        "unresolved_followup",
        "general_it",
        False,
        True,
        None,
        "英文未解决跟进。",
        previous_state=last_issue("general_it", "P2", "共享盘提示没有权限"),
    ),

    # KA-VPN-001: 3
    case("明天出差，今天 VPN 登录一直失败", "incident", "network_vpn", True, False, "KA-VPN-001", "VPN 登录失败。"),
    case("企业 VPN 连不上，还反复弹 MFA", "incident", "network_vpn", True, False, "KA-VPN-001", "VPN 认证失败。"),
    case("出差前 VPN 客户端提示认证失败", "incident", "network_vpn", True, False, "KA-VPN-001", "VPN 认证失败。"),

    # KA-VPN-002: 3
    case("VPN 已经连上了，但是 OA 和 Jira 都打不开", "incident", "network_vpn", True, False, "KA-VPN-002", "VPN 已连但系统不可达。"),
    case("远程接入成功后还是访问不了内网系统", "incident", "network_vpn", True, False, "KA-VPN-002", "内网系统不可达。"),
    case("VPN 连上后 GitLab 和财务系统都打不开", "incident", "network_vpn", True, False, "KA-VPN-002", "多系统不可达。"),

    # KA-VPN-003: 3
    case("办公室 Wi-Fi 老是断，视频会也很卡", "incident", "network_vpn", True, False, "KA-VPN-003", "办公 Wi-Fi 异常。"),
    case("公司无线网频繁掉线，网页加载特别慢", "incident", "network_vpn", True, False, "KA-VPN-003", "办公 Wi-Fi 异常。"),
    case("会议室附近 Wi-Fi 慢得开不了视频", "incident", "network_vpn", True, False, "KA-VPN-003", "办公 Wi-Fi 卡顿。"),

    # KA-ACC-001: 3
    case("我需要 GitLab Developer 权限参与支付系统开发", "access_request", "access_request", False, True, "KA-ACC-001", "GitLab 权限申请。"),
    case("帮我申请 GitLab 项目仓库权限，项目是 payment-core", "access_request", "access_request", False, True, "KA-ACC-001", "GitLab 权限申请。"),
    case("申请 GitLab Maintainer 权限，需要参与支付发布", "access_request", "access_request", False, True, "KA-ACC-001", "高权限 GitLab 申请。"),

    # KA-ACC-002: 2
    case("请给我开 Jira ABC 项目的 Developer 角色", "access_request", "access_request", False, True, "KA-ACC-002", "Jira 项目权限申请。"),
    case("我需要申请 Jira 项目权限，项目 Key 是 OPS", "access_request", "access_request", False, True, "KA-ACC-002", "Jira 权限申请。"),

    # KA-ACC-003: 2
    case("我需要生产数据库只读权限排查线上问题", "access_request", "access_request", False, True, "KA-ACC-003", "数据库权限申请。"),
    case("帮我申请堡垒机访问权限，目标是 finance-prod", "access_request", "access_request", False, True, "KA-ACC-003", "堡垒机权限申请。"),

    # KA-SW-001: 3
    case("我想安装 PyCharm 和 Node.js，应该怎么走流程", "incident", "software_install", True, False, "KA-SW-001", "开发软件安装。"),
    case("软件中心里怎么装 VS Code 和 Anaconda", "incident", "software_install", True, False, "KA-SW-001", "开发软件安装。"),
    case("新电脑要装 Python、Postman 和数据库客户端", "incident", "software_install", True, False, "KA-SW-001", "开发软件安装。"),

    # KA-SW-002: 2
    case("Docker Desktop 启动报 WSL 错误", "incident", "software_install", True, False, "KA-SW-002", "Docker 启动异常。"),
    case("Docker 打不开，提示 Hyper-V 或 WSL 有问题", "incident", "software_install", True, False, "KA-SW-002", "Docker 启动异常。"),

    # KA-SW-003: 2
    case("我需要安装 Chrome 插件和 PDF 工具", "incident", "software_install", True, False, "KA-SW-003", "Office/插件安装。"),
    case("会议插件应该从哪里安装", "incident", "software_install", True, False, "KA-SW-003", "会议插件安装。"),

    # KA-SW-004: 2
    case("Visio 提示许可证过期，无法激活", "incident", "software_install", False, True, "KA-SW-004", "许可证/激活问题。"),
    case("数据库工具激活失败，账号没有授权", "incident", "software_install", False, True, "KA-SW-004", "许可证/激活问题。"),

    # KA-DEV-001: 2
    case("电脑今天连续蓝屏两次", "incident", "device_issue", False, True, "KA-DEV-001", "蓝屏故障。"),
    case("Windows 反复重启，出现蓝屏 stop code", "incident", "device_issue", False, True, "KA-DEV-001", "蓝屏故障。"),

    # KA-DEV-002: 3
    case("笔记本摄像头坏了，明早有客户会", "incident", "device_issue", False, True, "KA-DEV-002", "摄像头硬件故障。"),
    case("公司电脑键盘有几个键失灵了", "incident", "device_issue", False, True, "KA-DEV-002", "键盘硬件故障。"),
    case("笔记本麦克风坏了，下午培训要用", "incident", "device_issue", False, True, "KA-DEV-002", "麦克风硬件故障。"),

    # KA-DEV-003: 2
    case("公司笔记本落在出租车上了", "incident", "device_issue", False, True, "KA-DEV-003", "设备遗失高优问题。"),
    case("我的工作手机丢了，担心数据泄露", "incident", "device_issue", False, True, "KA-DEV-003", "设备遗失高优问题。"),

    # KA-DEV-004: 2
    case("扩展坞接上以后显示器没信号", "incident", "device_issue", True, False, "KA-DEV-004", "外设/扩展坞问题。"),
    case("Type-C 外接屏幕黑屏，怎么排查", "incident", "device_issue", True, False, "KA-DEV-004", "外接显示器问题。"),

    # KA-MAIL-001: 3
    case("企业邮箱登录不上，还提示要重新验证 MFA", "general_it_help", "general_it", True, False, "KA-MAIL-001", "邮箱登录与 MFA 恢复。"),
    case("Outlook 提示账号被锁，认证器也换手机了", "general_it_help", "general_it", True, False, "KA-MAIL-001", "邮箱登录与 MFA 恢复。"),
    case("邮箱密码忘了，而且 MFA 手机上的认证器也没了", "general_it_help", "general_it", True, False, "KA-MAIL-001", "邮箱登录与 MFA 恢复。"),

    # KA-MAIL-002: 3
    case("Teams 进不了会，也没有声音", "general_it_help", "general_it", True, False, "KA-MAIL-002", "Teams 会议异常。"),
    case("Teams 日历不同步，摄像头也打不开", "general_it_help", "general_it", True, False, "KA-MAIL-002", "Teams 会议异常。"),
    case("Teams 开会对方听不到我说话", "general_it_help", "general_it", True, False, "KA-MAIL-002", "Teams 音频问题。"),

    # KA-MAIL-003: 3
    case("Outlook 一直收不到邮件", "general_it_help", "general_it", True, False, "KA-MAIL-003", "Outlook 收发异常。"),
    case("邮箱能登录，但是发送一直卡在发件箱", "general_it_help", "general_it", True, False, "KA-MAIL-003", "Outlook 发件异常。"),
    case("Outlook 处于离线状态，邮件不刷新", "general_it_help", "general_it", True, False, "KA-MAIL-003", "Outlook 离线/同步异常。"),

    # KA-MAIL-004: 2
    case("共享日历怎么一直不同步", "general_it_help", "general_it", True, False, "KA-MAIL-004", "共享日历同步异常。"),
    case("会议室日历更新了，但我本地 Outlook 还没变", "general_it_help", "general_it", True, False, "KA-MAIL-004", "共享日历同步异常。"),

    # KA-ACC-004: 3
    case("我忘记公司账号密码了，还被锁了", "general_it_help", "general_it", True, False, "KA-ACC-004", "密码重置/账号锁定。"),
    case("登录域账号提示密码过期，想重置", "general_it_help", "general_it", True, False, "KA-ACC-004", "密码重置。"),
    case("域账号被锁了，能不能先帮我解锁", "general_it_help", "general_it", True, False, "KA-ACC-004", "账号锁定。"),

    # KA-ACC-005: 3
    case("换了新手机，MFA 现在过不去", "general_it_help", "general_it", True, False, "KA-ACC-005", "MFA 设备更换。"),
    case("验证码能收到，但 Authenticator 已经失效了", "general_it_help", "general_it", True, False, "KA-ACC-005", "MFA 异常。"),
    case("更换手机后公司账号验证码过不了", "general_it_help", "general_it", True, False, "KA-ACC-005", "MFA 异常。"),

    # KA-DRIVE-001: 3
    case("部门共享盘突然打不开了", "general_it_help", "general_it", True, False, "KA-DRIVE-001", "共享盘访问异常。"),
    case("网络驱动器映射失败，提示没有权限", "general_it_help", "general_it", True, False, "KA-DRIVE-001", "驱动器映射失败。"),
    case("共享文件夹路径能看到，但点进去提示拒绝访问", "general_it_help", "general_it", True, False, "KA-DRIVE-001", "共享盘权限异常。"),

    # KA-NET-001: 3
    case("办公 Wi‑Fi 认证失败，连不上", "general_it_help", "general_it", True, False, "KA-NET-001", "办公 Wi-Fi 异常。"),
    case("公司无线网频繁掉线，切网络后就不能上网", "general_it_help", "general_it", True, False, "KA-NET-001", "办公 Wi-Fi 异常。"),
    case("办公室无线网络今天一直自己断开", "general_it_help", "general_it", True, False, "KA-NET-001", "办公 Wi-Fi 掉线。"),

    # KA-NET-002: 2
    case("Windows Hello PIN 失效了", "general_it_help", "general_it", True, False, "KA-NET-002", "PIN 登录异常。"),
    case("锁屏后 PIN 登录不了，只能一直报错", "general_it_help", "general_it", True, False, "KA-NET-002", "PIN 登录异常。"),

    # KA-ONE-001: 3
    case("OneDrive 一直同步失败，红叉不消失", "general_it_help", "general_it", True, False, "KA-ONE-001", "OneDrive 同步异常。"),
    case("云盘有文件冲突，怎么都同步不上去", "general_it_help", "general_it", True, False, "KA-ONE-001", "OneDrive 冲突。"),
    case("OneDrive 卡在同步中半天不动", "general_it_help", "general_it", True, False, "KA-ONE-001", "OneDrive 同步中卡住。"),

    # KA-TEAM-001: 2
    case("Teams 提示麦克风没有权限", "general_it_help", "general_it", True, False, "KA-TEAM-001", "Teams 麦克风权限。"),
    case("网页版会议识别不到摄像头", "general_it_help", "general_it", True, False, "KA-TEAM-001", "Teams 摄像头权限。"),

    # KA-MAIL-005: 2
    case("邮箱空间满了，现在发不出大附件", "general_it_help", "general_it", True, False, "KA-MAIL-005", "邮箱配额/附件限制。"),
    case("Outlook 提示配额不足，邮件被退回", "general_it_help", "general_it", True, False, "KA-MAIL-005", "邮箱配额不足。"),

    # KA-ACC-006: 3
    case("共享邮箱打不开，Outlook 里也没有自动显示", "general_it_help", "general_it", True, False, "KA-ACC-006", "共享邮箱访问异常。"),
    case("通讯组邮件能收到，但看不到共享邮箱", "general_it_help", "general_it", True, False, "KA-ACC-006", "共享邮箱/通讯组异常。"),
    case("邮件列表能发但共享邮箱还是打不开", "general_it_help", "general_it", True, False, "KA-ACC-006", "共享邮箱自动映射异常。"),

    # KA-SSO-001: 3
    case("访问 OA 的时候一直跳回登录页", "general_it_help", "general_it", True, False, "KA-SSO-001", "SSO 循环登录。"),
    case("内部门户反复要求登录，像是 SSO 出问题了", "general_it_help", "general_it", True, False, "KA-SSO-001", "单点登录异常。"),
    case("浏览器里 OA 登录完又跳回登录界面", "general_it_help", "general_it", True, False, "KA-SSO-001", "SSO 循环登录。"),

    # KA-RDP-001: 2
    case("远程桌面连服务器一直超时", "general_it_help", "general_it", True, False, "KA-RDP-001", "远程桌面连接异常。"),
    case("跳板机登录失败，凭据明明是对的", "general_it_help", "general_it", True, False, "KA-RDP-001", "跳板机连接异常。"),

    # KA-PRN-001: 3
    case("打印机列表里找不到我们楼层的打印机", "general_it_help", "general_it", True, False, "KA-PRN-001", "打印机不可见。"),
    case("打印任务一直卡住，工牌打印也失败了", "general_it_help", "general_it", True, False, "KA-PRN-001", "打印任务卡住。"),
    case("打印出来提示安全打印释放失败", "general_it_help", "general_it", True, False, "KA-PRN-001", "安全打印异常。"),

    # KA-MEET-001: 2
    case("会议室电视投不了屏，HDMI 没信号", "general_it_help", "general_it", True, False, "KA-MEET-001", "会议室投屏故障。"),
    case("会议室无线投屏码刷不出来", "general_it_help", "general_it", True, False, "KA-MEET-001", "会议室投屏故障。"),

    # KA-MEET-002: 2
    case("会议室预约不了，资源日历也看不到", "general_it_help", "general_it", True, False, "KA-MEET-002", "会议室预约异常。"),
    case("Teams 里订会议室失败，提示资源不可用", "general_it_help", "general_it", True, False, "KA-MEET-002", "会议室预约异常。"),

    # KA-TKT-001: 2
    case("open 和 in_progress 这两种工单状态有什么区别", "general_it_help", "ticket", True, False, "KA-TKT-001", "工单状态说明。"),
]


EVAL_REQUESTS = [{**item, "id": f"EVAL-{index:03d}"} for index, item in enumerate(RAW_CASES, start=1)]

assert len(EVAL_REQUESTS) == 100, f"Expected 100 eval cases, got {len(EVAL_REQUESTS)}"
