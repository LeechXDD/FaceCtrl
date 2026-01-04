#!/usr/bin/env python3
"""
FaceCtrl Server - 混合架构版
Python 后端：负责视觉计算 + WebSocket 广播
"""

import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import numpy as np
import asyncio
import websockets
import keyboard
import logging
import json
import time
import os
from enum import Enum
from datetime import datetime
from collections import deque

# 导入配置
import config

# ============================================================================
# 日志系统设置
# ============================================================================

def setup_logger():
    """设置日志系统"""
    logger = logging.getLogger('FaceCtrl')
    logger.setLevel(logging.DEBUG)  # 设置为最低级别，由 Handler 控制

    # 文件处理器
    log_filename = f'facectrl_{datetime.now().strftime("%Y%m%d_%H%M%S")}.log'
    file_handler = logging.FileHandler(log_filename, encoding='utf-8')
    file_handler.setLevel(getattr(logging, config.FILE_LOG_LEVEL))

    # 格式化器
    formatter = logging.Formatter(
        '%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%H:%M:%S'
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    # 控制台处理器（根据配置决定是否添加）
    if config.LOG_TO_CONSOLE:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(getattr(logging, config.CONSOLE_LOG_LEVEL))
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    return logger

logger = setup_logger()

# ============================================================================
# 状态定义
# ============================================================================

class UserState(Enum):
    """用户状态枚举"""
    FOCUSED = "FOCUSED"          # 注视屏幕
    DISTRACTED = "DISTRACTED"    # 视线偏离
    TOO_CLOSE = "TOO_CLOSE"      # 距离过近
    PASSIVE = "PASSIVE"          # 休息模式（F10 开启）

# ============================================================================
# 视觉处理类
# ============================================================================

class FaceDetector:
    """面部检测和姿态估算（使用 MediaPipe）"""

    def __init__(self, img_width, img_height):
        """初始化面部检测器"""
        self.img_width = img_width
        self.img_height = img_height
        self.frame_timestamp_ms = 0

        # 加载 MediaPipe Face Landmarker 模型
        model_path = os.path.join(os.path.dirname(__file__), 'face_landmarker.task')
        if not os.path.exists(model_path):
            raise FileNotFoundError(
                f"模型文件未找到: {model_path}\n"
                f"请下载模型文件:\n"
                f"  wget https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task\n"
                f"  或访问: https://developers.google.com/mediapipe/solutions/vision/face_landmarker#models"
            )

        base_options = python.BaseOptions(model_asset_path=model_path)
        options = vision.FaceLandmarkerOptions(
            base_options=base_options,
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5
        )
        self.face_landmarker = vision.FaceLandmarker.create_from_options(options)

        logger.info("FaceDetector 初始化完成（MediaPipe Tasks API）")

    def process_frame(self, frame):
        """
        处理单帧图像
        返回: (pitch, yaw, eye_distance)
        """
        # 转换为 MediaPipe Image 对象
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)

        # 使用时间戳处理视频帧
        self.frame_timestamp_ms += 33  # 约 30fps
        results = self.face_landmarker.detect_for_video(mp_image, self.frame_timestamp_ms)

        if not results.face_landmarks or len(results.face_landmarks) == 0:
            return None, None, None

        # 获取第一个检测到的面部的关键点
        landmarks = results.face_landmarks[0]

        # 计算头部姿态
        pitch, yaw = self._calculate_head_pose(landmarks)

        # 计算归一化瞳距
        eye_distance = self._calculate_eye_distance(landmarks)

        return pitch, yaw, eye_distance

    def _calculate_head_pose(self, landmarks):
        """计算头部姿态（简化算法）"""
        nose_tip = landmarks[1]
        left_eye = landmarks[33]
        right_eye = landmarks[263]
        chin = landmarks[152]
        forehead = landmarks[10]

        # Yaw（左右转头）- 取反修正镜像
        eye_center_x = (left_eye.x + right_eye.x) / 2
        yaw = -(nose_tip.x - eye_center_x) * 100

        # Pitch（上下点头）
        face_height = chin.y - forehead.y
        face_center_y = (forehead.y + chin.y) / 2
        pitch = (nose_tip.y - face_center_y) / face_height * 100

        return pitch, yaw

    def _calculate_eye_distance(self, landmarks):
        """计算归一化瞳距"""
        left_eye = landmarks[468] if len(landmarks) > 468 else landmarks[33]
        right_eye = landmarks[473] if len(landmarks) > 473 else landmarks[263]

        distance = np.sqrt(
            (left_eye.x - right_eye.x) ** 2 +
            (left_eye.y - right_eye.y) ** 2
        )

        return distance

    def close(self):
        """释放资源"""
        self.face_landmarker.close()

# ============================================================================
# 状态机类
# ============================================================================

class StateManager:
    """状态管理器（带智能防抖和校准）"""

    def __init__(self):
        self.current_state = UserState.FOCUSED

        # 校准偏移量
        self.yaw_offset = 0.0
        self.pitch_offset = 0.0

        # 智能防抖：记录连续帧计数
        self.consecutive_frames = 0
        self.pending_state = None

        logger.info("StateManager 初始化完成")

    def calibrate(self, pitch, yaw):
        """校准零点偏移（F9 功能）"""
        self.pitch_offset = pitch
        self.yaw_offset = yaw
        logger.info(f"校准完成 - Pitch: {pitch:.2f}, Yaw: {yaw:.2f}")

    def update(self, pitch, yaw, eye_distance):
        """
        更新状态（智能防抖）
        返回: (新状态, 是否发生状态切换)
        """
        # 检测不到脸 → 视为 DISTRACTED（人离开了）
        # 使用更短的防抖时间（1秒）快速暂停
        if pitch is None or yaw is None:
            frame_state = UserState.DISTRACTED

            # 使用相同的防抖逻辑
            if frame_state == self.current_state:
                return self.current_state, False

            if frame_state != self.pending_state:
                self.consecutive_frames = 1
                self.pending_state = frame_state
                return self.current_state, False

            self.consecutive_frames += 1
            # 检测不到脸时使用 1 秒快速暂停
            required_frames = int(1.0 * config.FPS)

            if self.consecutive_frames >= required_frames:
                old_state = self.current_state
                self.current_state = frame_state
                self.consecutive_frames = 0
                self.pending_state = None
                logger.info(f"状态切换: {old_state.value} -> {self.current_state.value} (未检测到脸)")
                return self.current_state, True

            return self.current_state, False

        # 应用校准偏移
        adjusted_pitch = pitch - self.pitch_offset
        adjusted_yaw = yaw - self.yaw_offset

        # 确定当前帧的状态
        frame_state = self._determine_state(adjusted_pitch, adjusted_yaw, eye_distance)

        # 如果帧状态与当前状态相同，重置计数器
        if frame_state == self.current_state:
            self.consecutive_frames = 0
            self.pending_state = None
            return self.current_state, False

        # 如果帧状态与待切换状态不同，重置计数器
        if frame_state != self.pending_state:
            self.consecutive_frames = 1
            self.pending_state = frame_state
            return self.current_state, False

        # 累加连续帧
        self.consecutive_frames += 1

        # 根据不同的状态转换，使用不同的阈值
        required_frames = self._get_required_frames(self.current_state, frame_state)

        # 达到阈值，切换状态
        if self.consecutive_frames >= required_frames:
            old_state = self.current_state
            self.current_state = frame_state
            self.consecutive_frames = 0
            self.pending_state = None
            logger.info(f"状态切换: {old_state.value} -> {self.current_state.value}")
            return self.current_state, True

        return self.current_state, False

    def _get_required_frames(self, from_state, to_state):
        """
        根据状态转换类型，返回所需的连续帧数
        核心：暂停要慢（避免误触），恢复要快（避免等太久）
        """
        # FOCUSED → DISTRACTED: 需要更多帧（2.5 秒）避免误暂停
        if from_state == UserState.FOCUSED and to_state == UserState.DISTRACTED:
            return int(config.DEBOUNCE_TIME_DISTRACTED * config.FPS)

        # DISTRACTED → FOCUSED: 需要较少帧（1.0 秒）快速恢复播放
        if from_state == UserState.DISTRACTED and to_state == UserState.FOCUSED:
            return int(config.DEBOUNCE_TIME_FOCUSED * config.FPS)

        # 其他状态转换使用默认值
        return config.DEBOUNCE_FRAMES

    def _determine_state(self, pitch, yaw, eye_distance):
        """根据角度和距离确定状态"""
        # 距离检查（最高优先级）
        if config.ENABLE_DISTANCE_CHECK and eye_distance is not None:
            if eye_distance > config.DISTANCE_THRESHOLD:
                return UserState.TOO_CLOSE

        # 角度检查
        if abs(yaw) > config.YAW_THRESHOLD or abs(pitch) > config.PITCH_THRESHOLD:
            return UserState.DISTRACTED

        return UserState.FOCUSED

# ============================================================================
# WebSocket 服务器
# ============================================================================

class WebSocketServer:
    """WebSocket 服务器（双向通信：控制指令 + 配置管理）"""

    def __init__(self, app=None):
        self.clients = set()
        self.last_action = None  # 避免重复发送相同指令
        self.app = app  # 引用主应用实例

    def set_app(self, app):
        """设置主应用实例引用"""
        self.app = app

    async def register(self, websocket):
        """注册新客户端"""
        self.clients.add(websocket)
        logger.info(f"客户端已连接 - 当前连接数: {len(self.clients)}")

        # 发送当前配置给新连接的客户端
        await self.send_config(websocket)

    async def unregister(self, websocket):
        """注销客户端"""
        self.clients.discard(websocket)
        logger.info(f"客户端已断开 - 当前连接数: {len(self.clients)}")

    async def broadcast(self, action):
        """广播控制指令到所有客户端"""
        # 避免重复发送相同指令
        if action == self.last_action:
            return

        self.last_action = action

        if not self.clients:
            logger.warning(f"无客户端连接，跳过广播: {action}")
            return

        message = json.dumps({"type": "ACTION", "action": action})
        logger.info(f"广播指令 -> {message}")

        await self._send_to_all(message)

    async def broadcast_status(self, status_data):
        """广播状态更新到所有客户端"""
        if not self.clients:
            return

        message = json.dumps({"type": "STATUS_UPDATE", "data": status_data})
        await self._send_to_all(message)

    async def send_config(self, websocket=None):
        """发送当前配置（单个客户端或广播）"""
        config_data = {
            "ENABLE_DISTANCE_CHECK": config.ENABLE_DISTANCE_CHECK,
            "DISTANCE_THRESHOLD": config.DISTANCE_THRESHOLD,
            "YAW_THRESHOLD": config.YAW_THRESHOLD,
            "PITCH_THRESHOLD": config.PITCH_THRESHOLD,
            "DEBOUNCE_TIME": config.DEBOUNCE_TIME,
        }

        if self.app:
            config_data["detection_enabled"] = self.app.detection_enabled

        message = json.dumps({"type": "CONFIG", "data": config_data})

        if websocket:
            # 发送给单个客户端
            try:
                await websocket.send(message)
            except websockets.exceptions.ConnectionClosed:
                pass
        else:
            # 广播给所有客户端
            await self._send_to_all(message)

    async def _send_to_all(self, message):
        """发送消息到所有客户端"""
        websockets_to_remove = set()
        for websocket in self.clients:
            try:
                await websocket.send(message)
            except websockets.exceptions.ConnectionClosed:
                websockets_to_remove.add(websocket)

        # 清理断开的连接
        for websocket in websockets_to_remove:
            await self.unregister(websocket)

    async def handle_message(self, websocket, message):
        """处理来自客户端的消息"""
        try:
            data = json.loads(message)
            msg_type = data.get("type")

            if msg_type == "GET_CONFIG":
                # 请求当前配置
                await self.send_config(websocket)

            elif msg_type == "SET_CONFIG":
                # 修改配置
                key = data.get("key")
                value = data.get("value")
                await self.handle_set_config(key, value)

            elif msg_type == "PING":
                # 心跳响应
                await websocket.send(json.dumps({"type": "PONG"}))

            else:
                logger.warning(f"未知消息类型: {msg_type}")

        except json.JSONDecodeError:
            logger.error(f"无效的 JSON 消息: {message}")
        except Exception as e:
            logger.error(f"处理消息时出错: {e}")

    async def handle_set_config(self, key, value):
        """处理配置修改请求"""
        logger.info(f"收到配置修改请求: {key} = {value}")

        # 修改配置
        if key == "ENABLE_DISTANCE_CHECK":
            config.ENABLE_DISTANCE_CHECK = bool(value)
        elif key == "DISTANCE_THRESHOLD":
            config.DISTANCE_THRESHOLD = float(value)
        elif key == "YAW_THRESHOLD":
            config.YAW_THRESHOLD = float(value)
        elif key == "PITCH_THRESHOLD":
            config.PITCH_THRESHOLD = float(value)
        elif key == "DEBOUNCE_TIME":
            config.DEBOUNCE_TIME = float(value)
            config.DEBOUNCE_FRAMES = int(config.DEBOUNCE_TIME * config.FPS)
        elif key == "detection_enabled" and self.app:
            self.app.detection_enabled = bool(value)
            logger.info(f"检测功能: {'开启' if value else '关闭'}")
        elif key == "calibrate" and self.app:
            # 请求校准
            self.app.calibration_requested = True
            logger.info("收到校准请求，将在下一帧校准")
            return  # 校准不需要广播配置
        else:
            logger.warning(f"未知配置项: {key}")
            return

        # 广播更新后的配置
        await self.send_config()
        logger.info(f"配置已更新并广播: {key} = {value}")

    async def handler(self, websocket):
        """WebSocket 连接处理器"""
        await self.register(websocket)
        try:
            # 接收并处理客户端消息
            async for message in websocket:
                await self.handle_message(websocket, message)
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            await self.unregister(websocket)

# ============================================================================
# 主应用类
# ============================================================================

class FaceCtrlApp:
    """FaceCtrl 主应用（混合架构版）"""

    def __init__(self):
        self.cap = None
        self.detector = None
        self.state_manager = StateManager()
        self.ws_server = WebSocketServer()
        self.ws_server.set_app(self)  # 设置应用引用

        # 运行时配置
        self.detection_enabled = True  # 检测功能总开关
        self.last_pitch = 0.0  # 用于状态广播
        self.last_yaw = 0.0

        # 统计信息
        self.frame_count = 0
        self.start_time = time.time()
        self.status_broadcast_counter = 0  # 状态广播计数器

        # 热键回调
        self.calibration_requested = True  # 启动时自动校准

        logger.info("="*60)
        logger.info("FaceCtrl 混合架构版 - 初始化")
        logger.info(f"WebSocket Server: {config.WS_HOST}:{config.WS_PORT}")
        logger.info(f"阈值: YAW={config.YAW_THRESHOLD}, PITCH={config.PITCH_THRESHOLD}")
        logger.info("="*60)

    def setup_camera(self):
        """初始化摄像头"""
        self.cap = cv2.VideoCapture(config.CAMERA_INDEX)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.CAMERA_WIDTH)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.CAMERA_HEIGHT)
        self.cap.set(cv2.CAP_PROP_FPS, config.FPS)

        if not self.cap.isOpened():
            logger.error("无法打开摄像头")
            return False

        self.detector = FaceDetector(config.CAMERA_WIDTH, config.CAMERA_HEIGHT)
        logger.info(f"摄像头初始化成功 - 分辨率: {config.CAMERA_WIDTH}x{config.CAMERA_HEIGHT}")
        return True

    def setup_hotkeys(self):
        """设置全局热键"""
        keyboard.add_hotkey('f9', self.on_f9_calibrate)
        logger.info("热键设置完成 - F9: 校准")

    def on_f9_calibrate(self):
        """F9: 校准"""
        self.calibration_requested = True

    async def vision_loop(self):
        """视觉处理循环（在独立线程中运行）"""
        logger.info("视觉处理循环启动")

        while True:
            ret, frame = self.cap.read()
            if not ret:
                logger.warning("无法读取摄像头帧")
                await asyncio.sleep(0.1)
                continue

            # 镜像翻转
            frame = cv2.flip(frame, 1)

            # 处理帧
            pitch, yaw, eye_distance = self.detector.process_frame(frame)

            # 校准处理
            if self.calibration_requested and pitch is not None:
                self.state_manager.calibrate(pitch, yaw)
                self.calibration_requested = False

            # 更新状态（始终调用 update，即使检测不到脸）
            user_state, state_changed = self.state_manager.update(pitch, yaw, eye_distance)

            # 状态切换时发送 WebSocket 消息（只有检测启用时）
            if state_changed and self.detection_enabled:
                action = self.get_action_from_state(user_state)
                if action:
                    await self.ws_server.broadcast(action)

            # 定期广播状态更新（每 30 帧 = 约 1 秒）
            self.status_broadcast_counter += 1
            if self.status_broadcast_counter >= 30:
                self.status_broadcast_counter = 0
                await self.broadcast_status(user_state, pitch, yaw, eye_distance)

            # 绘制调试信息或提示（仅在显示窗口时）
            if config.SHOW_CAMERA_WINDOW:
                if pitch is not None:
                    self.last_pitch = pitch
                    self.last_yaw = yaw
                    self.draw_debug_info(frame, pitch, yaw, eye_distance, user_state)
                else:
                    cv2.putText(frame, "No Face Detected", (10, 30),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

                # 显示帧
                cv2.imshow('FaceCtrl Server', frame)

                # 按键检测
                key = cv2.waitKey(1) & 0xFF
                if key == ord('q') or key == ord('Q'):
                    logger.info("用户按下 Q 键，退出程序")
                    break
            else:
                # 后台运行模式，仍需更新 last_pitch/yaw
                if pitch is not None:
                    self.last_pitch = pitch
                    self.last_yaw = yaw

            self.frame_count += 1
            await asyncio.sleep(0.001)  # 让出控制权给 WebSocket

    def get_action_from_state(self, state):
        """根据状态确定要发送的动作"""
        if state == UserState.PASSIVE:
            return None  # 休息模式不发送任何指令

        if state in [UserState.DISTRACTED, UserState.TOO_CLOSE]:
            return "PAUSE"
        elif state == UserState.FOCUSED:
            return "PLAY"

        return None

    async def broadcast_status(self, state, pitch, yaw, eye_distance):
        """广播当前状态到所有客户端"""
        # 处理 None 值
        if pitch is not None and yaw is not None:
            adjusted_pitch = pitch - self.state_manager.pitch_offset
            adjusted_yaw = yaw - self.state_manager.yaw_offset
        else:
            adjusted_pitch = None
            adjusted_yaw = None

        status_data = {
            "state": state.value,
            "pitch": round(adjusted_pitch, 2) if adjusted_pitch is not None else None,
            "yaw": round(adjusted_yaw, 2) if adjusted_yaw is not None else None,
            "eye_distance": round(eye_distance, 3) if eye_distance else None,
            "clients_count": len(self.ws_server.clients),
            "detection_enabled": self.detection_enabled,
        }

        await self.ws_server.broadcast_status(status_data)

    def draw_debug_info(self, frame, pitch, yaw, eye_distance, state):
        """在画面上绘制调试信息"""
        adjusted_pitch = pitch - self.state_manager.pitch_offset
        adjusted_yaw = yaw - self.state_manager.yaw_offset

        # 状态颜色
        state_colors = {
            UserState.FOCUSED: (0, 255, 0),
            UserState.DISTRACTED: (0, 165, 255),
            UserState.TOO_CLOSE: (0, 0, 255),
            UserState.PASSIVE: (128, 128, 128)
        }

        color = state_colors.get(state, (255, 255, 255))

        y_offset = 30
        cv2.putText(frame, f"State: {state.value}", (10, y_offset),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)

        y_offset += 30
        cv2.putText(frame, f"Yaw: {adjusted_yaw:.1f}", (10, y_offset),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

        y_offset += 25
        cv2.putText(frame, f"Pitch: {adjusted_pitch:.1f}", (10, y_offset),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

        y_offset += 25
        cv2.putText(frame, f"Clients: {len(self.ws_server.clients)}", (10, y_offset),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)

    async def run(self):
        """主运行循环"""
        if not self.setup_camera():
            return

        self.setup_hotkeys()

        # 启动 WebSocket 服务器
        server = await websockets.serve(
            self.ws_server.handler,
            config.WS_HOST,
            config.WS_PORT
        )

        logger.info(f"WebSocket 服务器已启动 - ws://{config.WS_HOST}:{config.WS_PORT}")
        print("\n" + "="*60)
        print("FaceCtrl Server 正在运行...")
        print(f"WebSocket: ws://{config.WS_HOST}:{config.WS_PORT}")

        if config.SHOW_CAMERA_WINDOW:
            print("按 Q 键退出 | F9: 校准（仅窗口模式）")
        else:
            print("按 Ctrl+C 退出 | F9: 校准")

        print("="*60 + "\n")

        # 同时运行视觉循环和 WebSocket 服务器
        try:
            await self.vision_loop()
        finally:
            self.cleanup()
            server.close()
            await server.wait_closed()

    def cleanup(self):
        """清理资源"""
        logger.info("清理资源...")

        if self.cap:
            self.cap.release()

        if self.detector:
            self.detector.close()

        cv2.destroyAllWindows()
        keyboard.unhook_all()

        elapsed = time.time() - self.start_time
        logger.info(f"运行时间: {elapsed:.2f}秒, 总帧数: {self.frame_count}")
        logger.info("程序退出")

# ============================================================================
# 程序入口
# ============================================================================

def main():
    """主入口函数"""
    app = FaceCtrlApp()
    asyncio.run(app.run())

if __name__ == "__main__":
    main()
