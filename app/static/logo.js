(() => {
  // --- layout editor: drag and resize the logo and the code over a sample photo -----------------------------
  const ed = document.getElementById('editor');
  if (ed) {
    const L = JSON.parse(ed.dataset.layout);
    const DEF = JSON.parse(ed.dataset.default);
    const hasLogo = ed.dataset.hasLogo === '1';
    const $ = id => document.getElementById(id);
    const stage = $('stage'), blkLogo = $('blk-logo'), blkCode = $('blk-code'), logoImg = $('logoimg');
    const real = $('real'), msg = $('editmsg'), sample = $('sample');
    const textEl = $('looseText');                                     // loose photos: free text instead of the product code
    const perPhoto = ed.dataset.perPhoto === '1';                      // editing one photo (its real shape) instead of the shop layout
    const SAVE_URL = ed.dataset.saveUrl, PREVIEW_URL = ed.dataset.previewUrl;
    const RATIO = perPhoto ? { doc: ed.dataset.aspect } : { doc: '2 / 3', vuong: '1 / 1', ngang: '3 / 2' };
    let shape = 'doc', dirty = false, timer;
    const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
    const get = path => path.split('.').reduce((o, k) => o[k], L);
    const set = (path, v) => { const p = path.split('.'); p.slice(0, -1).reduce((o, k) => o[k], L)[p.at(-1)] = v; };

    if (hasLogo) logoImg.src = ed.dataset.logoUrl;

    function paint() {
      const W = stage.clientWidth, H = stage.clientHeight;
      stage.style.aspectRatio = RATIO[shape];
      // logo block (the server never lets it be taller than 30% of the photo, so the sketch does the same)
      blkLogo.hidden = !hasLogo || !L.logo.on;
      let w = W * L.logo.w / 100;
      if (logoImg.naturalWidth && w * logoImg.naturalHeight / logoImg.naturalWidth > H * 0.3) w = H * 0.3 * logoImg.naturalWidth / logoImg.naturalHeight;
      blkLogo.style.cssText += `;left:${L.logo.x * 100}%;top:${L.logo.y * 100}%;width:${w}px`;
      logoImg.style.opacity = L.logo.opacity / 100;
      logoImg.className = L.logo.mode;
      // code block
      if (textEl) $('codetext').textContent = textEl.value.trim();
      blkCode.hidden = !L.code.on || (textEl && !textEl.value.trim());
      blkCode.style.cssText += `;left:${L.code.x * 100}%;top:${L.code.y * 100}%;font-size:${W * L.code.size / 100}px;` +
        `--cc:${L.code.color};--cf:${L.code.fill};--ca:${L.code.accent}`;
      blkCode.dataset.style = L.code.style;
      blkCode.dataset.rule = L.code.rule ? '1' : '0';
      $('rulerow').hidden = L.code.style !== 'text';
      // controls follow the layout (not the one being typed in)
      ed.querySelectorAll('[data-bind]').forEach(el => {
        if (el === document.activeElement) return;
        const v = get(el.dataset.bind);
        if (el.type === 'checkbox') el.checked = !!v; else el.value = v;
      });
      ed.querySelectorAll('[data-show]').forEach(el => { el.textContent = Math.round(get(el.dataset.show) * 10) / 10; });
    }

    function changed() {
      dirty = true;
      msg.textContent = 'Có thay đổi chưa lưu.';
      paint();
      clearTimeout(timer);
      timer = setTimeout(refreshReal, 250);
    }

    function refreshReal() {
      real.src = PREVIEW_URL.split('?')[0] + '?' + new URLSearchParams({ ...(perPhoto ? {} : { shape }), ...(textEl ? { t: textEl.value } : {}), l: JSON.stringify(L) });
    }

    // Keep a block inside the photo and snap it to the page margins, the centre line and the other block.
    function place(key, blk, x, y, snap) {
      const W = stage.clientWidth, H = stage.clientHeight, hw = blk.offsetWidth / 2 / W, hh = blk.offsetHeight / 2 / H;
      if (snap) {
        const m = 0.035, t = 0.012, other = key === 'logo' ? L.code : L.logo;
        const tryX = c => Math.abs(x - c) < t ? (x = c, true) : false;
        [0.5, other.x, m + hw, 1 - m - hw].some(tryX);
        [other.y, m + hh, 1 - m - hh].some(c => Math.abs(y - c) < t ? (y = c, true) : false);
      }
      L[key].x = Math.round(clamp(x, hw, 1 - hw) * 10000) / 10000;
      L[key].y = Math.round(clamp(y, hh, 1 - hh) * 10000) / 10000;
    }

    function wire(key, blk) {
      blk.addEventListener('pointerdown', e => {
        if (e.target.hasAttribute('data-grip')) return;
        e.preventDefault();
        blk.focus();
        blk.setPointerCapture(e.pointerId);
        const r = stage.getBoundingClientRect(), s = { px: e.clientX, py: e.clientY, x: L[key].x, y: L[key].y };
        const move = ev => { place(key, blk, s.x + (ev.clientX - s.px) / r.width, s.y + (ev.clientY - s.py) / r.height, !ev.altKey); changed(); };
        const up = () => { blk.removeEventListener('pointermove', move); blk.removeEventListener('pointerup', up); };
        blk.addEventListener('pointermove', move);
        blk.addEventListener('pointerup', up);
      });
      const grip = blk.querySelector('[data-grip]');
      grip.addEventListener('pointerdown', e => {
        e.preventDefault();
        e.stopPropagation();
        grip.setPointerCapture(e.pointerId);
        const r = stage.getBoundingClientRect(), w0 = blk.offsetWidth, size0 = L.code.size, w_0 = L.logo.w;
        const move = ev => {
          const half = ev.clientX - (r.left + L[key].x * r.width);          // the block grows evenly around its centre
          const k = clamp(2 * half / w0, 0.2, 5);
          if (key === 'logo') L.logo.w = Math.round(clamp(w_0 * k, 5, 60) * 10) / 10;
          else L.code.size = Math.round(clamp(size0 * k, 2, 12) * 100) / 100;
          place(key, blk, L[key].x, L[key].y, false);
          changed();
        };
        const up = () => { grip.removeEventListener('pointermove', move); grip.removeEventListener('pointerup', up); };
        grip.addEventListener('pointermove', move);
        grip.addEventListener('pointerup', up);
      });
      blk.addEventListener('keydown', e => {
        const d = e.shiftKey ? 0.02 : 0.004, k = { ArrowLeft: [-d, 0], ArrowRight: [d, 0], ArrowUp: [0, -d], ArrowDown: [0, d] }[e.key];
        if (k) { e.preventDefault(); place(key, blk, L[key].x + k[0], L[key].y + k[1], false); changed(); }
        else if (e.key === '+' || e.key === '-') {
          e.preventDefault();
          const f = e.key === '+' ? 1.05 : 1 / 1.05;
          if (key === 'logo') L.logo.w = Math.round(clamp(L.logo.w * f, 5, 60) * 10) / 10; else L.code.size = Math.round(clamp(L.code.size * f, 2, 12) * 100) / 100;
          changed();
        }
      });
    }
    textEl?.addEventListener('input', changed);
    wire('logo', blkLogo);
    wire('code', blkCode);

    ed.querySelectorAll('[data-bind]').forEach(el => el.addEventListener('input', () => {
      const num = el.type === 'range';
      set(el.dataset.bind, el.type === 'checkbox' ? el.checked : num ? Number(el.value) : el.value);
      changed();
    }));

    ed.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => {
      const a = b.dataset.act;
      if (a === 'logo-center') place('logo', blkLogo, 0.5, L.logo.y, false);
      else if (a === 'code-center') place('code', blkCode, 0.5, L.code.y, false);
      else if (a === 'code-under-logo') place('code', blkCode, L.logo.x, L.code.y, false);
      changed();
    }));

    $('shapes')?.querySelectorAll('[data-shape]').forEach(b => b.addEventListener('click', () => {
      shape = b.dataset.shape;
      $('shapes').querySelectorAll('[data-shape]').forEach(o => o.setAttribute('aria-pressed', o === b));
      sample.src = '/cau-hinh-anh/mau.jpg?shape=' + shape;
      paint();
      refreshReal();
    }));

    // ready-made looks: each one sets some of the values, everything else stays as it is
    const PRESETS = {
      default: DEF,
      center: { logo: { on: true, mode: 'white', x: 0.5, y: 0.13, w: 34, opacity: 100 }, code: { on: true, style: 'text', x: 0.5, y: 0.94, size: 5, rule: true } },
      left: { logo: { on: true, mode: 'white', x: 0.2, y: 0.09, w: 26, opacity: 100 }, code: { on: true, style: 'tag', x: 0.2, y: 0.95, size: 4.5 } },
      codeonly: { logo: { on: false }, code: { on: true, style: 'pill', x: 0.82, y: 0.95, size: 4 } },
    };
    ed.querySelectorAll('[data-preset]').forEach(b => b.addEventListener('click', () => {
      const p = JSON.parse(JSON.stringify(PRESETS[b.dataset.preset]));
      for (const k of ['logo', 'code']) Object.assign(L[k], p[k]);
      changed();
    }));

    $('reset')?.addEventListener('click', () => {
      if (!confirm('Về bố cục kiểu 5 mặc định? (Chưa lưu cho tới khi bấm Lưu bố cục.)')) return;
      Object.assign(L, JSON.parse(JSON.stringify(DEF)));
      changed();
    });

    // one photo: drop its own layout and follow the shop layout again
    $('resetown')?.addEventListener('click', async () => {
      if (!confirm(textEl ? $('resetown').textContent.trim() + '?' : 'Bỏ bố cục riêng của ảnh này và theo bố cục chung của cửa hàng?')) return;
      const r = await fetch(SAVE_URL.replace(/luu$/, 'mac-dinh'), { method: 'POST' });
      if (r.ok) { dirty = false; location.reload(); } else msg.textContent = 'Chưa làm được, thử lại.';
    });

    $('save').addEventListener('click', async () => {
      const btn = $('save');
      btn.disabled = true;
      try {
        const r = await fetch(SAVE_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(textEl ? { layout: L, text: textEl.value } : L) });
        const j = await r.json();
        if (r.ok && perPhoto) { dirty = false; msg.textContent = textEl ? 'Đã lưu ✓' : 'Đã lưu cho ảnh này ✓'; const ro = $('resetown'); if (ro) ro.disabled = false; }
        else if (r.ok) {
          dirty = false;
          msg.textContent = 'Đã lưu. Đang vẽ lại các ảnh đã có theo bố cục mới (xem tiến độ ở bước 3)…';
          await applyAll();
        }
        else msg.textContent = 'Chưa lưu được: ' + (j.errors || ['lỗi không rõ']).join('; ');
      } catch (e) { msg.textContent = 'Chưa lưu được (mất kết nối tới máy chủ), thử lại.'; }
      btn.disabled = false;
    });

    // redraw every existing picture (after saving, or after the logo was replaced or removed)
    async function applyAll() {
      await fetch('/cau-hinh-anh/ap-dung', { method: 'POST', redirect: 'manual' }).catch(() => {});
      if (window.pollJob) window.pollJob();
    }
    if (/[?&]saved=(logo|removed)\b/.test(location.search)) applyAll();

    window.addEventListener('beforeunload', e => { if (dirty) { e.preventDefault(); e.returnValue = ''; } });
    window.addEventListener('resize', paint);
    logoImg.addEventListener('load', paint);
    paint();
  }

  // --- progress of "apply to every photo" ------------------------------------------------------------------
  const state = document.getElementById('jobstate');
  if (state) {
    const show = s => {
      if (s.running) state.textContent = 'Đang vẽ lại ' + s.done + '/' + s.total + ' ảnh…';
      else if (s.finished) state.textContent = 'Xong lúc ' + s.finished + ': ' + s.done + ' ảnh' + (s.errors.length ? ', ' + s.errors.length + ' ảnh lỗi (' + s.errors[0] + ')' : '') + '.';
      return s.running;
    };
    const poll = () => fetch('/cau-hinh-anh/tien-do').then(r => r.json()).then(s => { if (show(s)) setTimeout(poll, 1000); }).catch(() => {});
    window.pollJob = poll;
    poll();
  }
})();
