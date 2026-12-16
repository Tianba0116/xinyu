(() => {
  'use strict';
  const duration = 60000;
  let show;

  function createDialog() {
    const modal = document.createElement('dialog');
    modal.id = 'breathing';
    modal.setAttribute('aria-labelledby', 'breath-title');
    modal.setAttribute('aria-describedby', 'breath-guide');
    modal.innerHTML = `
      <button type="button" class="breath-close" aria-label="关闭呼吸放松">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6"/></svg>
      </button>
      <h2 id="breath-title">呼吸放松</h2>
      <p id="breath-guide">花瓣舒展时吸气，收拢时呼气</p>
      <div class="breath-orbit">
        <svg viewBox="0 0 240 240" class="breath-track" aria-hidden="true">
          <circle cx="120" cy="120" r="117"/>
          <circle class="breath-arc" cx="120" cy="120" r="117" pathLength="1" stroke-dasharray="1"/>
        </svg>
        <div class="breath-flower" aria-hidden="true"></div>
        <div class="breath-center">
          <strong role="status"></strong>
          <span class="breath-seconds"></span>
        </div>
      </div>
      <div class="breath-time"><span role="timer" aria-label="剩余时间"></span><span>吸气 4 秒 · 呼气 6 秒</span></div>
      <div class="breath-controls">
        <button type="button" class="breath-reset">重新开始</button>
        <button type="button" class="breath-toggle" autofocus>开始练习</button>
      </div>`;
    document.body.append(modal);
    const find = selector => modal.querySelector(selector);
    const flower = find('.breath-flower');
    for (let i = 0; i < 8; i++) {
      const petal = document.createElement('i');
      petal.style.transform = 'rotate(' + i * 45 + 'deg) translateY(-41%)';
      flower.append(petal);
    }

    const toggle = find('.breath-toggle');
    const reset = find('.breath-reset');
    const phase = find('strong');
    const count = find('.breath-seconds');
    const timer = find('[role=timer]');
    const guide = find('#breath-guide');
    const arc = find('.breath-arc');
    let started = null, elapsed = 0, frame;

    function update(node, value) {
      if (node.textContent !== value) node.textContent = value;
    }

    function draw() {
      if (started !== null) elapsed = Math.min(duration, performance.now() - started);
      const done = elapsed >= duration;
      if (done) started = null;
      const active = started !== null;
      const within = elapsed % 10000;
      const inhale = within < 4000;
      const amount = inhale ? within / 4000 : (10000 - within) / 6000;
      const seconds = Math.ceil((duration - elapsed) / 1000);
      const phaseSeconds = Math.ceil(((inhale ? 4000 : 10000) - within) / 1000);
      flower.style.transform = 'scale(' + (.81 - .19 * Math.cos(Math.PI * amount)) + ')';
      arc.style.strokeDashoffset = 1 - elapsed / duration;
      update(timer, seconds === 60 ? '01:00' : '00:' + String(seconds).padStart(2, '0'));
      update(phase, done ? '完成了' : active ? (inhale ? '吸气' : '呼气') : elapsed ? '已暂停' : '准备好');
      update(count, done ? '6 轮' : active || elapsed ? phaseSeconds + ' 秒' : '1 分钟');
      update(guide, done ? '这一分钟留给了自己，慢慢回到自然呼吸。'
        : elapsed || active ? '跟着舒服的节奏，随时都可以停下来。'
        : matchMedia('(prefers-reduced-motion: reduce)').matches ? '跟随文字提示，慢慢吸气、呼气。' : '花瓣舒展时吸气，收拢时呼气');
      update(toggle, done ? '完成' : active ? '暂停' : elapsed ? '继续' : '开始练习');
      reset.hidden = !active && !elapsed;
      if (active) frame = requestAnimationFrame(draw);
    }

    function pause() {
      if (started === null) return;
      elapsed = Math.min(duration, performance.now() - started);
      started = null;
      cancelAnimationFrame(frame);
      draw();
    }

    function start(offset) {
      cancelAnimationFrame(frame);
      started = performance.now() - offset;
      draw();
    }

    toggle.onclick = () => {
      if (elapsed >= duration) modal.close();
      else if (started !== null) pause();
      else start(elapsed);
    };
    reset.onclick = () => start(0);
    find('.breath-close').onclick = () => modal.close();
    modal.onclick = event => {
      if (event.target !== modal) return;
      const box = modal.getBoundingClientRect();
      if (event.clientX < box.left || event.clientX > box.right ||
          event.clientY < box.top || event.clientY > box.bottom) modal.close();
    };
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) pause();
    });
    modal.onclose = () => {
      if (!modal.open) cancelAnimationFrame(frame);
    };
    return () => {
      if (modal.open) return;
      cancelAnimationFrame(frame);
      started = null;
      elapsed = 0;
      draw();
      modal.showModal();
    };
  }

  window.openBreathing = () => {
    show ??= createDialog();
    show();
  };
})();
