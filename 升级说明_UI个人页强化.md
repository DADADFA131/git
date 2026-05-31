# OA 系统 UI 与个人页强化升级说明

## 本次新增内容

本次升级保留原来的 Flask 后端和单页 HTML 前端结构，不需要安装 Node，也不需要前端打包。

新增功能包括：

- 员工排行榜段位图标、段位配色、王者金色高亮。
- 排行榜前三名荣誉高亮，第一名带皇冠标记。
- 顶部状态栏显示“最后更新于：YYYY-MM-DD HH:MM:SS”，并支持手动刷新。
- 点击员工姓名、员工 ID 或个人页按钮，可进入该员工个人页。
- 员工个人页新增近 7 天/30 天流水趋势图、段位成长记录、月度目标进度条。
- 团队统计新增人均流水、扣款率、段位分布饼图。
- 管理端新增“员工月度流水目标”维护区域。

## 启动方式

双击项目目录里的：

```text
启动OA系统.bat
```

启动窗口不要关闭，然后浏览器访问：

```text
http://127.0.0.1:5000
```

管理端地址：

```text
http://127.0.0.1:5000/admin
```

## 默认账号

管理员默认账号：

```text
账号：admin
密码：admin123456
```

员工默认账号：

```text
账号：员工 ID，例如 E1001
密码：123456
```

## 员工月目标设置

管理员登录 `/admin` 后，在页面底部找到“员工月度流水目标”。

操作方法：

1. 在对应员工行里输入月度目标金额。
2. 点击“保存目标”。
3. 员工个人页会自动显示“目标金额、已完成金额、完成百分比”。

目标数据保存在：

```text
data\employee_targets.json
```

如果某个员工没有单独设置，默认目标为 1000000，也就是 100 万。

## 数据源配置

后端配置仍在：

```text
backend\app.py
```

默认数据源：

```python
DATA_SOURCE = "mock"
```

可选值：

- `mock`：模拟数据，适合本地演示。
- `mysql`：MySQL 直连。
- `api`：HTTP API 对接。

MySQL 配置位置：

```python
MYSQL_CONFIG = {
    "host": "127.0.0.1",
    "port": 3306,
    "user": "root",
    "password": "123456",
    "database": "game_db",
    "charset": "utf8mb4",
}
```

HTTP API 配置位置：

```python
GAME_API_URL = "http://127.0.0.1:8000/api/recharge/statistics"
```

## 新增接口说明

员工排行榜：

```text
GET /api/rank/day
GET /api/rank/week
GET /api/rank/month
GET /api/rank/year
```

员工个人页增强数据：

```text
GET /api/employee/<员工ID>/<周期>
```

返回内容包含：

- 基础排行和流水。
- 奖励、扣款、净奖励。
- `trend_7_days`：近 7 天流水趋势。
- `trend_30_days`：近 30 天流水趋势。
- `rank_milestones`：段位成长记录。
- `target_progress`：月度目标完成进度。

管理端月目标：

```text
GET /api/admin/employee-targets
PUT /api/admin/employee-targets/<员工ID>
```

## 注意事项

- 员工登录后可以查看排行榜和任意员工个人页。
- 管理端仍然只有管理员登录后才能进入。
- 趋势图使用原生 canvas 绘制，不依赖外部网络。
- mock 模式会生成演示数据；MySQL/API 模式会沿用现有数据拉取入口。
