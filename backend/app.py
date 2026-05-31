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
EMPLOYEE_USER_FILE = DATA_DIR / "employee_users.json"
EMPLOYEE_TARGET_FILE = DATA_DIR / "employee_targets.json"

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
DEFAULT_EMPLOYEE_PASSWORD = os.environ.get("OA_EMPLOYEE_PASSWORD", "123456")
DEFAULT_MONTHLY_TARGET = Decimal(os.environ.get("OA_DEFAULT_MONTHLY_TARGET", "1000000"))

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


def ensure_employee_user_file():
    """首次启动时为每个员工生成一个默认登录账号。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if EMPLOYEE_USER_FILE.exists():
        return

    users = [
        {
            "employee_id": item["employee_id"],
            "employee_name": item["employee_name"],
            "username": item["employee_id"],
            "password_hash": generate_password_hash(DEFAULT_EMPLOYEE_PASSWORD),
            "role": "employee",
            "created_at": now_string(),
        }
        for item in MOCK_EMPLOYEES
    ]
    save_employee_users(users)


def load_employee_users():
    """读取员工账号。"""
    ensure_employee_user_file()
    with EMPLOYEE_USER_FILE.open("r", encoding="utf-8-sig") as file:
        users = json.load(file)
    return users if isinstance(users, list) else []


def save_employee_users(users):
    """写入员工账号。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with EMPLOYEE_USER_FILE.open("w", encoding="utf-8") as file:
        json.dump(users, file, ensure_ascii=False, indent=2)


def ensure_employee_target_file():
    """新增功能：确保员工月度流水目标文件存在，默认每人 100 万。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if EMPLOYEE_TARGET_FILE.exists():
        return

    save_employee_targets(
        {
            item["employee_id"]: {
                "employee_id": item["employee_id"],
                "employee_name": item["employee_name"],
                "monthly_target": float(DEFAULT_MONTHLY_TARGET),
                "updated_at": now_string(),
            }
            for item in MOCK_EMPLOYEES
        }
    )


def load_employee_targets():
    """新增功能：读取员工月度目标，兼容空文件或旧格式。"""
    ensure_employee_target_file()
    with EMPLOYEE_TARGET_FILE.open("r", encoding="utf-8-sig") as file:
        data = json.load(file)

    if isinstance(data, list):
        data = {str(item.get("employee_id", "")): item for item in data if item.get("employee_id")}
    if not isinstance(data, dict):
        data = {}
    return data


def save_employee_targets(targets):
    """新增功能：保存员工月度目标。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with EMPLOYEE_TARGET_FILE.open("w", encoding="utf-8") as file:
        json.dump(targets, file, ensure_ascii=False, indent=2)


def get_employee_user(username):
    """按员工账号或员工 ID 查找员工登录账号。"""
    username = str(username or "").strip()
    return next(
        (
            user
            for user in load_employee_users()
            if user.get("username") == username or str(user.get("employee_id", "")).lower() == username.lower()
        ),
        None,
    )


def current_employee_user():
    """返回当前登录员工。"""
    employee_id = session.get("employee_id")
    if not employee_id:
        return None
    user = next(
        (
            item
            for item in load_employee_users()
            if str(item.get("employee_id", "")).lower() == str(employee_id).lower()
        ),
        None,
    )
    if not user:
        session.pop("employee_id", None)
        session.pop("employee_name", None)
        return None
    return {
        "employee_id": user["employee_id"],
        "employee_name": user.get("employee_name") or user["employee_id"],
        "role": "employee",
    }


def require_employee(function):
    """员工展示端接口登录校验。"""
    @wraps(function)
    def wrapper(*args, **kwargs):
        user = current_employee_user()
        if not user:
            return jsonify({"code": 401, "message": "请先登录员工账号", "data": None}), 401
        return function(*args, **kwargs)

    return wrapper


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


def build_employee_player_recharge_rank(employee_id, limit=10):
    """按指定员工归属统计玩家充值排行榜。"""
    employee_id = str(employee_id or "").lower()
    employee_players = [
        item
        for item in build_player_recharge_rank()
        if str(item.get("employee_id", "")).lower() == employee_id
    ][:limit]
    for index, item in enumerate(employee_players, start=1):
        item["rank"] = index
    return employee_players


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


def normalize_game_api_row(row):
    """把真实游戏后台字段转换成 OA 标准字段，兼容常见命名。"""
    row = row or {}
    return {
        "employee_id": row.get("employee_id") or row.get("promoter_id") or row.get("staff_id") or "",
        "employee_name": row.get("employee_name") or row.get("promoter_name") or row.get("staff_name") or "",
        "total_amount": row.get("total_amount") or row.get("amount") or row.get("recharge_amount") or 0,
        "new_players": row.get("new_players") or row.get("new_player_count") or 0,
        "retention_d1": row.get("retention_d1") or row.get("d1_retention") or 0,
        "retention_d7": row.get("retention_d7") or row.get("d7_retention") or 0,
        "retention_d30": row.get("retention_d30") or row.get("d30_retention") or 0,
        "first_pay_rate": row.get("first_pay_rate") or row.get("first_recharge_rate") or 0,
        "arpu": row.get("arpu") or 0,
        "high_value_player_rate": row.get("high_value_player_rate") or 0,
        "channel_name": row.get("channel_name") or row.get("channel") or "未配置渠道",
    }


def fetch_game_api_data(start_time, end_time):
    """统一的游戏后台 API 入口；拿到真实 API 文档后只改这里和字段映射。"""
    return [normalize_game_api_row(row) for row in fetch_api_data(start_time, end_time)]


def fetch_recharge_data(start_time, end_time):
    """根据 DATA_SOURCE 配置选择对应的数据拉取方式。"""
    if DATA_SOURCE == "mysql":
        return fetch_mysql_data(start_time, end_time)

    if DATA_SOURCE == "api":
        return fetch_game_api_data(start_time, end_time)

    return fetch_mock_data(start_time, end_time)


def get_rank_thresholds():
    """新增功能：计算每个段位达成所需的累计流水门槛。"""
    thresholds = []
    accumulated_stars = 0
    for rule in RANK_RULES:
        thresholds.append(
            {
                "rank_name": rule["name"],
                "required_amount": float(Decimal(accumulated_stars) * STAR_AMOUNT),
                "required_stars": accumulated_stars,
            }
        )
        if rule["max_stars"] is not None:
            accumulated_stars += int(rule["max_stars"])
    return thresholds


def build_team_statistics(rank_list):
    """新增功能：生成团队平均流水、人均流水、扣款率和段位分布。"""
    employee_count = len(rank_list)
    period_total = sum(item["total_amount"] for item in rank_list)
    penalty_count = len([item for item in rank_list if item.get("penalty_total", 0) > 0])
    rank_distribution = {}
    for item in rank_list:
        rank_name = item.get("highest_rank_name") or item.get("rank_name") or "青铜"
        rank_distribution[rank_name] = rank_distribution.get(rank_name, 0) + 1

    return {
        "team_average_amount": round(period_total / employee_count, 2) if employee_count else 0,
        "per_capita_amount": round(period_total / employee_count, 2) if employee_count else 0,
        "penalty_employee_count": penalty_count,
        "penalty_rate": round((penalty_count / employee_count) * 100, 2) if employee_count else 0,
        "new_players_total": int(sum(item.get("new_players", 0) for item in rank_list)),
        "team_retention_rate": round(sum(item.get("retention_d7", 0) for item in rank_list) / employee_count, 2) if employee_count else 0,
        "team_arpu": round(sum(item.get("arpu", 0) for item in rank_list) / employee_count, 2) if employee_count else 0,
        "channel_contribution_rate": round((max([item.get("channel_revenue", 0) for item in rank_list] or [0]) / period_total) * 100, 2) if period_total else 0,
        "rank_distribution": [
            {"rank_name": rule["name"], "count": rank_distribution.get(rule["name"], 0)}
            for rule in RANK_RULES
        ],
    }


def build_employee_trend(employee_id, days):
    """新增功能：生成员工近 7 天/30 天流水趋势，手工记录真实汇总，mock 稳定演示。"""
    employee_id = str(employee_id or "").lower()
    today = datetime.now().date()
    points = []

    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        start_time = format_datetime(datetime.combine(day, datetime.min.time()))
        end_time = format_datetime(datetime.combine(day, datetime.max.time()).replace(microsecond=0))
        amount = Decimal("0")

        raw_data = fetch_recharge_data(start_time, end_time)
        raw_data = merge_manual_recharges(raw_data, start_time, end_time)
        for item in raw_data:
            if str(item.get("employee_id", "")).lower() == employee_id:
                amount += decimal_amount(item.get("total_amount"))

        quality = build_employee_quality(employee_id, amount)
        points.append(
            {
                "date": day.strftime("%Y-%m-%d"),
                "amount": float(amount),
                "retention_d7": quality["retention_d7"],
                "arpu": quality["arpu"],
                "stars": int(amount // STAR_AMOUNT),
            }
        )

    return points


def get_employee_month_amount(employee_id):
    """新增功能：计算员工本月流水，用于月目标进度条。"""
    start_time, end_time = get_period_range("month")
    raw_data = fetch_recharge_data(start_time, end_time)
    raw_data = merge_manual_recharges(raw_data, start_time, end_time)
    for item in raw_data:
        if str(item.get("employee_id", "")).lower() == str(employee_id).lower():
            return float(decimal_amount(item.get("total_amount")))
    return 0.0


def build_employee_today_player_stats(employee_id):
    """员工个人页顶部玩家指标；今日新增玩家后续由游戏后台 DPI 数据替换。"""
    employee_key = str(employee_id or "").lower()
    today_start, today_end = get_period_range("day")
    month_start, month_end = get_period_range("month")
    today_start_dt = datetime.strptime(today_start, "%Y-%m-%d %H:%M:%S")
    today_end_dt = datetime.strptime(today_end, "%Y-%m-%d %H:%M:%S")
    month_start_dt = datetime.strptime(month_start, "%Y-%m-%d %H:%M:%S")
    month_end_dt = datetime.strptime(month_end, "%Y-%m-%d %H:%M:%S")

    today_amount = Decimal("0")
    raw_data = fetch_recharge_data(today_start, today_end)
    raw_data = merge_manual_recharges(raw_data, today_start, today_end)
    for item in raw_data:
        if str(item.get("employee_id", "")).lower() == employee_key:
            today_amount += decimal_amount(item.get("total_amount"))

    today_players = set()
    month_players = set()
    for record in load_player_recharges():
        if str(record.get("employee_id", "")).lower() != employee_key:
            continue
        player_name = str(record.get("player_name", "")).strip()
        server_name = str(record.get("server_name", "")).strip()
        if not player_name:
            continue
        try:
            occurred_at = datetime.strptime(record.get("occurred_at", ""), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue

        player_key = (player_name, server_name)
        if today_start_dt <= occurred_at <= today_end_dt:
            today_players.add(player_key)
        if month_start_dt <= occurred_at <= month_end_dt:
            month_players.add(player_key)

    return {
        "today_amount": float(today_amount),
        "today_new_player_count": 0,
        "today_recharge_player_count": len(today_players),
        "month_recharge_player_count": len(month_players),
        "new_players": [],
        "new_player_source": "等待游戏后台 DPI 数据接入",
    }


def stable_index(value):
    """生成稳定的演示序号，避免 mock 指标每次刷新乱跳。"""
    return sum(ord(char) for char in str(value or "")) % 100


def quality_level(score):
    if score >= 82:
        return "高"
    if score >= 68:
        return "中"
    return "低"


def build_employee_quality(employee_id, total_amount=0):
    """员工玩家质量标准模型；真实 API 接入后由后台字段覆盖这些指标。"""
    seed = stable_index(employee_id)
    new_players = 18 + seed % 36
    retention_d1 = round(55 + seed % 23, 2)
    retention_d7 = round(max(retention_d1 - (10 + seed % 9), 18), 2)
    retention_d30 = round(max(retention_d7 - (8 + seed % 7), 8), 2)
    first_pay_rate = round(16 + seed % 22, 2)
    arpu = round(float(total_amount or 0) / max(new_players, 1), 2)
    high_value_player_rate = round(6 + seed % 16, 2)
    quality_score = round(
        retention_d1 * 0.22
        + retention_d7 * 0.24
        + retention_d30 * 0.18
        + first_pay_rate * 0.18
        + high_value_player_rate * 0.18,
        2,
    )
    return {
        "new_players": new_players,
        "retention_d1": retention_d1,
        "retention_d7": retention_d7,
        "retention_d30": retention_d30,
        "first_pay_rate": first_pay_rate,
        "arpu": arpu,
        "high_value_player_rate": high_value_player_rate,
        "quality_score": quality_score,
        "quality_level": quality_level(quality_score),
    }


def build_rank_upgrade_progress(all_time_amount):
    amount = Decimal(str(all_time_amount or 0))
    current_star_amount = amount % STAR_AMOUNT
    next_star_need = max(STAR_AMOUNT - current_star_amount, Decimal("0"))
    percent = (current_star_amount / STAR_AMOUNT * Decimal("100")) if STAR_AMOUNT else Decimal("0")
    rank_info = calculate_rank(amount)
    return {
        "rank_name": rank_info["rank_name"],
        "current_stars": rank_info["current_stars"],
        "total_stars": rank_info["total_stars"],
        "current_star_amount": float(current_star_amount),
        "next_star_need_amount": float(next_star_need if next_star_need != STAR_AMOUNT else 0),
        "next_star_percent": float(percent),
    }


def build_employee_warnings(employee_id, total_amount, target_progress, quality):
    target_rate = float(target_progress.get("percent", 0) or 0)
    abnormal_rate = round((stable_index(employee_id) % 18) - 6.5, 2)
    warnings = []
    if target_rate < 60:
        warnings.append({"level": "danger", "title": "目标完成偏低", "message": "本月目标完成率低于 60%，建议优先跟进高意向玩家。"})
    elif target_rate < 85:
        warnings.append({"level": "warning", "title": "目标进度需关注", "message": "目标完成率暂未达到理想节奏，可增加复充回访。"})
    else:
        warnings.append({"level": "success", "title": "目标进度健康", "message": "当前目标进度良好，继续保持充值转化节奏。"})
    if abnormal_rate < -3:
        warnings.append({"level": "warning", "title": "流水短期下滑", "message": f"近几日流水波动 {abnormal_rate}%，建议查看渠道和流失玩家。"})
    if quality["retention_d7"] < 45:
        warnings.append({"level": "danger", "title": "留存质量偏弱", "message": "7 日留存偏低，建议复盘玩家来源和新手引导。"})
    return {
        "target_rate": round(target_rate, 2),
        "abnormal_revenue_rate": abnormal_rate,
        "revenue_warning": warnings[0]["title"],
        "quality_warning": "质量健康" if quality["quality_score"] >= 68 else "质量需优化",
        "items": warnings,
    }


def enrich_rank_item(item):
    quality = build_employee_quality(item.get("employee_id"), item.get("total_amount", 0))
    target = build_employee_target_progress(item.get("employee_id"), item.get("employee_name"))
    upgrade = build_rank_upgrade_progress(item.get("all_time_amount", item.get("total_amount", 0)))
    warnings = build_employee_warnings(item.get("employee_id"), item.get("total_amount", 0), target, quality)
    seed = stable_index(item.get("employee_id"))
    channel_names = ["抖音买量", "微信社群", "主播合作", "自然搜索", "老玩家转介绍", "应用商店"]
    item.update(
        {
            **quality,
            "target_rate": warnings["target_rate"],
            "abnormal_revenue_rate": warnings["abnormal_revenue_rate"],
            "revenue_warning": warnings["revenue_warning"],
            "quality_warning": warnings["quality_warning"],
            "rank_upgrade_progress": upgrade,
            "channel_name": channel_names[seed % len(channel_names)],
            "channel_cost": round(float(item.get("total_amount", 0)) * (0.18 + (seed % 9) / 100), 2),
        }
    )
    item["channel_revenue"] = item.get("total_amount", 0)
    item["channel_roi"] = round(item["channel_revenue"] / max(item["channel_cost"], 1), 2)
    item["channel_quality_level"] = quality_level(quality["quality_score"])
    return item


def build_employee_target_progress(employee_id, employee_name):
    """新增功能：读取月目标并计算完成百分比。"""
    targets = load_employee_targets()
    target = targets.get(str(employee_id), {})
    monthly_target = decimal_amount(target.get("monthly_target", DEFAULT_MONTHLY_TARGET))
    current_amount = Decimal(str(get_employee_month_amount(employee_id)))
    percent = (current_amount / monthly_target * Decimal("100")) if monthly_target > 0 else Decimal("0")
    return {
        "employee_id": employee_id,
        "employee_name": employee_name,
        "monthly_target": float(monthly_target),
        "current_amount": float(current_amount),
        "percent": float(min(percent, Decimal("999.99"))),
    }


def build_employee_rank_milestones(employee_id, all_time_amount):
    """新增功能：生成段位成长记录；有逐笔手工充值时尽量推导达成时间。"""
    employee_id = str(employee_id or "")
    thresholds = get_rank_thresholds()
    records = sorted(
        [
            item
            for item in load_player_recharges()
            if str(item.get("employee_id", "")).lower() == employee_id.lower()
        ],
        key=lambda item: item.get("occurred_at", ""),
    )

    milestones = []
    running_amount = Decimal("0")
    reached_at_map = {}
    for record in records:
        running_amount += decimal_amount(record.get("amount"))
        for threshold in thresholds:
            required = Decimal(str(threshold["required_amount"]))
            if threshold["rank_name"] not in reached_at_map and running_amount >= required:
                reached_at_map[threshold["rank_name"]] = record.get("occurred_at") or "手工记录时间未知"

    for threshold in thresholds:
        required = Decimal(str(threshold["required_amount"]))
        if Decimal(str(all_time_amount or 0)) < required:
            continue
        milestones.append(
            {
                "rank_name": threshold["rank_name"],
                "required_amount": float(required),
                "reached_at": reached_at_map.get(threshold["rank_name"], "按当前累计流水推算"),
                "source": "manual" if threshold["rank_name"] in reached_at_map else "estimated",
            }
        )

    return milestones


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
            enrich_rank_item({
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
            })
        )

    return rank_list


def build_summary(rank_list):
    """生成首页顶部指标，并附带新增团队统计指标。"""
    summary = {
        "period_amount_total": round(sum(item["total_amount"] for item in rank_list), 2),
        "all_time_amount_total": round(sum(item["all_time_amount"] for item in rank_list), 2),
        "reward_total": round(sum(item["reward_total"] for item in rank_list), 2),
        "penalty_total": round(sum(item["penalty_total"] for item in rank_list), 2),
        "net_reward": round(sum(item["net_reward"] for item in rank_list), 2),
        "employee_count": len(rank_list),
        "updated_at": now_string(),
    }
    summary.update(build_team_statistics(rank_list))
    return summary


def get_rank_data_for_period(period):
    if period not in VALID_PERIODS:
        period = "month"
    start_time, end_time = get_period_range(period)
    raw_data = fetch_recharge_data(start_time, end_time)
    raw_data = merge_manual_recharges(raw_data, start_time, end_time)
    return build_rank_list(raw_data)


def sorted_rank_data(rank_list, sort_key):
    sort_map = {
        "amount": "total_amount",
        "retention": "retention_d7",
        "arpu": "arpu",
        "first_pay_rate": "first_pay_rate",
        "penalty_rate": "penalty_total",
        "target": "target_rate",
        "quality": "quality_score",
    }
    key = sort_map.get(sort_key, "total_amount")
    return sorted(rank_list, key=lambda item: float(item.get(key, 0) or 0), reverse=True)


def build_player_profiles():
    players = []
    channels = ["抖音买量", "微信社群", "主播合作", "自然搜索", "老玩家转介绍", "应用商店"]
    servers = ["一区-凌霄", "二区-星河", "三区-赤焰", "四区-云梦"]
    source = build_player_recharge_rank()
    for index, item in enumerate(source, start=1):
        seed = stable_index(item.get("player_name")) + index
        total = float(item.get("total_amount", 0) or 0)
        players.append(
            {
                "player_id": f"P{10000 + index}",
                "player_name": item.get("player_name") or f"玩家{index:03d}",
                "server_name": item.get("server_name") or servers[index % len(servers)],
                "employee_id": item.get("employee_id", ""),
                "employee_name": item.get("employee_name", ""),
                "channel_name": channels[seed % len(channels)],
                "register_at": (datetime.now() - timedelta(days=seed % 45)).strftime("%Y-%m-%d"),
                "last_active_at": (datetime.now() - timedelta(days=seed % 12)).strftime("%Y-%m-%d"),
                "total_recharge": total,
                "recharge_count": item.get("recharge_count", 0),
                "is_high_value": total >= 3000,
                "churn_risk_level": "高" if seed % 10 >= 7 else ("中" if seed % 10 >= 4 else "低"),
            }
        )
    while len(players) < 12:
        index = len(players) + 1
        seed = index * 13
        players.append(
            {
                "player_id": f"P{10000 + index}",
                "player_name": f"演示玩家{index:03d}",
                "server_name": servers[index % len(servers)],
                "employee_id": MOCK_EMPLOYEES[index % len(MOCK_EMPLOYEES)]["employee_id"],
                "employee_name": MOCK_EMPLOYEES[index % len(MOCK_EMPLOYEES)]["employee_name"],
                "channel_name": channels[seed % len(channels)],
                "register_at": (datetime.now() - timedelta(days=seed % 45)).strftime("%Y-%m-%d"),
                "last_active_at": (datetime.now() - timedelta(days=seed % 12)).strftime("%Y-%m-%d"),
                "total_recharge": float(500 + seed * 37),
                "recharge_count": 1 + seed % 6,
                "is_high_value": seed % 3 == 0,
                "churn_risk_level": "高" if seed % 10 >= 7 else ("中" if seed % 10 >= 4 else "低"),
            }
        )
    return players


def build_recharge_board(period):
    rank_list = get_rank_data_for_period(period)
    players = build_player_profiles()
    trend = []
    today = datetime.now().date()
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        base = sum(item.get("total_amount", 0) for item in rank_list) / 14 if rank_list else 0
        trend.append({"date": day.strftime("%Y-%m-%d"), "amount": round(base * (0.72 + ((14 - offset) % 5) * 0.09), 2)})
    server_map = {}
    channel_map = {}
    for player in players:
        server_map[player["server_name"]] = server_map.get(player["server_name"], 0) + player["total_recharge"]
        channel_map[player["channel_name"]] = channel_map.get(player["channel_name"], 0) + player["total_recharge"]
    return {
        "summary": {
            "total_recharge": round(sum(item["total_recharge"] for item in players), 2),
            "high_value_count": len([item for item in players if item["is_high_value"]]),
            "churn_warning_count": len([item for item in players if item["churn_risk_level"] == "高"]),
            "player_count": len(players),
            "updated_at": now_string(),
        },
        "trend": trend,
        "high_value_players": sorted(players, key=lambda item: item["total_recharge"], reverse=True)[:10],
        "churn_warnings": [item for item in players if item["churn_risk_level"] in {"高", "中"}][:10],
        "server_distribution": [{"name": key, "amount": round(value, 2)} for key, value in server_map.items()],
        "channel_distribution": [{"name": key, "amount": round(value, 2)} for key, value in channel_map.items()],
        "lifecycle": [
            {"stage": "新增", "count": 86},
            {"stage": "活跃", "count": 214},
            {"stage": "沉默", "count": 49},
            {"stage": "流失", "count": 31},
            {"stage": "回流", "count": 18},
        ],
    }


def build_channel_roi(period):
    rank_list = get_rank_data_for_period(period)
    channels = {}
    for item in rank_list:
        channel = item.get("channel_name") or "未配置渠道"
        bucket = channels.setdefault(
            channel,
            {"channel_name": channel, "channel_cost": 0, "channel_revenue": 0, "new_players": 0, "retention_d7": 0, "arpu": 0, "rows": 0},
        )
        bucket["channel_cost"] += item.get("channel_cost", 0)
        bucket["channel_revenue"] += item.get("channel_revenue", 0)
        bucket["new_players"] += item.get("new_players", 0)
        bucket["retention_d7"] += item.get("retention_d7", 0)
        bucket["arpu"] += item.get("arpu", 0)
        bucket["rows"] += 1
    result = []
    total_revenue = sum(item["channel_revenue"] for item in channels.values())
    for item in channels.values():
        rows = max(item.pop("rows"), 1)
        item["channel_cost"] = round(item["channel_cost"], 2)
        item["channel_revenue"] = round(item["channel_revenue"], 2)
        item["channel_roi"] = round(item["channel_revenue"] / max(item["channel_cost"], 1), 2)
        item["retention_d7"] = round(item["retention_d7"] / rows, 2)
        item["arpu"] = round(item["arpu"] / rows, 2)
        item["channel_contribution_rate"] = round(item["channel_revenue"] / max(total_revenue, 1) * 100, 2)
        item["channel_quality_level"] = "S" if item["channel_roi"] >= 4 else ("A" if item["channel_roi"] >= 3 else "B")
        result.append(item)
    return {"summary": {"channel_count": len(result), "total_revenue": round(total_revenue, 2), "updated_at": now_string()}, "channels": result}


def build_reward_center(period):
    records = load_records()
    finance = get_employee_finance()
    settlement = sorted(finance.values(), key=lambda item: item.get("net_reward", 0), reverse=True)
    rules = [
        {"name": "迟到自动扣款", "condition": "考勤迟到超过 10 分钟", "amount": 20, "enabled": True},
        {"name": "差评自动扣款", "condition": "玩家服务差评经确认", "amount": 50, "enabled": True},
        {"name": "高价值首充奖励", "condition": "新玩家首充达到 1000 元", "amount": 100, "enabled": False},
    ]
    logs = []
    for item in records.get("rewards", [])[:8]:
        logs.append({"type": "奖励", "employee_name": item.get("employee_name"), "amount": item.get("amount"), "occurred_at": item.get("occurred_at"), "summary": item.get("reason")})
    for item in records.get("penalties", [])[:8]:
        logs.append({"type": "扣款", "employee_name": item.get("employee_name"), "amount": item.get("amount"), "occurred_at": item.get("occurred_at"), "summary": item.get("behavior")})
    logs = sorted(logs, key=lambda item: item.get("occurred_at", ""), reverse=True)
    return {"summary": {"reward_total": sum(i.get("reward_total", 0) for i in settlement), "penalty_total": sum(i.get("penalty_total", 0) for i in settlement), "updated_at": now_string()}, "rules": rules, "logs": logs, "settlement_preview": settlement}


def build_reports(period):
    rank_list = get_rank_data_for_period(period)
    summary = build_summary(rank_list)
    return {
        "templates": [
            {"name": "每日推广战报", "period": "day", "fields": "流水、新增玩家、首充率、预警"},
            {"name": "团队周报", "period": "week", "fields": "团队排行、留存、ARPU、扣款率"},
            {"name": "渠道 ROI 月报", "period": "month", "fields": "成本、流水、ROI、渠道评级"},
        ],
        "push_settings": [
            {"name": "管理层日报", "time": "每天 10:00", "target": "企业微信管理群", "enabled": False},
            {"name": "渠道周报", "time": "每周一 09:30", "target": "渠道负责人", "enabled": False},
        ],
        "preview": {"title": "本期经营摘要", "summary": summary, "top_employees": sorted_rank_data(rank_list, "amount")[:5]},
    }


@app.route("/api/rank/<period>", methods=["GET"])
@require_employee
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


@app.route("/api/analytics/team", methods=["GET"])
@require_employee
def get_team_analytics():
    period = request.args.get("period", "month")
    sort_key = request.args.get("sort", "amount")
    rank_list = sorted_rank_data(get_rank_data_for_period(period), sort_key)
    return jsonify({"code": 200, "data": rank_list, "summary": build_summary(rank_list)})


@app.route("/api/analytics/employee/<employee_id>", methods=["GET"])
@require_employee
def get_employee_analytics(employee_id):
    period = request.args.get("period", "month")
    rank_list = get_rank_data_for_period(period)
    employee = next((item for item in rank_list if str(item.get("employee_id", "")).lower() == str(employee_id).lower()), None)
    if not employee:
        return jsonify({"code": 404, "message": "未找到该员工数据", "data": None}), 404
    target = build_employee_target_progress(employee_id, employee.get("employee_name"))
    quality = build_employee_quality(employee_id, employee.get("total_amount", 0))
    return jsonify(
        {
            "code": 200,
            "data": {
                **employee,
                "quality_analysis": quality,
                "target_progress": target,
                "rank_upgrade_progress": build_rank_upgrade_progress(employee.get("all_time_amount", 0)),
                "performance_warnings": build_employee_warnings(employee_id, employee.get("total_amount", 0), target, quality),
                "trend_7_days": build_employee_trend(employee_id, 7),
                "trend_30_days": build_employee_trend(employee_id, 30),
            },
        }
    )


@app.route("/api/analytics/recharge-board", methods=["GET"])
@require_employee
def get_recharge_board_analytics():
    return jsonify({"code": 200, "data": build_recharge_board(request.args.get("period", "month"))})


@app.route("/api/analytics/reward-center", methods=["GET"])
@require_employee
def get_reward_center_analytics():
    return jsonify({"code": 200, "data": build_reward_center(request.args.get("period", "month"))})


@app.route("/api/analytics/channel-roi", methods=["GET"])
@require_employee
def get_channel_roi_analytics():
    return jsonify({"code": 200, "data": build_channel_roi(request.args.get("period", "month"))})


@app.route("/api/analytics/reports", methods=["GET"])
@require_employee
def get_reports_analytics():
    return jsonify({"code": 200, "data": build_reports(request.args.get("period", "month"))})


@app.route("/api/employee/<employee_id>/<period>", methods=["GET"])
@require_employee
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
                all_time_amount = employee.get("all_time_amount", employee.get("total_amount", 0))
                employee.update(
                    {
                        "reward_total": finance["reward_total"],
                        "penalty_total": finance["penalty_total"],
                        "net_reward": finance["net_reward"],
                        "rewards": finance["rewards"],
                        "penalties": finance["penalties"],
                        "player_top_recharges": build_employee_player_recharge_rank(employee_id, 10),
                        "trend_7_days": build_employee_trend(employee_id, 7),
                        "trend_30_days": build_employee_trend(employee_id, 30),
                        "rank_milestones": build_employee_rank_milestones(employee_id, all_time_amount),
                        "target_progress": build_employee_target_progress(employee_id, employee["employee_name"]),
                        "today_player_stats": build_employee_today_player_stats(employee_id),
                        "quality_analysis": build_employee_quality(employee_id, employee.get("total_amount", 0)),
                        "rank_upgrade_progress": build_rank_upgrade_progress(all_time_amount),
                        "performance_warnings": build_employee_warnings(
                            employee_id,
                            employee.get("total_amount", 0),
                            build_employee_target_progress(employee_id, employee["employee_name"]),
                            build_employee_quality(employee_id, employee.get("total_amount", 0)),
                        ),
                        "updated_at": now_string(),
                    }
                )
                return jsonify({"code": 200, "data": employee})

        return jsonify({"code": 404, "message": "未找到该员工的业绩数据", "data": None}), 404
    except Exception as error:
        return jsonify({"code": 500, "message": str(error), "data": None}), 500


@app.route("/api/employee/<employee_id>/finance", methods=["GET"])
@require_employee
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


@app.route("/api/employee-auth/login", methods=["POST"])
def login_employee():
    """员工展示端登录。"""
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    user = get_employee_user(username)

    if not user or not check_password_hash(user.get("password_hash", ""), password):
        return jsonify({"code": 401, "message": "员工账号或密码不正确", "data": None}), 401

    session["employee_id"] = user["employee_id"]
    session["employee_name"] = user.get("employee_name") or user["employee_id"]
    return jsonify({"code": 200, "data": current_employee_user()})


@app.route("/api/employee-auth/logout", methods=["POST"])
def logout_employee():
    """员工展示端退出登录。"""
    session.pop("employee_id", None)
    session.pop("employee_name", None)
    return jsonify({"code": 200, "data": True})


@app.route("/api/employee-auth/me", methods=["GET"])
def get_current_employee():
    """查询当前员工登录状态。"""
    user = current_employee_user()
    if not user:
        return jsonify({"code": 401, "message": "未登录员工账号", "data": None}), 401
    return jsonify({"code": 200, "data": user})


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


@app.route("/api/admin/employees", methods=["GET"])
@require_admin
def get_admin_employees_api():
    """新增功能：管理端员工自动补全列表，支持按员工姓名或员工 ID 快速选择。"""
    name_map = get_employee_name_map()
    employees = [
        {"employee_id": employee_id, "employee_name": employee_name}
        for employee_id, employee_name in sorted(name_map.items())
    ]
    return jsonify({"code": 200, "data": employees, "summary": {"updated_at": now_string()}})


@app.route("/api/admin/employee-targets", methods=["GET"])
@require_admin
def get_employee_targets_api():
    """新增功能：管理端读取员工月度流水目标。"""
    targets = load_employee_targets()
    name_map = get_employee_name_map()
    rows = []
    for employee_id, employee_name in sorted(name_map.items()):
        target = targets.get(employee_id, {})
        rows.append(
            {
                "employee_id": employee_id,
                "employee_name": target.get("employee_name") or employee_name,
                "monthly_target": float(decimal_amount(target.get("monthly_target", DEFAULT_MONTHLY_TARGET))),
                "updated_at": target.get("updated_at", ""),
            }
        )
    return jsonify({"code": 200, "data": rows, "summary": {"updated_at": now_string()}})


@app.route("/api/admin/employee-targets/<employee_id>", methods=["PUT"])
@require_admin
def update_employee_target_api(employee_id):
    """新增功能：管理端保存单个员工月度流水目标。"""
    payload = request.get_json(silent=True) or {}
    try:
        monthly_target = parse_amount(payload.get("monthly_target"))
    except ValueError as error:
        return jsonify({"code": 400, "message": str(error), "data": None}), 400

    employee_id = str(employee_id or "").strip()
    name_map = get_employee_name_map()
    employee_name = payload.get("employee_name") or name_map.get(employee_id, employee_id)
    targets = load_employee_targets()
    targets[employee_id] = {
        "employee_id": employee_id,
        "employee_name": employee_name,
        "monthly_target": monthly_target,
        "updated_at": now_string(),
    }
    save_employee_targets(targets)
    return jsonify({"code": 200, "data": targets[employee_id]})


@app.route("/api/player-recharges/rank", methods=["GET"])
@require_employee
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
