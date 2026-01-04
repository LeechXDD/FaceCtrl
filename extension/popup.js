/**
 * FaceCtrl Popup Script
 * 提供可视化控制界面
 */

// 状态颜色映射
const STATE_COLORS = {
  'FOCUSED': { bg: '#10b981', label: '注视屏幕' },
  'DISTRACTED': { bg: '#f59e0b', label: '视线偏离' },
  'TOO_CLOSE': { bg: '#ef4444', label: '距离过近' },
  'PASSIVE': { bg: '#6b7280', label: '休息模式' }
};

// DOM 元素
let elements = {};

/**
 * 初始化
 */
document.addEventListener('DOMContentLoaded', () => {
  console.log('[FaceCtrl Popup] 初始化');

  // 获取 DOM 元素
  elements = {
    connectionStatus: document.getElementById('connection-status'),
    statusText: document.querySelector('.status-text'),
    stateIndicator: document.getElementById('state-indicator'),
    stateLabel: document.getElementById('state-label'),

    // 开关
    distanceCheckToggle: document.getElementById('distance-check-toggle'),
    detectionToggle: document.getElementById('detection-toggle'),

    // 滑块
    yawThreshold: document.getElementById('yaw-threshold'),
    pitchThreshold: document.getElementById('pitch-threshold'),
    distanceThreshold: document.getElementById('distance-threshold'),
  };

  // 初始化事件监听器
  setupEventListeners();

  // 请求初始状态
  requestStatus();

  // 监听来自 background 的消息
  chrome.runtime.onMessage.addListener(handleBackgroundMessage);

  // 校准按钮
  document.getElementById('calibrate-btn').addEventListener('click', () => {
    sendConfig('calibrate', true);
    showNotification('正在校准，请保持当前姿势...');
  });
});

/**
 * 设置事件监听器
 */
function setupEventListeners() {
  // 开关事件
  elements.distanceCheckToggle.addEventListener('change', (e) => {
    sendConfig('ENABLE_DISTANCE_CHECK', e.target.checked);
  });

  elements.detectionToggle.addEventListener('change', (e) => {
    sendConfig('detection_enabled', e.target.checked);
  });

  // 滑块事件
  elements.yawThreshold.addEventListener('change', (e) => {
    sendConfig('YAW_THRESHOLD', parseFloat(e.target.value));
  });

  elements.pitchThreshold.addEventListener('change', (e) => {
    sendConfig('PITCH_THRESHOLD', parseFloat(e.target.value));
  });

  elements.distanceThreshold.addEventListener('change', (e) => {
    sendConfig('DISTANCE_THRESHOLD', parseFloat(e.target.value));
  });
}

/**
 * 请求当前状态
 */
function requestStatus() {
  chrome.runtime.sendMessage({ type: 'GET_STATUS' }, (response) => {
    if (response) {
      updateConnectionStatus(response.connected);
      if (response.config) {
        updateConfigUI(response.config);
      }
      if (response.status) {
        updateStatusUI(response.status);
      }
    }
  });
}

/**
 * 发送配置修改请求
 */
function sendConfig(key, value) {
  console.log('[FaceCtrl Popup] 发送配置:', key, value);
  chrome.runtime.sendMessage({
    type: 'SET_CONFIG',
    key: key,
    value: value
  });
}

/**
 * 处理来自 background 的消息
 */
function handleBackgroundMessage(message) {
  console.log('[FaceCtrl Popup] 收到消息:', message);

  switch (message.type) {
    case 'CONFIG_UPDATE':
      updateConfigUI(message.config);
      updateConnectionStatus(true);
      break;

    case 'STATUS_UPDATE':
      updateStatusUI(message.status);
      break;
  }
}

/**
 * 更新连接状态
 */
function updateConnectionStatus(connected) {
  if (connected) {
    elements.connectionStatus.classList.remove('disconnected');
    elements.connectionStatus.classList.add('connected');
    elements.statusText.textContent = '已连接';
  } else {
    elements.connectionStatus.classList.remove('connected');
    elements.connectionStatus.classList.add('disconnected');
    elements.statusText.textContent = '未连接';

    // 服务器断开时，中间状态指示器也显示"未连接"
    elements.stateIndicator.style.backgroundColor = '#6b7280';
    elements.stateLabel.textContent = '未连接';
  }
}

/**
 * 更新配置 UI
 */
function updateConfigUI(config) {
  console.log('[FaceCtrl Popup] 更新配置 UI:', config);

  // 更新开关
  elements.distanceCheckToggle.checked = config.ENABLE_DISTANCE_CHECK || false;
  elements.detectionToggle.checked = config.detection_enabled !== false;

  // 更新滑块
  if (config.YAW_THRESHOLD !== undefined) {
    elements.yawThreshold.value = config.YAW_THRESHOLD;
  }

  if (config.PITCH_THRESHOLD !== undefined) {
    elements.pitchThreshold.value = config.PITCH_THRESHOLD;
  }

  if (config.DISTANCE_THRESHOLD !== undefined) {
    elements.distanceThreshold.value = config.DISTANCE_THRESHOLD;
  }
}

/**
 * 更新状态 UI
 */
function updateStatusUI(status) {
  console.log('[FaceCtrl Popup] 更新状态 UI:', status);

  // 更新状态指示器
  const stateInfo = STATE_COLORS[status.state] || { bg: '#6b7280', label: '未知' };
  elements.stateIndicator.style.backgroundColor = stateInfo.bg;
  elements.stateLabel.textContent = stateInfo.label;
}

/**
 * 显示提示消息
 */
function showNotification(message) {
  // 简单实现：修改状态标签文本
  const originalText = elements.stateLabel.textContent;
  elements.stateLabel.textContent = message;

  setTimeout(() => {
    // 2秒后恢复
    elements.stateLabel.textContent = originalText;
  }, 2000);
}
