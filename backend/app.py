"""游戏推广 OA 数据统计系统 - 后端服务。"""

import json
import os
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal
from functools import wraps
from pathlib import Path
from secrets import token_hex
from uuid import uuid4

from flask import Flask, jsonify, request, send_from_directory, session
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
DATA_DIR = Path(os.environ.get("OA_DATA_DIR", BASE_DIR / "data"))
RECORD_FILE = DATA_DIR / "reward_penalty_records.json"
PLAYER_RECHARGE_FILE = DATA_DIR / "player_recharge_records.json"
ADMIN_USER_FILE = DATA_DIR / "admin_users.json"

app = Flask(__name__)
app.secret_key = os.environ.get("OA_SECRET_KEY") or "oa-local-session-" + token_hex(16)
CORS(app)


# ==============================
# 基础配置区：使用者主要修改这里
# ==============================

# 数据源切换位置：
# mock  = 使用模拟数据，适合首次运行和演示
# mysql = 使用 MySQL 数据库直连
# api   = 使用游戏后台 HTTP API
DATA_SOURCE = "mock"

# 奖励/乐捐导入密钥修改位置：
# 调用 POST /api/rewards 或 POST /api/penalties 时，需要在请求头 X-Import-Secret 中传入这个值。
IMPORT_SECRET = os.environ.get("OA_IMPORT_SECRET", "change-me")

# 管理端默认账号：首次启动时会写入 data/admin_users.json。
DEFAULT_ADMIN_USERNAME = os.environ.get("OA_ADMIN_USERNAME", "admin")
DEFAULT_ADMIN_PASSWORD = os.environ.get("OA_ADMIN_PASSWORD", "admin123456")

# 游戏数据库连接配置位置：启用 DATA_SOURCE = "mysql" 后修改这里
MYSQL_CONFIG = {
    "host": "127.0.0.1",
    "port": 3306,
    "user": "root",
    "password": "123456",
    "database": "game_db",
    "charset": "utf8mb4",
}

# 游戏后台 API 地址配置位置：启用 DATA_SOURCE = "api" 后修改这里
GAME_API_URL = "http://127.0.0.1:8000/api/recharge/statistics"

# 单星金额修改位置：当前规则为每累计充值 5000 元 = 1 颗星
STAR_AMOUNT = Decimal("5000")

# 段位规则修改位置：
# max_stars 为该段位最多容纳的星数；王者为 None，表示无上限。
RANK_RULES = [
    {"name": "青铜", "max_stars": 3},
    {"name": "白银", "max_stars": 4},
    {"name": "黄金", "max_stars": 5},
    {"name": "铂金", "max_stars": 5},
    {"name": "钻石", "max_stars": 5},
    {"name": "星耀", "max_stars": 5},
    {"name": "王者", "max_stars": None},
]

# 合法统计周期
VALID_PERIODS = {"day", "week", "month", "year"}

# 模拟员工基础数据：真实接入数据库/API 后，可以由真实数据源返回员工信息。
MOCK_EMPLOYEES = [
    {"employee_id": "E1001", "employee_name": "张伟", "base_amount": Decimal("168000")},
    {"employee_id": "E1002", "employee_name": "李娜", "base_amount": Decimal("126500")},
    {"employee_id": "E1003", "employee_name": "王强", "base_amount": Decimal("98500")},
    {"employee_id": "E1004", "employee_name": "赵敏", "base_amount": Decimal("73500")},
    {"employee_id": "E1005", "employee_name": "陈磊", "base_amount": Decimal("43000")},
    {"employee_id": "E1006", "employee_name": "刘洋", "base_amount": Decimal("15500")},
]

DEFAULT_RECORDS = {
    "rewards": [
        {
            "id": "demo-reward-1",
            "employee_id": "E1001",
            "employee_name": "张伟",
            "amount": 300.0,
            "reason": "新玩家首充达标",
            "player": "玩家A001",
            "occurred_at": "2026-05-31 10:20:00",
            "remark": "新玩家进入游戏充值 1000 元，手动录入奖金。",
            "created_at": "2026-05-31 10:20:00",
        },
        {
            "id": "demo-reward-2",
            "employee_id": "E1002",
            "employee_name": "李娜",
            "amount": 180.0,
            "reason": "重点玩家回访成功",
            "player": "玩家B018",
            "occurred_at": "2026-05-31 11:05:00",
            "remark": "回访后产生充值，奖励手动录入。",
            "created_at": "2026-05-31 11:05:00",
        },
    ],
    "penalties": [
        {
            "id": "demo-penalty-1",
            "employee_id": "E1003",
            "employee_name": "王强",
            "amount": 20.0,
            "behavior": "乱丢垃圾",
            "reason": "办公区域不良行为乐捐",
            "occurred_at": "2026-05-31 09:40:00",
            "remark": "示例记录，可后续通过接口导入真实数据。",
            "created_at": "2026-05-31 09:40:00",
        }
    ],
}

DEFAULT_PLAYER_RECHARGES = [
    {
        "id": "demo-recharge-1",
        "player_name": "战神小明",
        "server_name": "一区-凌霄",
        "employee_id": "E1001",
        "employee_name": "张伟",
        "amount": 1000.0,
        "occurred_at": "2026-05-31 10:15:00",
        "remark": "示例玩家充值记录，可在管理端修改或删除。",
        "created_at": "2026-05-31 10:15:00",
        "updated_at": "2026-05-31 10:15:00",
    },
    {
        "id": "demo-recharge-2",
        "player_name": "法师阿月",
        "server_name": "二区-星河",
        "employee_id": "E1002",
        "employee_name": "李娜",
        "amount": 2600.0,
        "occurred_at": "2026-05-31 11:30:00",
        "remark": "示例玩家充值记录。",
        "created_at": "2026-05-31 11:30:00",
        "updated_at": "2026-05-31 11:30:00",
    },
]


def format_datetime(value):
    """将 datetime 对象格式化为标准时间字符串。"""
    return value.strftime("%Y-%m-%d %H:%M:%S")


def get_period_range(period):
    """
    根据传入周期计算开始时间和结束时间。

    参数：
        period: day/week/month/year

    返回：
        (开始时间字符串, 结束时间字符串)
    """
    now = datetime.now()

    if period == "day":
        start_time = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_time = now.replace(hour=23, minute=59, second=59, microsecond=0)
    elif period == "week":
        # weekday(): 周一为 0，周日为 6
        start_time = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        end_time = start_time + timedelta(days=6, hours=23, minutes=59, seconds=59)
    elif period == "month":
        start_time = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if now.month == 12:
            next_month = now.replace(
                year=now.year + 1,
                month=1,
                day=1,
                hour=0,
                minute=0,
                second=0,
                microsecond=0,
            )
        else:
            next_month = now.replace(
                month=now.month + 1,
                day=1,
                hour=0,
                minute=0,
                second=0,
                microsecond=0,
            )
        end_time = next_month - timedelta(seconds=1)
    elif period == "year":
        start_time = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        end_time = now.replace(month=12, day=31, hour=23, minute=59, second=59, microsecond=0)
    else:
        raise ValueError("不支持的统计周期")

    return format_datetime(start_time), format_datetime(end_time)


def calculate_rank(total_amount):
    """
    根据总充值金额计算段位、当前星级、总星数。

    核心规则：
    1. 每累计充值 5000 元 = 1 颗星。
    2. 总星数向下取整。
    3. 从青铜开始逐级扣减，超过当前段位上限自动晋升。
    4. 王者段位星数无上限。
    """
    amount = Decimal(str(total_amount))
    total_stars = int(amount // STAR_AMOUNT)
    remaining_stars = total_stars

    for rank_rule in RANK_RULES:
        max_stars = rank_rule["max_stars"]

        if max_stars is None:
            return {
                "rank_name": rank_rule["name"],
                "current_stars": remaining_stars,
                "total_stars": total_stars,
            }

        if remaining_stars < max_stars:
            return {
                "rank_name": rank_rule["name"],
                "current_stars": remaining_stars,
                "total_stars": total_stars,
            }

        remaining_stars -= max_stars

    # 理论上不会走到这里，保底返回王者
    return {
        "rank_name": "王者",
        "current_stars": remaining_stars,
        "total_stars": total_stars,
    }


def ensure_record_file():
    """确保奖励/乐捐 JSON 数据文件存在。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not RECORD_FILE.exists():
        save_records(deepcopy(DEFAULT_RECORDS))


def load_records():
    """读取奖励/乐捐记录。"""
    ensure_record_file()
    with RECORD_FILE.open("r", encoding="utf-8-sig") as file:
        data = json.load(file)

    data.setdefault("rewards", [])
    data.setdefault("penalties", [])
    return data


def save_records(data):
    """写入奖励/乐捐记录。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with RECORD_FILE.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def ensure_player_recharge_file():
    """确保玩家充值 JSON 数据文件存在。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not PLAYER_RECHARGE_FILE.exists():
        save_player_recharges(deepcopy(DEFAULT_PLAYER_RECHARGES))


def load_player_recharges():
    """读取玩家充值记录。"""
    ensure_player_recharge_file()
    with PLAYER_RECHARGE_FILE.open("r", encoding="utf-8-sig") as file:
        data = json.load(file)

    if isinstance(data, dict):
        data = data.get("records", [])
    if not isinstance(data, list):
        data = []
    return data


def save_player_recharges(records):
    """写入玩家充值记录。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with PLAYER_RECHARGE_FILE.open("w", encoding="utf-8") as file:
        json.dump(records, file, ensure_ascii=False, indent=2)


def ensure_admin_user_file():
    """确保管理员账号文件存在，默认密码仅用于首次初始化。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if ADMIN_USER_FILE.exists():
        return

    users = [
        {
            "username": DEFAULT_ADMIN_USERNAME,
            "password_hash": generate_password_hash(DEFAULT_ADMIN_PASSWORD),
            "role": "admin",
            "created_at": now_string(),
        }
    ]
    save_admin_users(users)


def load_admin_users():
    """读取管理员账号。"""
    ensure_admin_user_file()
    with ADMIN_USER_FILE.open("r", encoding="utf-8-sig") as file:
        users = json.load(file)
    return users if isinstance(users, list) else []


def save_admin_users(users):
    """写入管理员账号。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with ADMIN_USER_FILE.open("w", encoding="utf-8") as file:
        json.dump(users, file, ensure_ascii=False, indent=2)


def get_admin_user(username):
    """按用户名查找管理员账号。"""
    username = str(username or "").strip()
    return next((user for user in load_admin_users() if user.get("username") == username), None)


def current_admin_user():
    """返回当前登录管理员。"""
    username = session.get("admin_username")
    if not username:
        return None
    user = get_admin_user(username)
    if not user:
        session.clear()
        return None
    return {"username": user["username"], "role": user.get("role", "admin")}


def require_admin(function):
    """管理端接口登录校验。"""
    @wraps(function)
    def wrapper(*args, **kwargs):
        user = current_admin_user()
        if not user:
            return jsonify({"code": 401, "message": "请先登录管理端", "data": None}), 401
        return function(*args, **kwargs)

    return wrapper


def decimal_amount(value):
    """将金额安全转换为 Decimal。"""
    return Decimal(str(value or 0))


def parse_amount(value):
    """校验并转换接口传入的金额。"""
    try:
        amount = decimal_amount(value)
    except Exception as error:
        raise ValueError("金额格式不正确") from error

    if amount <= 0:
        raise ValueError("金额必须大于 0")

    return float(amount)


def normalize_datetime(value):
    """把 datetime-local 或标准时间字符串统一成页面展示格式。"""
    text = str(value or "").strip()
    if not text:
        return now_string()

    if "T" in text:
        text = text.replace("T", " ")
    if len(text) == 16:
        text = f"{text}:00"

    try:
        datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError as error:
        raise ValueError("时间格式不正确，请使用页面上的时间选择器") from error

    return text


def now_string():
    """返回当前时间字符串。"""
    return format_datetime(datetime.now())


def check_import_secret():
    """校验奖励/乐捐导入密钥。"""
    secret = request.headers.get("X-Import-Secret") or request.args.get("secret")
    return secret == IMPORT_SECRET


def get_employee_name_map():
    """从模拟员工和当前数据源中收集员工姓名，方便导入记录时补全姓名。"""
    name_map = {item["employee_id"]: item["employee_name"] for item in MOCK_EMPLOYEES}
    for item in load_player_recharges():
        employee_id = str(item.get("employee_id", ""))
        if employee_id:
            name_map[employee_id] = item.get("employee_name") or employee_id
    try:
        start_time, end_time = get_period_range("year")
        for item in fetch_recharge_data(start_time, end_time):
            employee_id = str(item.get("employee_id", ""))
            if employee_id:
                name_map[employee_id] = item.get("employee_name", employee_id)
    except Exception:
        pass

    return name_map


def merge_manual_recharges(raw_data, start_time, end_time):
    """把管理端录入的玩家充值并入员工周期流水。"""
    merged = {}
    for item in raw_data:
        employee_id = str(item.get("employee_id", ""))
        if not employee_id:
            continue

        bucket = merged.setdefault(
            employee_id,
            {
                "employee_id": employee_id,
                "employee_name": item.get("employee_name") or employee_id,
                "total_amount": Decimal("0"),
            },
        )
        bucket["total_amount"] += decimal_amount(item.get("total_amount"))
        if item.get("employee_name"):
            bucket["employee_name"] = item.get("employee_name")

    start_dt = datetime.strptime(start_time, "%Y-%m-%d %H:%M:%S")
    end_dt = datetime.strptime(end_time, "%Y-%m-%d %H:%M:%S")
    for record in load_player_recharges():
        try:
            occurred_at = datetime.strptime(record.get("occurred_at", ""), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if occurred_at < start_dt or occurred_at > end_dt:
            continue

        employee_id = str(record.get("employee_id", ""))
        if not employee_id:
            continue

        bucket = merged.setdefault(
            employee_id,
            {
                "employee_id": employee_id,
                "employee_name": record.get("employee_name") or employee_id,
                "total_amount": Decimal("0"),
            },
        )
        bucket["total_amount"] += decimal_amount(record.get("amount"))
        if record.get("employee_name"):
            bucket["employee_name"] = record.get("employee_name")

    return [
        {
            "employee_id": item["employee_id"],
            "employee_name": item["employee_name"],
            "total_amount": float(item["total_amount"]),
        }
        for item in merged.values()
    ]


def build_player_recharge_rank():
    """按玩家历史总充值金额生成玩家排行榜。"""
    players = {}
    for record in load_player_recharges():
        player_name = str(record.get("player_name", "")).strip()
        server_name = str(record.get("server_name", "")).strip()
        if not player_name:
            continue

        key = (player_name, server_name)
        bucket = players.setdefault(
            key,
            {
                "player_name": player_name,
                "server_name": server_name,
                "employee_id": record.get("employee_id") or "",
                "employee_name": record.get("employee_name") or "",
                "total_amount": Decimal("0"),
                "recharge_count": 0,
                "last_recharge_at": "",
            },
        )
        bucket["total_amount"] += decimal_amount(record.get("amount"))
        bucket["recharge_count"] += 1
        if record.get("employee_id"):
            bucket["employee_id"] = record.get("employee_id")
        if record.get("employee_name"):
            bucket["employee_name"] = record.get("employee_name")
        if str(record.get("occurred_at", "")) > bucket["last_recharge_at"]:
            bucket["last_recharge_at"] = record.get("occurred_at", "")

    sorted_players = sorted(players.values(), key=lambda item: item["total_amount"], reverse=True)
    return [
        {
            "rank": index,
            "player_name": item["player_name"],
            "server_name": item["server_name"],
            "employee_id": item["employee_id"],
            "employee_name": item["employee_name"],
            "total_amount": float(item["total_amount"]),
            "recharge_count": item["recharge_count"],
            "last_recharge_at": item["last_recharge_at"],
        }
        for index, item in enumerate(sorted_players, start=1)
    ]


def get_record_by_id(records, record_id):
    return next((record for record in records if str(record.get("id")) == str(record_id)), None)


def get_employee_finance(employee_id=None):
    """汇总员工奖励、乐捐和净奖励。"""
    records = load_records()
    finance = {}

    for reward in records["rewards"]:
        item_employee_id = str(reward.get("employee_id", ""))
        if employee_id and item_employee_id.lower() != str(employee_id).lower():
            continue

        bucket = finance.setdefault(
            item_employee_id,
            {
                "employee_id": item_employee_id,
                "employee_name": reward.get("employee_name", item_employee_id),
                "reward_total": 0.0,
                "penalty_total": 0.0,
                "net_reward": 0.0,
                "rewards": [],
                "penalties": [],
            },
        )
        bucket["reward_total"] += float(reward.get("amount") or 0)
        bucket["rewards"].append(reward)

    for penalty in records["penalties"]:
        item_employee_id = str(penalty.get("employee_id", ""))
        if employee_id and item_employee_id.lower() != str(employee_id).lower():
            continue

        bucket = finance.setdefault(
            item_employee_id,
            {
                "employee_id": item_employee_id,
                "employee_name": penalty.get("employee_name", item_employee_id),
                "reward_total": 0.0,
                "penalty_total": 0.0,
                "net_reward": 0.0,
                "rewards": [],
                "penalties": [],
            },
        )
        bucket["penalty_total"] += float(penalty.get("amount") or 0)
        bucket["penalties"].append(penalty)

    for item in finance.values():
        item["reward_total"] = round(item["reward_total"], 2)
        item["penalty_total"] = round(item["penalty_total"], 2)
        item["net_reward"] = round(item["reward_total"] - item["penalty_total"], 2)
        item["rewards"] = sorted(item["rewards"], key=lambda row: row.get("occurred_at", ""), reverse=True)
        item["penalties"] = sorted(item["penalties"], key=lambda row: row.get("occurred_at", ""), reverse=True)

    if employee_id:
        key = next((key for key in finance if key.lower() == str(employee_id).lower()), str(employee_id))
        return finance.get(
            key,
            {
                "employee_id": str(employee_id),
                "employee_name": get_employee_name_map().get(str(employee_id), str(employee_id)),
                "reward_total": 0.0,
                "penalty_total": 0.0,
                "net_reward": 0.0,
                "rewards": [],
                "penalties": [],
            },
        )

    return finance


def fetch_mock_data(start_time, end_time):
    """
    模拟数据拉取函数。

    首次部署时默认使用它，确保没有游戏数据库、没有游戏后台 API 时也能看到页面效果。
    start_time/end_time 参数保留，是为了和真实数据源函数保持统一调用方式。
    """
    start_dt = datetime.strptime(start_time, "%Y-%m-%d %H:%M:%S")
    end_dt = datetime.strptime(end_time, "%Y-%m-%d %H:%M:%S")
    days = max((end_dt.date() - start_dt.date()).days + 1, 1)

    # 按周期天数放大模拟金额，切换日/周/月/年时能看到明显差异。
    if days >= 300:
        multiplier = Decimal("8")
    elif days >= 28:
        multiplier = Decimal("3")
    elif days >= 7:
        multiplier = Decimal("1.6")
    else:
        multiplier = Decimal("1")

    return [
        {
            "employee_id": row["employee_id"],
            "employee_name": row["employee_name"],
            "total_amount": float(row["base_amount"] * multiplier),
        }
        for row in MOCK_EMPLOYEES
    ]


def fetch_all_time_data():
    """
    获取全历史总业绩数据。

    真实接入时，如果数据库/API 支持全历史汇总，可在这里替换为真实查询。
    当前模拟数据使用“年业绩”作为全历史示例数据，保证段位不随日/周/月切换变化。
    """
    if DATA_SOURCE == "mock":
        raw_data = [
            {
                "employee_id": row["employee_id"],
                "employee_name": row["employee_name"],
                "total_amount": float(row["base_amount"] * Decimal("8")),
            }
            for row in MOCK_EMPLOYEES
        ]
        for record in load_player_recharges():
            employee_id = str(record.get("employee_id", ""))
            if not employee_id:
                continue
            existing = next((item for item in raw_data if item["employee_id"] == employee_id), None)
            if existing:
                existing["total_amount"] += float(record.get("amount") or 0)
                existing["employee_name"] = record.get("employee_name") or existing["employee_name"]
            else:
                raw_data.append(
                    {
                        "employee_id": employee_id,
                        "employee_name": record.get("employee_name") or employee_id,
                        "total_amount": float(record.get("amount") or 0),
                    }
                )
        return raw_data

    raw_data = fetch_recharge_data("1970-01-01 00:00:00", "2999-12-31 23:59:59")
    return merge_manual_recharges(raw_data, "1970-01-01 00:00:00", "2999-12-31 23:59:59")


def fetch_mysql_data(start_time, end_time):
    """
    方案 1：MySQL 直连数据拉取函数。

    注意：
    下面 SQL 使用的是示例表名和字段名。
    接入真实游戏数据库时，请按实际表结构修改：
    - recharge_orders：充值订单表
    - promoter_id：推广员工 ID
    - promoter_name：推广员工姓名
    - amount：充值金额
    - pay_time：支付成功时间
    - status：订单状态
    """
    import pymysql

    connection = pymysql.connect(**MYSQL_CONFIG)
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            sql = """
                SELECT
                    promoter_id AS employee_id,
                    promoter_name AS employee_name,
                    SUM(amount) AS total_amount
                FROM recharge_orders
                WHERE pay_time BETWEEN %s AND %s
                  AND status = 'success'
                GROUP BY promoter_id, promoter_name
            """
            cursor.execute(sql, (start_time, end_time))
            return cursor.fetchall()
    finally:
        connection.close()


def fetch_api_data(start_time, end_time):
    """
    方案 2：HTTP API 数据拉取函数。

    注意：
    真实接口返回格式未知，这里按常见结构示例处理：
    {
        "code": 200,
        "data": [
            {"employee_id": "E1001", "employee_name": "张伟", "total_amount": 10000}
        ]
    }
    如果你的游戏后台字段不同，请在这里做字段适配。
    """
    import requests

    response = requests.get(
        GAME_API_URL,
        params={"start_time": start_time, "end_time": end_time},
        timeout=10,
    )
    response.raise_for_status()
    result = response.json()

    if isinstance(result, dict):
        return result.get("data", [])

    # 如果真实接口直接返回列表，也兼容处理。
    if isinstance(result, list):
        return result

    return []


def fetch_recharge_data(start_time, end_time):
    """根据 DATA_SOURCE 配置选择对应的数据拉取方式。"""
    if DATA_SOURCE == "mysql":
        return fetch_mysql_data(start_time, end_time)

    if DATA_SOURCE == "api":
        return fetch_api_data(start_time, end_time)

    return fetch_mock_data(start_time, end_time)


def build_rank_list(raw_data):
    """
    将原始员工流水数据转换为排行榜数据。

    排序规则：
    按总充值金额从高到低排序，并自动生成排名序号。
    """
    sorted_data = sorted(
        raw_data,
        key=lambda item: Decimal(str(item.get("total_amount") or 0)),
        reverse=True,
    )

    all_time_map = {}
    for item in fetch_all_time_data():
        employee_id = str(item.get("employee_id", ""))
        total_amount = decimal_amount(item.get("total_amount"))
        rank_info = calculate_rank(total_amount)
        all_time_map[employee_id] = {
            "all_time_amount": float(total_amount),
            "highest_rank_name": rank_info["rank_name"],
            "highest_current_stars": rank_info["current_stars"],
            "highest_total_stars": rank_info["total_stars"],
        }

    finance_map = get_employee_finance()
    rank_list = []
    for index, item in enumerate(sorted_data, start=1):
        employee_id = str(item.get("employee_id", ""))
        total_amount = Decimal(str(item.get("total_amount") or 0))
        all_time = all_time_map.get(employee_id, {})
        finance = finance_map.get(
            employee_id,
            {
                "reward_total": 0.0,
                "penalty_total": 0.0,
                "net_reward": 0.0,
            },
        )

        rank_list.append(
            {
                "rank": index,
                "employee_id": employee_id,
                "employee_name": item.get("employee_name", "未命名员工"),
                "total_amount": float(total_amount),
                "rank_name": all_time.get("highest_rank_name", "青铜"),
                "current_stars": all_time.get("highest_current_stars", 0),
                "total_stars": all_time.get("highest_total_stars", 0),
                "all_time_amount": all_time.get("all_time_amount", float(total_amount)),
                "highest_rank_name": all_time.get("highest_rank_name", "青铜"),
                "highest_current_stars": all_time.get("highest_current_stars", 0),
                "highest_total_stars": all_time.get("highest_total_stars", 0),
                "reward_total": finance["reward_total"],
                "penalty_total": finance["penalty_total"],
                "net_reward": finance["net_reward"],
            }
        )

    return rank_list


def build_summary(rank_list):
    """生成首页顶部指标。"""
    return {
        "period_amount_total": round(sum(item["total_amount"] for item in rank_list), 2),
        "all_time_amount_total": round(sum(item["all_time_amount"] for item in rank_list), 2),
        "reward_total": round(sum(item["reward_total"] for item in rank_list), 2),
        "penalty_total": round(sum(item["penalty_total"] for item in rank_list), 2),
        "net_reward": round(sum(item["net_reward"] for item in rank_list), 2),
        "employee_count": len(rank_list),
        "updated_at": now_string(),
    }


@app.route("/api/rank/<period>", methods=["GET"])
def get_rank(period):
    """
    排行榜接口。

    请求示例：
        /api/rank/day
        /api/rank/week
        /api/rank/month
        /api/rank/year
    """
    if period not in VALID_PERIODS:
        return jsonify({"code": 400, "message": "统计周期只能是 day/week/month/year", "data": []}), 400

    try:
        start_time, end_time = get_period_range(period)
        raw_data = fetch_recharge_data(start_time, end_time)
        raw_data = merge_manual_recharges(raw_data, start_time, end_time)
        rank_list = build_rank_list(raw_data)
        return jsonify({"code": 200, "data": rank_list, "summary": build_summary(rank_list)})
    except Exception as error:
        # 生产环境可在这里接入日志系统，方便排查数据库或接口异常。
        return jsonify({"code": 500, "message": str(error), "data": []}), 500


@app.route("/api/employee/<employee_id>/<period>", methods=["GET"])
def get_employee_rank(employee_id, period):
    """
    员工个人业绩接口。

    用途：
    给每个员工生成自己的查看链接，只返回该员工在当前周期的业绩、排名和段位。
    """
    if period not in VALID_PERIODS:
        return jsonify({"code": 400, "message": "统计周期只能是 day/week/month/year", "data": None}), 400

    try:
        start_time, end_time = get_period_range(period)
        raw_data = fetch_recharge_data(start_time, end_time)
        raw_data = merge_manual_recharges(raw_data, start_time, end_time)
        rank_list = build_rank_list(raw_data)

        for employee in rank_list:
            if str(employee["employee_id"]).lower() == str(employee_id).lower():
                finance = get_employee_finance(employee_id)
                employee.update(
                    {
                        "reward_total": finance["reward_total"],
                        "penalty_total": finance["penalty_total"],
                        "net_reward": finance["net_reward"],
                        "rewards": finance["rewards"],
                        "penalties": finance["penalties"],
                    }
                )
                return jsonify({"code": 200, "data": employee})

        return jsonify({"code": 404, "message": "未找到该员工的业绩数据", "data": None}), 404
    except Exception as error:
        return jsonify({"code": 500, "message": str(error), "data": None}), 500


@app.route("/api/employee/<employee_id>/finance", methods=["GET"])
def get_employee_finance_api(employee_id):
    """查询员工奖励、乐捐和净奖励明细。"""
    return jsonify({"code": 200, "data": get_employee_finance(employee_id)})


@app.route("/api/auth/login", methods=["POST"])
def login_admin():
    """管理端登录。"""
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    user = get_admin_user(username)

    if not user or not check_password_hash(user.get("password_hash", ""), password):
        return jsonify({"code": 401, "message": "账号或密码不正确", "data": None}), 401

    session["admin_username"] = user["username"]
    session["admin_role"] = user.get("role", "admin")
    return jsonify(
        {
            "code": 200,
            "data": {
                "username": user["username"],
                "role": user.get("role", "admin"),
            },
        }
    )


@app.route("/api/auth/logout", methods=["POST"])
def logout_admin():
    """管理端退出登录。"""
    session.clear()
    return jsonify({"code": 200, "data": True})


@app.route("/api/auth/me", methods=["GET"])
def get_current_admin():
    """查询当前管理端登录状态。"""
    user = current_admin_user()
    if not user:
        return jsonify({"code": 401, "message": "未登录", "data": None}), 401
    return jsonify({"code": 200, "data": user})


@app.route("/api/admin/records", methods=["GET"])
@require_admin
def get_admin_records():
    """管理端读取奖励、乐捐、玩家充值记录。"""
    records = load_records()
    return jsonify(
        {
            "code": 200,
            "data": {
                "rewards": sorted(records["rewards"], key=lambda row: row.get("occurred_at", ""), reverse=True),
                "penalties": sorted(records["penalties"], key=lambda row: row.get("occurred_at", ""), reverse=True),
                "player_recharges": sorted(
                    load_player_recharges(),
                    key=lambda row: row.get("occurred_at", ""),
                    reverse=True,
                ),
            },
        }
    )


@app.route("/api/player-recharges/rank", methods=["GET"])
def get_player_recharge_rank():
    """玩家历史总充值排行榜。"""
    rank_list = build_player_recharge_rank()
    return jsonify(
        {
            "code": 200,
            "data": rank_list,
            "summary": {
                "player_count": len(rank_list),
                "total_amount": round(sum(item["total_amount"] for item in rank_list), 2),
                "updated_at": now_string(),
            },
        }
    )


@app.route("/api/rewards", methods=["POST"])
@require_admin
def create_reward():
    """奖励记录导入接口。"""
    payload = request.get_json(silent=True) or {}
    try:
        employee_id = str(payload.get("employee_id", "")).strip()
        if not employee_id:
            raise ValueError("employee_id 不能为空")

        name_map = get_employee_name_map()
        record = {
            "id": str(uuid4()),
            "employee_id": employee_id,
            "employee_name": payload.get("employee_name") or name_map.get(employee_id, employee_id),
            "amount": parse_amount(payload.get("amount")),
            "reason": payload.get("reason") or "奖励记录",
            "player": payload.get("player") or "",
            "occurred_at": normalize_datetime(payload.get("occurred_at")),
            "remark": payload.get("remark") or "",
            "created_at": now_string(),
            "updated_at": now_string(),
        }
    except ValueError as error:
        return jsonify({"code": 400, "message": str(error), "data": None}), 400

    records = load_records()
    records["rewards"].append(record)
    save_records(records)
    return jsonify({"code": 200, "data": record})


@app.route("/api/rewards/<record_id>", methods=["PUT", "DELETE"])
@require_admin
def update_reward(record_id):
    """管理端修改或删除奖励记录。"""
    records = load_records()
    record = get_record_by_id(records["rewards"], record_id)
    if not record:
        return jsonify({"code": 404, "message": "未找到奖励记录", "data": None}), 404

    if request.method == "DELETE":
        records["rewards"] = [item for item in records["rewards"] if str(item.get("id")) != str(record_id)]
        save_records(records)
        return jsonify({"code": 200, "data": True})

    payload = request.get_json(silent=True) or {}
    try:
        employee_id = str(payload.get("employee_id", record.get("employee_id", ""))).strip()
        if not employee_id:
            raise ValueError("员工 ID 不能为空")

        record.update(
            {
                "employee_id": employee_id,
                "employee_name": payload.get("employee_name") or get_employee_name_map().get(employee_id, employee_id),
                "amount": parse_amount(payload.get("amount")),
                "reason": payload.get("reason") or "奖励记录",
                "player": payload.get("player") or "",
                "occurred_at": normalize_datetime(payload.get("occurred_at")),
                "remark": payload.get("remark") or "",
                "updated_at": now_string(),
            }
        )
    except ValueError as error:
        return jsonify({"code": 400, "message": str(error), "data": None}), 400

    save_records(records)
    return jsonify({"code": 200, "data": record})


@app.route("/api/penalties", methods=["POST"])
@require_admin
def create_penalty():
    """乐捐记录导入接口。"""
    payload = request.get_json(silent=True) or {}
    try:
        employee_id = str(payload.get("employee_id", "")).strip()
        if not employee_id:
            raise ValueError("employee_id 不能为空")

        name_map = get_employee_name_map()
        record = {
            "id": str(uuid4()),
            "employee_id": employee_id,
            "employee_name": payload.get("employee_name") or name_map.get(employee_id, employee_id),
            "amount": parse_amount(payload.get("amount")),
            "behavior": payload.get("behavior") or "不良行为",
            "reason": payload.get("reason") or "乐捐记录",
            "occurred_at": normalize_datetime(payload.get("occurred_at")),
            "remark": payload.get("remark") or "",
            "created_at": now_string(),
            "updated_at": now_string(),
        }
    except ValueError as error:
        return jsonify({"code": 400, "message": str(error), "data": None}), 400

    records = load_records()
    records["penalties"].append(record)
    save_records(records)
    return jsonify({"code": 200, "data": record})


@app.route("/api/penalties/<record_id>", methods=["PUT", "DELETE"])
@require_admin
def update_penalty(record_id):
    """管理端修改或删除乐捐记录。"""
    records = load_records()
    record = get_record_by_id(records["penalties"], record_id)
    if not record:
        return jsonify({"code": 404, "message": "未找到乐捐记录", "data": None}), 404

    if request.method == "DELETE":
        records["penalties"] = [item for item in records["penalties"] if str(item.get("id")) != str(record_id)]
        save_records(records)
        return jsonify({"code": 200, "data": True})

    payload = request.get_json(silent=True) or {}
    try:
        employee_id = str(payload.get("employee_id", record.get("employee_id", ""))).strip()
        if not employee_id:
            raise ValueError("员工 ID 不能为空")

        record.update(
            {
                "employee_id": employee_id,
                "employee_name": payload.get("employee_name") or get_employee_name_map().get(employee_id, employee_id),
                "amount": parse_amount(payload.get("amount")),
                "behavior": payload.get("behavior") or "不良行为",
                "reason": payload.get("reason") or "乐捐记录",
                "occurred_at": normalize_datetime(payload.get("occurred_at")),
                "remark": payload.get("remark") or "",
                "updated_at": now_string(),
            }
        )
    except ValueError as error:
        return jsonify({"code": 400, "message": str(error), "data": None}), 400

    save_records(records)
    return jsonify({"code": 200, "data": record})


@app.route("/api/player-recharges", methods=["POST"])
@require_admin
def create_player_recharge():
    """管理端新增玩家充值记录。"""
    payload = request.get_json(silent=True) or {}
    try:
        player_name = str(payload.get("player_name", "")).strip()
        employee_id = str(payload.get("employee_id", "")).strip()
        if not player_name:
            raise ValueError("玩家角色名不能为空")
        if not employee_id:
            raise ValueError("归属员工 ID 不能为空")

        name_map = get_employee_name_map()
        record = {
            "id": str(uuid4()),
            "player_name": player_name,
            "server_name": payload.get("server_name") or "",
            "employee_id": employee_id,
            "employee_name": payload.get("employee_name") or name_map.get(employee_id, employee_id),
            "amount": parse_amount(payload.get("amount")),
            "occurred_at": normalize_datetime(payload.get("occurred_at")),
            "remark": payload.get("remark") or "",
            "created_at": now_string(),
            "updated_at": now_string(),
        }
    except ValueError as error:
        return jsonify({"code": 400, "message": str(error), "data": None}), 400

    records = load_player_recharges()
    records.append(record)
    save_player_recharges(records)
    return jsonify({"code": 200, "data": record})


@app.route("/api/player-recharges/<record_id>", methods=["PUT", "DELETE"])
@require_admin
def update_player_recharge(record_id):
    """管理端修改或删除玩家充值记录。"""
    records = load_player_recharges()
    record = get_record_by_id(records, record_id)
    if not record:
        return jsonify({"code": 404, "message": "未找到玩家充值记录", "data": None}), 404

    if request.method == "DELETE":
        records = [item for item in records if str(item.get("id")) != str(record_id)]
        save_player_recharges(records)
        return jsonify({"code": 200, "data": True})

    payload = request.get_json(silent=True) or {}
    try:
        player_name = str(payload.get("player_name", record.get("player_name", ""))).strip()
        employee_id = str(payload.get("employee_id", record.get("employee_id", ""))).strip()
        if not player_name:
            raise ValueError("玩家角色名不能为空")
        if not employee_id:
            raise ValueError("归属员工 ID 不能为空")

        record.update(
            {
                "player_name": player_name,
                "server_name": payload.get("server_name") or "",
                "employee_id": employee_id,
                "employee_name": payload.get("employee_name") or get_employee_name_map().get(employee_id, employee_id),
                "amount": parse_amount(payload.get("amount")),
                "occurred_at": normalize_datetime(payload.get("occurred_at")),
                "remark": payload.get("remark") or "",
                "updated_at": now_string(),
            }
        )
    except ValueError as error:
        return jsonify({"code": 400, "message": str(error), "data": None}), 400

    save_player_recharges(records)
    return jsonify({"code": 200, "data": record})


@app.route("/api/import/recharges", methods=["POST"])
def import_recharges_placeholder():
    """预留给后续 dpi/API 实时导入充值记录。"""
    if not check_import_secret():
        return jsonify({"code": 403, "message": "导入密钥不正确", "data": None}), 403

    return jsonify(
        {
            "code": 501,
            "message": "实时导入接口已预留，等待真实 dpi/API 字段后再对接。",
            "data": {
                "expected_fields": [
                    "player_name",
                    "server_name",
                    "employee_id",
                    "employee_name",
                    "amount",
                    "occurred_at",
                ]
            },
        }
    ), 501


@app.route("/", methods=["GET"])
def index_page():
    """OA 后台系统首页：浏览器访问 http://127.0.0.1:5000 即可打开。"""
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/admin", methods=["GET"])
def admin_page():
    """管理端页面：需要账号登录后才能维护记录。"""
    return send_from_directory(FRONTEND_DIR, "admin.html")


@app.route("/employee/<employee_id>", methods=["GET"])
def employee_page(employee_id):
    """员工个人业绩页：浏览器访问 /employee/员工ID 即可打开。"""
    _ = employee_id
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/frontend/<path:filename>", methods=["GET"])
def frontend_files(filename):
    """预留静态文件入口，后续如果拆分 CSS/JS/图片，可以放到 frontend 目录。"""
    return send_from_directory(FRONTEND_DIR, filename)


@app.route("/api/health", methods=["GET"])
def health_check():
    """健康检查接口，用于确认后端服务已经启动。"""
    return jsonify({"code": 200, "message": "游戏推广 OA 数据统计系统后端服务运行中"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)
