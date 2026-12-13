(() => {
  if (window.__chromeRecording43) {
    window.__chromeRecording43.show();
    return;
  }

  const hidden = [];
  let picking = false;
  let hovered = null;
  let controlsVisible = true;
  let currentRatio = "4:3";

  const host = document.createElement("div");
  host.id = "chrome-recording-43-controls";
  host.style.cssText = "all:initial;position:fixed;top:14px;left:14px;right:14px;z-index:2147483647;pointer-events:none";
  const shadow = host.attachShadow({ mode: "closed" });
  shadow.innerHTML = `
    <style>
      * { box-sizing: border-box; }
      .bar { display:flex; flex-wrap:wrap; align-items:center; justify-content:flex-end;
        gap:6px; max-width:540px; margin-left:auto; padding:8px; color:#fff;
        background:#17191e; border:1px solid #464b55; border-radius:12px;
        box-shadow:0 10px 30px #0008; font:12px -apple-system,BlinkMacSystemFont,sans-serif;
        pointer-events:auto; user-select:none; }
      .label { margin:0 auto 0 3px; white-space:nowrap; font-weight:600; }
      button, select { border:1px solid #555c68; border-radius:8px; background:#303640;
        color:#fff; padding:7px 9px; font:inherit; cursor:pointer; white-space:nowrap; }
      button:hover, select:hover { background:#485365; }
      button:focus-visible, select:focus-visible { outline:2px solid #73a7ff; outline-offset:2px; }
      button[disabled], select[disabled] { opacity:.4; cursor:default; }
      .active { background:#a22c2c; }
      .status { margin:5px 3px 0; padding:5px 8px; color:#fff; background:#17191ecc;
        border-radius:6px; font:11px -apple-system,BlinkMacSystemFont,sans-serif;
        width:max-content; max-width:min(430px, 100%); margin-left:auto; pointer-events:none; }
      @media (max-width:600px) {
        .bar { display:grid; grid-template-columns:minmax(0,2fr) minmax(0,1fr) minmax(0,1fr) minmax(0,.7fr);
          grid-template-areas:"label ratio hide exit" "pick undo fit fit"; }
        .label { grid-area:label; }
        #ratio { grid-area:ratio; }
        #pick { grid-area:pick; }
        #undo { grid-area:undo; }
        #fit { grid-area:fit; }
        #hide { grid-area:hide; }
        #exit { grid-area:exit; }
        button, select { min-width:0; padding:7px 5px; }
      }
      [hidden] { display:none !important; }
    </style>
    <div class="bar">
      <span class="label">录屏 <span id="size"></span></span>
      <select id="ratio" aria-label="录屏比例">
        <option value="4:3">4:3</option>
        <option value="3:4">3:4</option>
        <option value="16:9">16:9</option>
        <option value="9:16">9:16</option>
        <option value="1:1">1:1</option>
        <option value="3:2">3:2</option>
      </select>
      <button id="pick" type="button">点选隐藏区域</button>
      <button id="undo" type="button" disabled>撤销</button>
      <button id="fit" type="button">放到最大</button>
      <button id="hide" type="button">准备录制</button>
      <button id="exit" type="button">退出</button>
    </div>
    <div id="status" class="status">先点选网页侧栏隐藏；准备录制后按 ⌘⇧U 可再次显示控制条。</div>
  `;
  document.documentElement.appendChild(host);

  const $ = (id) => shadow.getElementById(id);
  const status = (message) => { $("status").textContent = message; };

  function clearHover() {
    if (hovered) hovered.style.outline = hovered.__recording43Outline ?? "";
    hovered = null;
  }

  function findSideArea(start) {
    let current = start;
    let candidate = start;
    while (current && current !== document.body && current !== document.documentElement) {
      const rect = current.getBoundingClientRect();
      const atSide = rect.left <= window.innerWidth * .12 || rect.right >= window.innerWidth * .88;
      const sidebarSize = rect.width >= 35 && rect.width <= window.innerWidth * .44 &&
        rect.height >= window.innerHeight * .3;
      if (atSide && sidebarSize) candidate = current;
      current = current.parentElement;
    }
    return candidate;
  }

  function onPointerMove(event) {
    if (!picking || event.composedPath().includes(host)) return;
    const candidate = findSideArea(event.target);
    if (candidate === hovered) return;
    clearHover();
    hovered = candidate;
    hovered.__recording43Outline = hovered.style.outline;
    hovered.style.outline = "3px solid #ff453a";
  }

  function onPick(event) {
    if (!picking || event.composedPath().includes(host)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const element = hovered || findSideArea(event.target);
    clearHover();
    hidden.push({
      element,
      value: element.style.getPropertyValue("display"),
      priority: element.style.getPropertyPriority("display")
    });
    element.style.setProperty("display", "none", "important");
    $("undo").disabled = false;
    picking = false;
    $("pick").classList.remove("active");
    status("已临时隐藏一块区域。还可以继续点选另一侧栏；退出时会恢复。");
  }

  function stopPicking() {
    picking = false;
    clearHover();
    $("pick").classList.remove("active");
  }

  function undo() {
    const previous = hidden.pop();
    if (!previous) return;
    if (previous.value) {
      previous.element.style.setProperty("display", previous.value, previous.priority);
    } else {
      previous.element.style.removeProperty("display");
    }
    $("undo").disabled = hidden.length === 0;
    status("已恢复上一块隐藏区域。");
  }

  function setControlsVisible(visible) {
    controlsVisible = visible;
    host.style.display = visible ? "block" : "none";
    if (!visible) stopPicking();
  }

  function cleanup() {
    stopPicking();
    while (hidden.length) undo();
    document.removeEventListener("pointermove", onPointerMove, true);
    document.removeEventListener("click", onPick, true);
    document.removeEventListener("keydown", onKeyDown, true);
    chrome.runtime.onMessage.removeListener(onMessage);
    host.remove();
    delete window.__chromeRecording43;
  }

  function onMessage(message) {
    if (message.type === "viewport") {
      currentRatio = message.ratio ?? "4:3";
      $("ratio").value = currentRatio;
      const [widthParts, heightParts] = currentRatio.split(":").map(Number);
      $("size").textContent = `${message.width}×${message.height}`;
      status(Math.abs(message.width / message.height - widthParts / heightParts) < .003
        ? `网页可视区已校准到 ${currentRatio}。准备录制后，只框住网页。`
        : "当前比例有偏差；点击「放到最大」再试一次。");
    }
    if (message.type === "toggle-controls") setControlsVisible(!controlsVisible);
    if (message.type === "cleanup") cleanup();
  }

  $("pick").addEventListener("click", () => {
    picking = !picking;
    clearHover();
    $("pick").classList.toggle("active", picking);
    status(picking ? "把鼠标移到网页侧栏上，红框出现后点击；按 Esc 取消。" : "已取消点选。");
  });
  $("undo").addEventListener("click", undo);
  $("ratio").addEventListener("change", async () => {
    const choice = $("ratio").value;
    $("ratio").disabled = true;
    status(`正在调整为 ${choice}…`);
    try {
      const response = await chrome.runtime.sendMessage({ type: "set-ratio", ratio: choice });
      if (!response?.ok) throw new Error(response?.error ?? "切换失败");
    } catch (error) {
      $("ratio").value = currentRatio;
      status(error.message);
    } finally {
      $("ratio").disabled = false;
    }
  });
  $("fit").addEventListener("click", async () => {
    const response = await chrome.runtime.sendMessage({ type: "fit" });
    if (!response?.ok) status(response?.error ?? "校准失败");
  });
  $("hide").addEventListener("click", () => setControlsVisible(false));
  $("exit").addEventListener("click", async () => {
    const response = await chrome.runtime.sendMessage({ type: "exit" });
    if (!response?.ok) status(response?.error ?? "退出失败");
  });
  document.addEventListener("pointermove", onPointerMove, true);
  document.addEventListener("click", onPick, true);
  function onKeyDown(event) {
    if (event.key === "Escape" && picking) stopPicking();
  }
  document.addEventListener("keydown", onKeyDown, true);
  chrome.runtime.onMessage.addListener(onMessage);
  window.__chromeRecording43 = { show: () => setControlsVisible(true), cleanup };
})();
