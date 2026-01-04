/**
 * FaceCtrl Background Service Worker
 * 负责与 Python WebSocket 服务器双向通信，并分发指令到 Content Scripts 和 Popup
 */

const WS_URL = 'ws://localhost:8765';
const RECONNECT_INTERVAL = 3000; // 3 秒重连

let ws = null;
let reconnectTimeout = null;
let currentConfig = {};  // 存储当前配置
let currentStatus = {};  // 存储当前状态

/**
 * 连接到 WebSocket 服务器
 */
function connectWebSocket() {
  console.log('[FaceCtrl] 尝试连接 WebSocket:', WS_URL);

  ws = new WebSocket(WS_URL);

  ws.onopen = () => {
    console.log('[FaceCtrl] WebSocket 已连接');
    // 清除重连定时器
    if (reconnectTimeout) {
      clearTimeout(reconnectTimeout);
      reconnectTimeout = null;
    }

    // 请求当前配置
    sendMessage({ type: 'GET_CONFIG' });
  };

  ws.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      console.log('[FaceCtrl] 收到消息:', data);

      handleServerMessage(data);
    } catch (error) {
      console.error('[FaceCtrl] 解析消息失败:', error);
    }
  };

  ws.onerror = (error) => {
    console.error('[FaceCtrl] WebSocket 错误:', error);
  };

  ws.onclose = () => {
    console.log('[FaceCtrl] WebSocket 已断开，将在 3 秒后重连...');
    ws = null;

    // 设置重连定时器
    reconnectTimeout = setTimeout(connectWebSocket, RECONNECT_INTERVAL);
  };
}

/**
 * 处理来自服务器的消息
 */
function handleServerMessage(data) {
  const { type } = data;

  switch (type) {
    case 'ACTION':
      // 视频控制指令
      handleAction(data.action);
      break;

    case 'CONFIG':
      // 配置更新
      currentConfig = data.data;
      console.log('[FaceCtrl] 配置已更新:', currentConfig);
      // 通知 Popup
      notifyPopup({ type: 'CONFIG_UPDATE', config: currentConfig });
      break;

    case 'STATUS_UPDATE':
      // 状态更新
      currentStatus = data.data;
      // 通知 Popup
      notifyPopup({ type: 'STATUS_UPDATE', status: currentStatus });
      break;

    case 'PONG':
      // 心跳响应
      break;

    default:
      console.warn('[FaceCtrl] 未知消息类型:', type);
  }
}

/**
 * 发送消息到服务器
 */
function sendMessage(message) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(message));
    console.log('[FaceCtrl] 发送消息到服务器:', message);
  } else {
    console.warn('[FaceCtrl] WebSocket 未连接，无法发送消息');
  }
}

/**
 * 通知 Popup 更新
 */
function notifyPopup(message) {
  // 通过 runtime.sendMessage 通知 Popup
  chrome.runtime.sendMessage(message).catch(() => {
    // Popup 未打开时会失败，忽略错误
  });
}

/**
 * 处理来自服务器的指令
 */
async function handleAction(action) {
  if (!action) return;

  // 查询所有符合条件的标签页（YouTube 和 Bilibili）
  const tabs = await chrome.tabs.query({
    url: ['*://*.youtube.com/*', '*://*.bilibili.com/*']
  });

  console.log(`[FaceCtrl] 找到 ${tabs.length} 个视频标签页`);

  // 向所有匹配的标签页发送消息
  for (const tab of tabs) {
    try {
      await chrome.tabs.sendMessage(tab.id, {
        type: action === 'PAUSE' ? 'PAUSE_VIDEO' : 'PLAY_VIDEO'
      });
      console.log(`[FaceCtrl] 指令已发送到标签页 ${tab.id}: ${action}`);
    } catch (error) {
      // 忽略发送失败（可能是标签页还没加载完成）
      console.debug(`[FaceCtrl] 发送失败 (Tab ${tab.id}):`, error.message);
    }
  }
}

// 监听来自 Popup 的消息
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  console.log('[FaceCtrl] 收到消息:', message);

  switch (message.type) {
    case 'GET_STATUS':
      // Popup 请求当前状态
      sendResponse({
        connected: ws && ws.readyState === WebSocket.OPEN,
        config: currentConfig,
        status: currentStatus
      });
      break;

    case 'SET_CONFIG':
      // Popup 请求修改配置
      sendMessage({
        type: 'SET_CONFIG',
        key: message.key,
        value: message.value
      });
      sendResponse({ success: true });
      break;

    case 'GET_CONFIG':
      // Popup 请求配置
      sendMessage({ type: 'GET_CONFIG' });
      sendResponse({ success: true });
      break;

    default:
      sendResponse({ success: false, error: 'Unknown message type' });
  }

  return true; // 保持消息通道开启
});

// 插件启动时自动连接
console.log('[FaceCtrl] Background Service Worker 已启动');
connectWebSocket();

// 监听插件安装/更新事件
chrome.runtime.onInstalled.addListener((details) => {
  console.log('[FaceCtrl] 插件已安装/更新:', details.reason);
});
