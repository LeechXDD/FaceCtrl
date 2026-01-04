# 项目规格书：FaceCtrl (混合架构版)

## 1. 项目概述 (Project Overview)
**FaceCtrl** 是基于头部姿态检测的智能媒体控制工具

它通过**本地 Python 应用**检测用户的头部姿态和距离，并通过 **WebSocket** 指挥 **Chrome 插件**自动控制视频播放。

### 核心架构决策 (Architecture Decision)
采用 **Hybrid Architecture (混合架构)**：
* **服务端 (Python Native App):** 负责高性能视觉计算 (MediaPipe)，不占用浏览器资源，且不依赖操作系统底层控制权限 (No Automation Permission needed)。
* **客户端 (Chrome Extension):** 负责接收指令并操作网页 DOM，避开“模拟按键”带来的输入法干扰和焦点丢失问题。

---

## 2. 技术栈 (Tech Stack)

### 2.1 Python 服务端 (The Brain)
* **Python Version:** 3.10+
* **核心库:**
    * `opencv-python`: 摄像头视频流捕获。
    * `mediapipe`: 面部网格检测 (使用 `mp.solutions` 接口以简化打包)。
    * `websockets`: 搭建轻量级 WebSocket Server，用于广播控制指令。
    * *(注意：移除所有 pyautogui, winsdk, applescript 相关依赖)*

### 2.2 Chrome 插件端 (The Hand)
* **API 标准:** Manifest V3
* **核心权限:** `scripting`, `activeTab`
* **主机权限:** `*://*.youtube.com/*`, `*://*.bilibili.com/*`

---

## 3. 详细功能设计

### 3.1 Python 端逻辑 (`server/main.py`)

#### A. 视觉处理 (Visual Processing)
1.  **捕获:** 读取 OpenCV 摄像头帧。
2.  **检测:** 运行 MediaPipe Face Mesh，获取 468 个关键点。
3.  **计算:**
    * **Yaw (左右偏转):** 计算鼻尖相对于两眼中心的水平偏移比率。
    * **Pitch (上下俯仰):** 计算鼻尖相对于面部垂直中轴的偏移比率。
    * **Distance (距离):** 计算两眼瞳孔的欧几里得距离，并归一化（除以图像宽度）。

#### B. 状态机 (State Machine)
维护以下状态，并引入防抖 (Debounce Time: 0.5s)：
* `FOCUSED`: 用户注视屏幕 (Yaw/Pitch 在阈值内)。
* `DISTRACTED`: 用户转头或低头/抬头。
* `TOO_CLOSE`: 用户距离屏幕太近 (Distance > Threshold)。
* `PASSIVE`: 用户手动开启了“休息模式” (通过 F10 键)。

#### C. 通信 (Communication)
* 启动 WebSocket Server 监听 `localhost:8765`。
* 当状态发生**改变**时，广播 JSON 消息：
    * `{"action": "PAUSE"}` (当变为 DISTRACTED 或 TOO_CLOSE)
    * `{"action": "PLAY"}` (当变为 FOCUSED)
* **特殊逻辑:** 如果处于 `PASSIVE` 模式，不发送任何指令。

#### D. 本地交互 (Hotkeys)
虽然控制权移交给了插件，但 Python 端仍保留用于“校准”的快捷键 (建议使用 `keyboard` 库监听全局热键)：
* **F9:** 校准 (Calibration) - 将当前头姿设为“中心点 (Zero Offset)”。
* **F10:** 模式切换 (Toggle Mode) - 切换 Active/Passive 模式（看直播防打扰）。

### 3.2 插件端逻辑 (`extension/`)

#### A. `manifest.json`
* 定义 Background Service Worker。
* 声明对 YouTube 和 Bilibili 的权限。

#### B. `background.js` (连接器)
1.  插件启动时，尝试连接 `ws://localhost:8765`。
2.  **断线重连:** 如果连接断开，每隔 3 秒尝试重连（确保 Python 重启后插件能自动恢复）。
3.  **消息分发:**
    * 收到 `{"action": "PAUSE"}` -> 查找当前所有 YouTube/Bilibili 的 Tab -> 向它们发送 `PAUSE_VIDEO` 内部消息。
    * 收到 `{"action": "PLAY"}` -> 同上，发送 `PLAY_VIDEO`。

#### C. `content.js` (执行者)
1.  注入到目标页面。
2.  监听来自 `background.js` 的消息。
3.  **DOM 操作:**
    * `PAUSE_VIDEO`: 执行 `document.querySelector('video').pause()`。
    * `PLAY_VIDEO`: 执行 `document.querySelector('video').play()`。
    * *(可选优化)*: 检查 `video.paused` 状态，避免重复操作。

---

## 4. 目录结构规范 (Project Structure)

请按照以下结构生成代码，保持整洁：

```text
FaceCtrl/
├── server/
│   ├── main.py            # Python 主程序 (CV + WebSocket)
│   ├── config.py          # 阈值配置文件 (YAW_THRESHOLD, DISTANCE_THRESHOLD 等)
│   └── requirements.txt   # 依赖列表
├── extension/
│   ├── manifest.json
│   ├── background.js
│   ├── content.js
│   └── icons/             # (Claude 可跳过生成图标文件，说明即可)
└── README.md              # 使用说明