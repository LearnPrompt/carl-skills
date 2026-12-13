const SESSION_KEY = "recordingSessions";
const PREFERRED_RATIO_KEY = "preferredRatio";
const RATIOS = Object.freeze({
  "4:3": [4, 3],
  "3:4": [3, 4],
  "16:9": [16, 9],
  "9:16": [9, 16],
  "1:1": [1, 1],
  "3:2": [3, 2]
});

async function getPreferredRatio() {
  const stored = (await chrome.storage.local.get(PREFERRED_RATIO_KEY))[PREFERRED_RATIO_KEY];
  return Object.hasOwn(RATIOS, stored) ? stored : "4:3";
}

async function getSessions() {
  return (await chrome.storage.session.get(SESSION_KEY))[SESSION_KEY] ?? {};
}

async function saveSessions(sessions) {
  await chrome.storage.session.set({ [SESSION_KEY]: sessions });
}

async function getActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  return tab;
}

async function pageMetrics(tabId) {
  const [result] = await chrome.scripting.executeScript({
    target: { tabId },
    func: () => ({
      innerWidth: window.innerWidth,
      innerHeight: window.innerHeight,
      outerWidth: window.outerWidth,
      outerHeight: window.outerHeight,
      availWidth: window.screen.availWidth,
      availHeight: window.screen.availHeight,
      availLeft: window.screen.availLeft ?? 0,
      availTop: window.screen.availTop ?? 0
    })
  });
  return result.result;
}

async function syncedMetrics(tabId, windowId) {
  let metrics;
  for (let attempt = 0; attempt < 20; attempt += 1) {
    const win = await chrome.windows.get(windowId);
    metrics = await pageMetrics(tabId);
    if (Math.abs(metrics.outerWidth - win.width) <= 1 &&
        Math.abs(metrics.outerHeight - win.height) <= 1) {
      return metrics;
    }
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  return metrics;
}

async function fitViewport(tabId, windowId, ratioKey) {
  if (!Object.hasOwn(RATIOS, ratioKey)) throw new Error("不支持这个画面比例");
  const [ratioWidth, ratioHeight] = RATIOS[ratioKey];
  // Chrome window dimensions include its title bar. Measure the actual web
  // viewport and compensate for that frame instead of assuming a fixed size.
  const metrics = await syncedMetrics(tabId, windowId);
  const win = await chrome.windows.get(windowId);
  const frameWidth = Math.max(0, win.width - metrics.innerWidth);
  const frameHeight = Math.max(0, win.height - metrics.innerHeight);
  // Use the largest exact-ratio viewport that fits in the display's usable area.
  // The title bar is part of the outer window, so reserve only its measured
  // size; an arbitrary cap or margin needlessly shrinks the recording area.
  const scale = Math.floor(
    Math.min(
      (metrics.availWidth - frameWidth) / ratioWidth,
      (metrics.availHeight - frameHeight) / ratioHeight
    )
  );
  const viewportWidth = ratioWidth * scale;
  const viewportHeight = ratioHeight * scale;
  if (viewportWidth < 300 || viewportHeight < 300) {
    throw new Error(`显示器空间不足，无法创建 ${ratioKey} 窗口`);
  }

  const targetWidth = viewportWidth + frameWidth;
  const targetHeight = viewportHeight + frameHeight;
  await chrome.windows.update(windowId, {
    state: "normal",
    width: targetWidth,
    height: targetHeight,
    left: Math.round(metrics.availLeft + (metrics.availWidth - targetWidth) / 2),
    top: Math.round(metrics.availTop + (metrics.availHeight - targetHeight) / 2)
  });

  // Window managers can round the first resize. Correct against the viewport
  // we actually got, then report its dimensions to the page controls.
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const actual = await syncedMetrics(tabId, windowId);
    const widthError = viewportWidth - actual.innerWidth;
    const heightError = viewportHeight - actual.innerHeight;
    if (Math.abs(widthError) <= 1 && Math.abs(heightError) <= 1) break;
    const current = await chrome.windows.get(windowId);
    await chrome.windows.update(windowId, {
      width: current.width + widthError,
      height: current.height + heightError
    });
  }
  const actual = await syncedMetrics(tabId, windowId);
  await chrome.tabs.sendMessage(tabId, {
    type: "viewport",
    ratio: ratioKey,
    width: actual.innerWidth,
    height: actual.innerHeight
  }).catch(() => {});
  return actual;
}

async function injectControls(tabId) {
  await chrome.scripting.executeScript({ target: { tabId }, files: ["content.js"] });
}

async function enterMode(tab) {
  if (!tab?.id || !tab.windowId || !/^https?:/.test(tab.url ?? "")) {
    throw new Error("请先打开普通网页，再启动录屏模式");
  }
  const originWindowId = tab.windowId;
  const originIndex = tab.index;
  const ratio = await getPreferredRatio();
  const originTabs = await chrome.tabs.query({ windowId: originWindowId });
  // Keep a single-tab source window alive so exit can truly return to it.
  const placeholder = originTabs.length === 1
    ? await chrome.tabs.create({ windowId: originWindowId, url: "about:blank", active: false })
    : null;
  let popup;
  try {
    popup = await chrome.windows.create({
      tabId: tab.id,
      type: "popup",
      focused: true,
      width: 1100,
      height: 830
    });
  } catch (error) {
    if (placeholder?.id) await chrome.tabs.remove(placeholder.id).catch(() => {});
    throw error;
  }
  const sessions = await getSessions();
  sessions[tab.id] = {
    originWindowId,
    originIndex,
    popupWindowId: popup.id,
    placeholderTabId: placeholder?.id,
    ratio
  };
  await saveSessions(sessions);
  try {
    await injectControls(tab.id);
    await fitViewport(tab.id, popup.id, ratio);
  } catch (error) {
    await exitMode(tab.id);
    throw error;
  }
}

async function exitMode(tabId) {
  const sessions = await getSessions();
  const session = sessions[tabId];
  if (!session) return;
  await chrome.tabs.sendMessage(tabId, { type: "cleanup" }).catch(() => {});
  try {
    await chrome.tabs.move(tabId, {
      windowId: session.originWindowId,
      index: session.originIndex
    });
    await chrome.tabs.update(tabId, { active: true });
    await chrome.windows.update(session.originWindowId, { focused: true });
  } catch {
    await chrome.windows.create({ tabId, type: "normal", focused: true });
  }
  if (session.placeholderTabId) {
    await chrome.tabs.remove(session.placeholderTabId).catch(() => {});
  }
  delete sessions[tabId];
  await saveSessions(sessions);
}

async function toggleMode(tab) {
  const sessions = await getSessions();
  if (sessions[tab?.id]) await exitMode(tab.id);
  else await enterMode(tab);
}

async function setRatio(tabId, ratioKey) {
  if (!Object.hasOwn(RATIOS, ratioKey)) throw new Error("不支持这个画面比例");
  const sessions = await getSessions();
  const session = sessions[tabId];
  if (!session) throw new Error("请先进入录屏模式");
  await fitViewport(tabId, session.popupWindowId, ratioKey);
  session.ratio = ratioKey;
  await saveSessions(sessions);
  await chrome.storage.local.set({ [PREFERRED_RATIO_KEY]: ratioKey });
}

function logError(error) {
  console.error("Chrome 录屏比例模式:", error);
}

chrome.action.onClicked.addListener((tab) => {
  toggleMode(tab).catch(logError);
});

chrome.commands.onCommand.addListener((command) => {
  (async () => {
    const tab = await getActiveTab();
    if (!tab?.id) return;
    if (command === "toggle-recording-mode") await toggleMode(tab);
    if (command === "toggle-controls") {
      const sessions = await getSessions();
      if (sessions[tab.id]) {
        await chrome.tabs.sendMessage(tab.id, { type: "toggle-controls" });
      }
    }
  })().catch(logError);
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  (async () => {
    const tabId = sender.tab?.id;
    if (!tabId) throw new Error("找不到当前网页");
    const sessions = await getSessions();
    const session = sessions[tabId];
    if (!session) throw new Error("请先进入录屏模式");
    if (message.type === "exit") await exitMode(tabId);
    if (message.type === "fit") {
      await fitViewport(tabId, session.popupWindowId, session.ratio ?? "4:3");
    }
    if (message.type === "set-ratio") {
      await setRatio(tabId, message.ratio);
    }
    sendResponse({ ok: true });
  })().catch((error) => sendResponse({ ok: false, error: error.message }));
  return true;
});

chrome.tabs.onRemoved.addListener((tabId) => {
  (async () => {
    const sessions = await getSessions();
    if (sessions[tabId]) {
      if (sessions[tabId].placeholderTabId) {
        await chrome.tabs.remove(sessions[tabId].placeholderTabId).catch(() => {});
      }
      delete sessions[tabId];
      await saveSessions(sessions);
    }
  })().catch(logError);
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status !== "complete") return;
  (async () => {
    const sessions = await getSessions();
    const session = sessions[tabId];
    if (!session) return;
    await injectControls(tabId);
    await fitViewport(tabId, session.popupWindowId, session.ratio ?? "4:3");
  })().catch(logError);
});
