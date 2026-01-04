/**
 * FaceCtrl Content Script
 * 注入到 YouTube/Bilibili 页面，负责实际的视频控制
 */

console.log('[FaceCtrl] Content Script 已加载');

/**
 * 查找页面中的视频元素
 */
function findVideo() {
  return document.querySelector('video');
}

/**
 * 暂停视频
 */
function pauseVideo() {
  const video = findVideo();
  if (!video) {
    console.debug('[FaceCtrl] 未找到视频元素');
    return;
  }

  if (!video.paused) {
    video.pause();
    console.log('[FaceCtrl] 视频已暂停');
  } else {
    console.debug('[FaceCtrl] 视频已经处于暂停状态');
  }
}

/**
 * 播放视频
 */
function playVideo() {
  const video = findVideo();
  if (!video) {
    console.debug('[FaceCtrl] 未找到视频元素');
    return;
  }

  if (video.paused) {
    video.play().then(() => {
      console.log('[FaceCtrl] 视频已播放');
    }).catch((error) => {
      console.error('[FaceCtrl] 播放失败:', error);
    });
  } else {
    console.debug('[FaceCtrl] 视频已经在播放');
  }
}

/**
 * 监听来自 Background 的消息
 */
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  console.log('[FaceCtrl] 收到消息:', message);

  switch (message.type) {
    case 'PAUSE_VIDEO':
      pauseVideo();
      sendResponse({ success: true });
      break;

    case 'PLAY_VIDEO':
      playVideo();
      sendResponse({ success: true });
      break;

    default:
      console.warn('[FaceCtrl] 未知消息类型:', message.type);
      sendResponse({ success: false, error: 'Unknown message type' });
  }

  return true; // 保持消息通道开启（异步响应）
});

// 页面加载完成后的初始化
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => {
    console.log('[FaceCtrl] DOM 已加载完成');
  });
} else {
  console.log('[FaceCtrl] Content Script 已就绪');
}
