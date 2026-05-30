# Windows 多模拟器 NPC 对话中控

本工具仅用于你拥有或被授权的私有测试服，用来管理明确标识为 NPC/机器人的账号。请勿用于冒充真人、制造虚假人气或违反第三方平台规则。

## 功能

- 通过 ADB 枚举在线安卓模拟器设备，不需要安装 APK。
- 对每台设备截图并用 OCR 识别游戏公屏聊天，默认优先 PaddleOCR，失败后自动使用 RapidOCR。
- 汇总全局消息池，保存最近上下文。
- 每个设备账号可配置账号名、人设、输入框坐标和发送按钮坐标。
- 调用 DeepSeek API 基于上下文和人设生成回复。
- 所有 ADB 操作都有异常捕获，设备断开、卡死、超时、截图失败、点击失败都只记日志，不中断主程序。
- OCR 空内容过滤、消息去重、AI 回复长度/敏感词/重复度过滤。
- 随机沉默、单账号限频、单条消息最大回复账号数限制。
- 主界面可直接编辑 ADB、DeepSeek API、默认人设、OCR 区域、坐标、回复频率、敏感词等常用配置。
- GUI 修改会保存到同目录 `config.json`，重启自动加载；复制整个软件文件夹到其他电脑时，配置会一起带走。

## 安装

1. 安装 Python 3.10 或更高版本。
2. 安装并配置 ADB，确认命令行里能执行；或把 Android `platform-tools` 文件夹放到软件同目录：

```powershell
adb devices
```

3. 安装依赖：

```powershell
pip install -r requirements.txt
```

默认依赖使用 `rapidocr-onnxruntime`，更适合做绿色发布包。PaddleOCR 是可选后端，首次运行可能会下载模型。网络不稳定时，建议提前下载 PaddleOCR 中文模型，并在 `main.py` 顶部配置：

```python
"paddleocr_offline_mode": True
"paddleocr_det_model_dir": "你的检测模型目录"
"paddleocr_rec_model_dir": "你的识别模型目录"
"paddleocr_cls_model_dir": "你的方向分类模型目录"
```

## 配置

推荐直接在主界面的“全局连接配置”里修改常用参数，然后点击“保存全局配置”：

- `deepseek_api_key`：DeepSeek API Key。
- `deepseek_api_url`：DeepSeek API 地址，默认 `https://api.deepseek.com/chat/completions`。
- `deepseek_model`：DeepSeek 模型，默认 `deepseek-chat`。
- `adb_path`：ADB 路径。程序会优先自动识别同目录 `platform-tools\adb.exe`。
- `ocr_crop_box`：聊天区域截图范围 `[left, top, right, bottom]`。
- `default_input_x/default_input_y`：输入框点击坐标。
- `default_send_x/default_send_y`：发送按钮点击坐标。
- `max_accounts_per_message`：单条消息最多几个账号回复，默认 2。
- `account_min_trigger_seconds`：同一账号最短触发间隔，默认 30 秒。
- `silence_probability`：随机沉默概率。
- `sensitive_words`：敏感词列表。

程序启动后，GUI 中对全局配置、设备人设和坐标的修改会自动保存到 `config.json`。删除 `config.json` 后会恢复为代码顶部默认值。

## 启动

### 绿色包方式

如果你拿到的是 `NPCChatControl-portable.zip`：

1. 在目标电脑解压整个压缩包。
2. 进入 `NPCChatControl` 文件夹。
3. 双击 `NPCChatControl.exe`。

这个绿色包已经自带 Python 运行时、RapidOCR 依赖和 `platform-tools\adb.exe`，不需要在目标电脑单独安装 Python 或 ADB。目标电脑只要解压整个文件夹，双击启动后在主界面填写 DeepSeek API Key、坐标和人设即可。

### 推荐给其他电脑的传送方式

把整个 `NPCChatControl` 文件夹一起复制走，不要只复制 exe。这个文件夹里应包含：

- `NPCChatControl.exe`
- `main.py`
- `config.json`
- `platform-tools\adb.exe`
- `python\`

这样 API、人设、坐标、敏感词、ADB 都在同一个文件夹里，换电脑时最省事。

### 源码方式

```powershell
python main.py
```

启动后点击“刷新设备”或“启动”。设备在线后，选择设备可编辑账号名、人设和坐标。

## 常见问题

### 中文输入失败

`adb shell input text` 对中文的兼容性取决于模拟器和输入法。若中文无法输入，可以切换模拟器输入法，或后续改造为剪贴板输入方案。

### OCR 识别不到内容

检查 `ocr_crop_box` 是否覆盖游戏公屏区域。截图区域为空白或识别结果少于 2 个字时，程序会直接丢弃，不触发 AI 请求。

### ADB 命令失败

程序会在日志里显示失败设备和命令摘要。单台设备失败不会影响其他设备继续运行。
