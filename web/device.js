(() => {
  'use strict';

  let modal;
  let current = null;
  let selected = 'auto';
  let busy = false;
  let notice = '';
  let error = false;

  const names = {auto: '自动', cpu: 'CPU', cuda: 'GPU'};

  async function jsonRequest(url, options) {
    const response = await fetch(url, {cache: 'no-store', ...options});
    let payload;
    try {
      payload = await response.json();
    } catch {
      throw new Error('服务返回的数据无法解析。');
    }
    if (!response.ok) throw new Error(payload.error || '请求失败，请重试。');
    const device = payload.device;
    if (!device || !names[device.requested] ||
        typeof device.actual !== 'string' || !device.actual ||
        typeof device.cudaAvailable !== 'boolean') {
      throw new Error('服务没有返回完整的设备状态。');
    }
    return device;
  }

  function notify(device) {
    window.dispatchEvent(new CustomEvent('devicechange', {detail: device}));
  }

  function actualName(state) {
    if (state.actual.toLowerCase().startsWith('cuda')) return 'GPU';
    if (state.actual.toLowerCase() === 'cpu') return 'CPU';
    return state.actual;
  }

  function update() {
    if (!modal || !modal.open) return;
    const query = selector => modal.querySelector(selector);
    query('.device-current').textContent = current ? actualName(current) : '正在获取';
    query('.device-name').textContent = current?.name || '模型推理设备';
    query('.device-requested').textContent = current ? names[current.requested] : '—';
    query('.device-cpu').textContent = current ? '可用' : '等待连接';
    query('.device-gpu').textContent = !current ? '等待连接' : current.cudaAvailable ? '可用' : '不可用';
    query('.device-gpu').classList.toggle('available', !!current?.cudaAvailable);
    query('.device-reason').textContent = current?.cudaReason || (current
      ? current.cudaAvailable ? '可选择 GPU 运行模型。' : '当前环境未检测到可用的 CUDA。'
      : '');
    const version = query('.device-version');
    version.textContent = current?.torchVersion ? 'PyTorch ' + current.torchVersion : '';
    const memory = query('.device-memory');
    memory.textContent = current?.memory
      ? 'PyTorch 已分配 ' + current.memory.allocatedMiB + ' MiB · CUDA 报告空闲 ' + current.memory.freeMiB + ' / ' + current.memory.totalMiB + ' MiB'
      : '';
    for (const input of modal.querySelectorAll('input[name=device-choice]')) {
      input.checked = input.value === selected;
      input.disabled = busy || !current || (input.value === 'cuda' && !current.cudaAvailable);
    }
    query('.device-option-gpu').classList.toggle('unavailable', !!current && !current.cudaAvailable);
    const apply = query('.device-apply');
    apply.disabled = busy || !current || selected === current.requested;
    apply.textContent = busy ? '处理中…' : '应用设置';
    const state = query('.device-notice');
    state.textContent = notice;
    state.classList.toggle('is-error', error);
    state.setAttribute('role', error ? 'alert' : 'status');
    query('.device-refresh').disabled = busy;
  }

  async function refresh(preserveNotice = false) {
    if (busy) return;
    busy = true;
    if (!preserveNotice) { notice = '正在读取设备状态…'; error = false; }
    update();
    try {
      current = await jsonRequest('/api/status');
      selected = current.requested;
      notify(current);
      if (!preserveNotice) notice = '';
    } catch (err) {
      current = null;
      error = true;
      notice = preserveNotice
        ? notice + ' 无法重新读取当前设备，请稍后重试。'
        : (err.message || '无法连接本地服务。');
    } finally {
      busy = false;
      update();
    }
  }

  async function apply() {
    if (busy || !current || selected === current.requested) return;
    busy = true;
    notice = '正在切换设备，请稍候…';
    error = false;
    update();
    try {
      const next = await jsonRequest('/api/device', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({device: selected})
      });
      if (next.requested !== selected) {
        throw new Error('服务返回的设备选择与请求不一致。');
      }
      current = next;
      selected = next.requested;
      notify(current);
      notice = '已应用设置。当前使用 ' + actualName(current) + '。';
    } catch (err) {
      // A network error can occur after the server completed a switch.
      current = null;
      error = true;
      notice = (err.message || '设备切换未确认。') + ' 请检查当前设备状态。';
    } finally {
      busy = false;
      update();
    }
    if (error) await refresh(true);
  }

  function createModal() {
    const dialog = document.createElement('dialog');
    dialog.id = 'device-panel';
    dialog.setAttribute('aria-labelledby', 'device-title');
    dialog.setAttribute('aria-describedby', 'device-intro');
    dialog.innerHTML = `
      <div class="device-heading">
        <div>
          <p class="device-eyebrow">模型运行设置</p>
          <h2 id="device-title">选择运行设备</h2>
        </div>
        <button type="button" class="device-close" aria-label="关闭设备设置">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6"/></svg>
        </button>
      </div>
      <p id="device-intro">选择后用于 CDCP 情绪识别。设置在当前服务运行期间生效，重启后恢复自动。</p>
      <div class="device-current-card">
        <div class="device-current-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24"><rect x="5" y="5" width="14" height="14" rx="3"/><path d="M9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/></svg>
        </div>
        <div><small>当前实际运行</small><strong class="device-current">正在获取</strong><span class="device-name"></span></div>
        <div class="device-preference"><small>当前选择</small><span class="device-requested">—</span></div>
      </div>
      <fieldset class="device-choices">
        <legend>运行方式</legend>
        <label class="device-option">
          <input type="radio" name="device-choice" value="auto">
          <span class="device-radio" aria-hidden="true"></span>
          <span class="device-copy"><strong>自动</strong><small>优先使用可用的 GPU</small></span>
        </label>
        <label class="device-option device-option-gpu">
          <input type="radio" name="device-choice" value="cuda">
          <span class="device-radio" aria-hidden="true"></span>
          <span class="device-copy"><strong>GPU</strong><small class="device-reason"></small></span>
          <span class="device-availability device-gpu">等待连接</span>
        </label>
        <label class="device-option">
          <input type="radio" name="device-choice" value="cpu">
          <span class="device-radio" aria-hidden="true"></span>
          <span class="device-copy"><strong>CPU</strong><small>使用本机处理器</small></span>
          <span class="device-availability available device-cpu">等待连接</span>
        </label>
      </fieldset>
      <div class="device-footnote"><span class="device-version"></span><button type="button" class="device-refresh">刷新状态</button></div>
      <p class="device-memory"></p>
      <p class="device-notice" role="status" aria-live="polite"></p>
      <div class="device-actions">
        <button type="button" class="device-cancel">关闭</button>
        <button type="button" class="device-apply" disabled>应用设置</button>
      </div>`;
    dialog.querySelector('.device-close').onclick = () => dialog.close();
    dialog.querySelector('.device-cancel').onclick = () => dialog.close();
    dialog.querySelector('.device-refresh').onclick = () => refresh();
    dialog.querySelector('.device-apply').onclick = apply;
    dialog.querySelectorAll('input[name=device-choice]').forEach(input => {
      input.onchange = () => {
        selected = input.value;
        notice = '';
        error = false;
        update();
      };
    });
    document.body.append(dialog);
    return dialog;
  }

  window.openDevicePanel = () => {
    modal ||= createModal();
    if (modal.open) return;
    modal.showModal();
    update();
    if (!busy) refresh();
  };
})();
