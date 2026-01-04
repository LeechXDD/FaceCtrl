# FaceCtrl - 视线控制媒体播放器（混合架构版）

基于头部姿态检测的智能媒体控制工具

## 架构特点

**混合架构 (Hybrid Architecture):**
- **Python 服务端**: 高性能视觉计算（MediaPipe）+ WebSocket 服务器
- **Chrome 插件**: 接收指令并直接操作网页 DOM

**核心优势:**
- ✅ 不需要辅助功能权限
- ✅ 不受输入法影响
- ✅ 精确控制特定标签页
- ✅ 跨平台（Windows/macOS/Linux）

## 项目结构

```
FaceCtrl/
├── server/              # Python 后端
│   ├── main.py          # 主程序（视觉 + WebSocket）
│   ├── config.py        # 配置文件
│   └── requirements.txt # 依赖
│
├── extension/           # Chrome 插件
│   ├── manifest.json
│   ├── background.js    # WebSocket 客户端
│   ├── content.js       # 视频控制
│   └── icons/
│
└── README.md
```

## 快速开始

### 1. 安装 Python 依赖

```bash
cd server
pip install -r requirements.txt
```

### 2. 下载 MediaPipe 模型文件

```bash
cd server
wget https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
```

**或者使用 curl**：
```bash
curl -o face_landmarker.task https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
```



### 3. 安装 Chrome 插件

1. 打开 Chrome 浏览器
2. 访问 `chrome://extensions/`
3. 开启右上角的 **"开发者模式"**
4. 点击 **"加载已解压的扩展程序"**
5. 选择 `extension/` 目录

### 4. 运行服务器

```bash
cd server
python3 main.py
```

看到以下提示表示启动成功：
```
WebSocket 服务器已启动 - ws://localhost:8765
FaceCtrl Server 正在运行...
```

### 5. 开始使用

1. 打开任何视频网站（YouTube、Bilibili、Netflix、爱奇艺等）
2. 点击浏览器扩展图标，打开控制面板
3. 确保顶部开关为**开启状态**（绿色）
4. 转头或离开 → 视频自动暂停
5. 回到屏幕 → 视频自动播放

**提示**: 首次使用时，点击"重新校准"按钮以获得最佳效果。

## 控制说明

### 扩展面板

- **顶部开关**: 启用/禁用自动控制
- **距离监控**: 开启后会检测是否离屏幕过近
- **灵敏度调整**: 调整左右摇头、上下点头、距离检测的灵敏度
- **重新校准**: 将当前姿势设为"正常观看"状态

### 热键（仅在摄像头窗口显示时可用）

- **Q 键**: 退出程序
- **F9 键**: 手动校准（将当前姿势设为"中心点"）

### 状态说明

| 状态 | 说明 | 颜色 |
|------|------|------|
| 注视屏幕 | 正常观看 | 绿色 |
| 视线偏离 | 头部转向其他方向 | 橙色 |
| 距离过近 | 离屏幕太近（需开启距离监控） | 红色 |
| 未连接 | 服务器未启动 | 灰色 |

## 配置参数

在 `server/config.py` 中可以调整以下参数：

```python
# 角度阈值
YAW_THRESHOLD = 5.0     # 左右转头阈值（推荐 4.0-6.0）
PITCH_THRESHOLD = 5.0   # 上下点头阈值（推荐 4.0-6.0）

# 距离监测
ENABLE_DISTANCE_CHECK = False  # 是否启用距离监控（默认关闭）
DISTANCE_THRESHOLD = 0.20      # 归一化瞳距阈值

# 防抖设置（防止频繁切换）
DEBOUNCE_TIME_DISTRACTED = 2.5  # 变为"视线偏离"需持续时间（秒）
DEBOUNCE_TIME_FOCUSED = 1.0     # 变为"注视屏幕"需持续时间（秒）

# 界面设置
SHOW_CAMERA_WINDOW = False      # 是否显示摄像头窗口（后台运行）
LOG_TO_CONSOLE = False          # 是否输出日志到终端
CONSOLE_LOG_LEVEL = "WARNING"   # 终端日志级别
FILE_LOG_LEVEL = "INFO"         # 文件日志级别
```

**推荐配置**：
- **日常使用**: 保持默认配置（后台运行，终端静默）
- **调试模式**: 设置 `SHOW_CAMERA_WINDOW = True` 和 `LOG_TO_CONSOLE = True`
- **性能优化**: 适当提高阈值（6.0-7.0）减少误判

## 工作原理

### Python 服务端

1. **视觉处理**: OpenCV 捕获摄像头 → MediaPipe 检测面部关键点
2. **姿态计算**: 计算 Yaw（左右）、Pitch（上下）和瞳距
3. **状态机**: 带智能防抖的状态判断（注视屏幕/视线偏离/距离过近）
4. **WebSocket 广播**: 状态切换时发送 JSON 指令到浏览器扩展

### Chrome 插件

1. **Background Service Worker**: 连接 WebSocket，接收指令并分发到标签页
2. **Content Script**: 注入到所有网页，直接操作 `<video>` 元素（`.pause()` / `.play()`）
3. **自动重连**: 服务器重启后自动恢复连接
4. **可视化控制面板**: 实时状态显示、灵敏度调整、校准等功能

### 通信协议

```json
// 服务器 -> 插件（控制指令）
{"type": "ACTION", "action": "PAUSE"}  // 暂停视频
{"type": "ACTION", "action": "PLAY"}   // 播放视频

// 服务器 -> 插件（状态更新）
{"type": "STATUS_UPDATE", "data": {
  "state": "FOCUSED",
  "pitch": 0.5,
  "yaw": -1.2,
  "eye_distance": 0.18
}}

// 插件 -> 服务器（配置修改）
{"type": "SET_CONFIG", "key": "YAW_THRESHOLD", "value": 5.0}
{"type": "SET_CONFIG", "key": "calibrate", "value": true}
```

## 故障排除

### 服务器无法启动

**问题**: `无法打开摄像头`
- 检查摄像头是否被其他应用占用
- macOS: 授予终端摄像头权限（系统设置 → 隐私与安全性 → 摄像头）

**问题**: `Address already in use`
- 端口 8765 被占用，修改 `config.py` 中的 `WS_PORT`

### 插件无法连接

**检查**: Chrome 扩展程序页面 → 点击"详细信息" → 查看"Service Worker"日志

**常见原因**:
- Python 服务器未启动
- 防火墙拦截 localhost:8765
- 插件未正确加载

### 视频不响应

**检查**:
1. 点击扩展图标，查看顶部开关是否为**绿色**（已开启）
2. 浏览器控制台（F12）查看是否有 `[FaceCtrl]` 日志
3. 刷新页面重新加载插件
4. 检查扩展面板的连接状态是否显示"已连接"

### 检测不准确

- 点击扩展面板的 **"重新校准"** 按钮
- 调整扩展面板中的灵敏度滑块
- 确保光线充足，面部清晰可见
- 可在 `config.py` 中调整阈值参数

### 后台运行

默认配置下，服务器在后台运行，不显示摄像头窗口：
- 日志保存在 `server/facectrl_*.log` 文件中
- 终端只显示警告和错误信息
- 如需查看摄像头画面，修改 `config.py`: `SHOW_CAMERA_WINDOW = True`

## 技术栈

### Python 服务端
- `opencv-python`: 摄像头视频流
- `mediapipe`: 面部关键点检测
- `websockets`: WebSocket 服务器
- `keyboard`: 全局热键监听

### Chrome 插件
- Manifest V3
- WebSocket API
- Chrome Extension API



## 许可证

本项目仅供学习和个人使用。

## 致谢

基于以下开源项目：
- [MediaPipe](https://google.github.io/mediapipe/)
- [OpenCV](https://opencv.org/)
- [websockets](https://github.com/python-websockets/websockets)
