(() => {
  const form = document.getElementById('logoform');
  const state = document.getElementById('jobstate');

  // Live preview: the server draws the sample photo with the values currently in the form (nothing is saved).
  if (form) {
    const img = document.getElementById('pvimg');
    let mode = form.mode.value === 'none' ? 'color' : form.mode.value;
    const mark = () => document.querySelectorAll('[data-pv]').forEach(b => b.setAttribute('aria-pressed', b.dataset.pv === mode));
    let timer;
    const refresh = () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        const q = new URLSearchParams({ mode, position: form.position.value, width: form.width.value, opacity: form.opacity.value });
        img.src = '/cau-hinh-anh/xem-truoc?' + q;
      }, 150);
      document.getElementById('wv').textContent = form.width.value;
      document.getElementById('ov').textContent = form.opacity.value;
    };
    form.addEventListener('input', e => { if (e.target.name !== 'mode') refresh(); });
    form.mode.addEventListener('change', () => { if (form.mode.value !== 'none') mode = form.mode.value; mark(); refresh(); });
    document.querySelectorAll('[data-pv]').forEach(b => b.addEventListener('click', () => { mode = b.dataset.pv; mark(); refresh(); }));
    mark();
  }

  // Progress of "apply to every photo".
  if (state) {
    const show = s => {
      if (s.running) state.textContent = 'Đang vẽ lại ' + s.done + '/' + s.total + ' ảnh…';
      else if (s.finished) state.textContent = 'Xong lúc ' + s.finished + ': ' + s.done + ' ảnh' + (s.errors.length ? ', ' + s.errors.length + ' ảnh lỗi (' + s.errors[0] + ')' : '') + '.';
      return s.running;
    };
    const poll = () => fetch('/cau-hinh-anh/tien-do').then(r => r.json()).then(s => { if (show(s)) setTimeout(poll, 1000); }).catch(() => {});
    poll();
  }
})();
