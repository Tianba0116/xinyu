(() => {
  'use strict';
  const limit = 60;
  const clock = seconds => seconds >= limit ? '01:00' : '00:' + String(seconds).padStart(2, '0');

  window.openRecorder = (kind, onDone) => {
    if (document.getElementById('recorder')) return;
    const video = kind === 'video';
    const label = video ? '录像' : '录音';
    const devices = video ? '摄像头和麦克风' : '麦克风';
    const modal = document.createElement('dialog');
    modal.id = 'recorder';
    modal.setAttribute('aria-labelledby', 'rec-title');
    modal.innerHTML = `
      <div class="rec-head">
        <h2 id="rec-title">${label}</h2>
        <button type="button" class="bare" aria-label="关闭"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5l14 14M5 19 19 5"/></svg></button>
      </div>
      <div class="rec-stage">
        <svg class="rec-symbol" viewBox="0 0 48 48" aria-hidden="true">
          ${video ? '<rect x="4" y="11" width="27" height="26" rx="6"/><path d="M31 20l12-7v22l-12-7"/>'
            : '<rect x="17" y="5" width="14" height="25" rx="7"/><path d="M10 22a14 14 0 0 0 28 0M24 36v7m-6 0h12"/>'}
        </svg>
        <${kind} hidden controls playsinline></${kind}>
        <div class="rec-time"><span>00:00</span> / 01:00</div>
      </div>
      <p role="status"></p>
      <div class="rec-actions">
        <button type="button" class="rec-other">取消</button>
        <button type="button" class="primary">开始${label}</button>
      </div>`;
    const find = s => modal.querySelector(s);
    const media = find(kind), primary = find('.primary'), other = find('.rec-other');
    const hint = find('p'), timer = find('.rec-time span');
    let recorder, stream, pulse, cutoff, url, file, startedAt;

    function release() {
      clearInterval(pulse);
      clearTimeout(cutoff);
      if (recorder && recorder.state !== 'inactive') recorder.stop();
      stream?.getTracks().forEach(track => track.stop());
      stream = null;
      media.srcObject = null;
    }

    function clearPreview() {
      media.pause();
      media.removeAttribute('src');
      media.load();
      media.hidden = true;
      if (url) URL.revokeObjectURL(url);
      url = null;
      file = null;
    }

    function reset(message) {
      modal.dataset.state = 'idle';
      release();
      clearPreview();
      timer.textContent = clock(0);
      primary.disabled = false;
      primary.textContent = '开始' + label;
      other.textContent = '取消';
      hint.textContent = message || '点击开始后，浏览器会申请使用' + devices + '。录好后可以预览。';
    }

    function stop(message) {
      if (modal.dataset.state !== 'recording') return;
      modal.dataset.state = 'finishing';
      primary.disabled = true;
      timer.textContent = clock(Math.ceil((performance.now() - startedAt) / 1000));
      hint.textContent = message || '请预览后确认。';
      release();
    }

    async function start() {
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
        reset('当前浏览器不支持录制。请用新版浏览器打开本机地址或 HTTPS 网页。');
        return;
      }
      modal.dataset.state = 'waiting';
      primary.disabled = true;
      hint.textContent = '请允许浏览器使用' + devices + '。';
      try {
        const live = await navigator.mediaDevices.getUserMedia({
          audio: true, video: video && { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } }
        });
        if (!modal.open || document.hidden || modal.dataset.state !== 'waiting') {
          live.getTracks().forEach(t => t.stop());
          if (modal.open) reset('页面已切换，请重新开始。');
          return;
        }
        stream = live;
        const type = [kind + '/webm', kind + '/mp4'].find(t => MediaRecorder.isTypeSupported(t));
        const active = new MediaRecorder(stream, type ? { mimeType: type } : {});
        recorder = active;
        const parts = [];
        active.ondataavailable = event => { if (event.data.size) parts.push(event.data); };
        active.onerror = () => {
          if (modal.open && active === recorder) reset('录制中断，请检查设备后重试。');
        };
        active.onstop = () => {
          if (!modal.open || active !== recorder || modal.dataset.state !== 'finishing') return;
          if (!parts.length) return reset('没有录到内容，请再试一次。');
          const mime = (active.mimeType || parts[0].type).split(';')[0];
          const ext = mime.endsWith('mp4') ? (video ? 'mp4' : 'm4a') : mime.split('/')[1];
          file = new File(parts, label + '-' + Date.now() + '.' + ext, { type: mime });
          url = URL.createObjectURL(file);
          media.muted = false;
          media.controls = true;
          media.hidden = false;
          media.src = url;
          modal.dataset.state = 'preview';
          other.textContent = '重录';
          primary.textContent = '使用' + label;
          primary.disabled = false;
        };
        if (video) {
          media.muted = true;
          media.controls = false;
          media.hidden = false;
          media.srcObject = stream;
          media.play().catch(() => {});
        }
        active.start();
        startedAt = performance.now();
        modal.dataset.state = 'recording';
        hint.textContent = '正在' + label + '，到 1 分钟自动停止。';
        primary.textContent = '停止' + label;
        primary.disabled = false;
        pulse = setInterval(() => {
          timer.textContent = clock(Math.floor((performance.now() - startedAt) / 1000));
        }, 250);
        cutoff = setTimeout(() => stop('已录满 1 分钟，预览后即可使用。'), limit * 1000);
        for (const track of stream.getTracks()) {
          track.onended = () => { if (active === recorder) stop('设备已断开，请检查录制内容。'); };
        }
      } catch (error) {
        if (!modal.open) return;
        const messages = {
          NotAllowedError: '没有获得' + devices + '权限，请在地址栏的站点设置中允许访问。',
          NotFoundError: '未找到可用的' + devices + '，请检查设备连接。',
          NotReadableError: '设备可能已被占用，请关闭其他使用设备的应用再试。'
        };
        reset(messages[error.name] || '暂时无法录制，请检查浏览器和设备后重试。');
      }
    }

    function background() {
      if (!document.hidden) return;
      if (modal.dataset.state === 'waiting') modal.close();
      else if (modal.dataset.state === 'recording') stop('切换页面时已停止录制，请预览后确认。');
      else media.pause();
    }
    function dispose() {
      modal.dataset.state = 'closed';
      release();
      clearPreview();
      document.removeEventListener('visibilitychange', background);
      window.removeEventListener('pagehide', dispose);
      modal.remove();
    }
    find('.bare').onclick = () => modal.close();
    other.onclick = () => {
      if (!file) return modal.close();
      reset();
      start();
    };
    primary.onclick = () => {
      if (file) {
        const confirmed = file;
        primary.disabled = true;
        modal.close();
        onDone(confirmed);
      } else if (modal.dataset.state === 'recording') stop();
      else start();
    };
    modal.onclose = dispose;
    document.addEventListener('visibilitychange', background);
    window.addEventListener('pagehide', dispose);
    document.body.append(modal);
    reset();
    modal.showModal();
  };
})();
