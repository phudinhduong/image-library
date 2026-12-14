(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const say = text => { const m = $('#msg'); if (m) m.textContent = text; };

  // Filters: a column that is always open on a wide screen, behind the "Bộ lọc" button on a narrow one.
  const wide = matchMedia('(min-width: 960px)'), side = $('details.side');
  if (side) {
    if (wide.matches) side.open = true;
    wide.addEventListener('change', () => { side.open = wide.matches; });
  }
  // /bang: the column applies a choice at once, like the lookup page (on a phone the "Tìm" button does it)
  $('#tf')?.addEventListener('change', e => { if (wide.matches && e.target.name !== 'q') e.currentTarget.requestSubmit(); });

  // "Gửi loạt" selection. Kept in this browser only (no login), so it survives searching and moving between pages.
  const PICK_KEY = 'kho.picked';
  const picked = () => { try { return JSON.parse(localStorage.getItem(PICK_KEY)) || []; } catch { return []; } };
  const savePicked = ids => { try { localStorage.setItem(PICK_KEY, JSON.stringify(ids)); } catch { /* private mode */ } };
  const onBatchPage = location.pathname === '/gui-loat';
  function refreshPicks() {
    const ids = picked();
    document.querySelectorAll('[data-pick]').forEach(cb => { cb.checked = ids.includes(+cb.dataset.pick); });
    if (ids.length) document.body.classList.add('picking');      // keep the tick boxes visible while something is selected
    document.body.classList.toggle('haspick', ids.length > 0 && !onBatchPage);
    const bar = $('#pickbar');
    if (!bar) return;
    bar.hidden = !ids.length || onBatchPage;
    $('#pickcount').textContent = 'Đã chọn ' + ids.length + ' mẫu';
    $('#picksend').href = '/gui-loat?ids=' + ids.join(',');
  }
  document.addEventListener('change', e => {
    const cb = e.target.closest('[data-pick]');
    if (!cb) return;
    const ids = picked().filter(i => i !== +cb.dataset.pick);
    if (cb.checked) ids.push(+cb.dataset.pick);
    savePicked(ids); refreshPicks();
  });
  document.addEventListener('click', e => {
    document.querySelectorAll(wide.matches ? '.navmore[open]' : '.navmore[open], #more[open]').forEach(d => { if (!d.contains(e.target)) d.open = false; });   // menu closes on outside tap
    if (e.target.closest('[data-pickmode]')) { document.body.classList.toggle('picking'); return; }
    if (e.target.closest('[data-unpick-all]')) {
      savePicked([]); refreshPicks();
      if (onBatchPage) location.href = '/gui-loat';
      return;
    }
    const u = e.target.closest('[data-unpick]');
    if (u) {
      const ids = picked().filter(i => i !== +u.dataset.unpick);
      savePicked(ids);
      const all = new URLSearchParams(location.search).get('anh') === 'tat-ca' ? '&anh=tat-ca' : '';
      location.href = '/gui-loat?ids=' + ids.join(',') + all;
    }
  });
  window.addEventListener('storage', refreshPicks);            // another tab changed the selection
  if (onBatchPage && !new URLSearchParams(location.search).get('ids') && picked().length) {
    location.replace('/gui-loat?ids=' + picked().join(','));    // opened from the menu: show what is selected
  }
  refreshPicks();

  document.addEventListener('keydown', e => {
    const d = e.key === 'Escape' && !wide.matches && $('#more[open]');
    if (d) { d.open = false; $('summary', d).focus(); }
  });

  // Live search: refetch the page and swap #results (the form still works without JS).
  const form = $('#search');
  if (form) {
    let timer, ctl;
    const run = () => {
      const url = '/?' + new URLSearchParams(new FormData(form));
      ctl?.abort(); ctl = new AbortController();
      $('#results').setAttribute('aria-busy', 'true');            // dims the old list while the new one loads
      fetch(url, { signal: ctl.signal }).then(r => r.text()).then(html => {
        const doc = new DOMParser().parseFromString(html, 'text/html');
        $('#results').innerHTML = doc.querySelector('#results').innerHTML;
        const n = doc.querySelector('#fcount'), fc = $('#fcount');                // the filter count sits outside #results
        if (n && fc) { fc.textContent = n.textContent; fc.hidden = n.hidden; }
        // the filter buttons sit outside #results too: new counts, choices that now give 0 gone; keep focus on the button
        const a = document.activeElement, keep = a?.closest?.('[data-facet]') ? [a.name, a.value] : null;
        for (const fs of doc.querySelectorAll('[data-facet]')) {
          const cur = document.getElementById(fs.id);
          if (cur) { cur.innerHTML = fs.innerHTML; cur.hidden = fs.hidden; }
        }
        if (keep) form.querySelector(`[data-facet] input[name="${keep[0]}"][value="${CSS.escape(keep[1])}"]`)?.focus();
        history.replaceState(null, '', url);
        refreshPicks();
        $('#results').removeAttribute('aria-busy');
      }).catch(e => { if (e.name !== 'AbortError') form.submit(); });
    };
    form.addEventListener('input', e => {
      const el = e.target;
      // buttons under the search box: one choice per row (clicking the chosen one again clears it)
      if (el.checked && el.closest('[data-single]')) {
        for (const o of el.closest('[data-single]').querySelectorAll('input')) if (o !== el) o.checked = false;
        const typed = { gia: ['gia_so', 'pmin', 'pmax'], cay: ['cay_so', 'cay_tu', 'cay_den'] }[el.name] || [];
        for (const n of typed) form.elements[n].value = '';
      }
      clearTimeout(timer); timer = setTimeout(run, 250);
    });
    form.addEventListener('submit', e => { e.preventDefault(); run(); });
    // prices typed in thousands: 1500 -> 1.500, once the box is left (while typing it would eat the dot of '1.5tr')
    form.addEventListener('change', e => {
      const el = e.target;
      if (el.matches('[data-money]') && /^\d+$/.test(el.value)) el.value = Number(el.value).toLocaleString('de-DE');
    });
    // a filter chip (or "bỏ hết lọc") clears that filter in the form and searches again (the link works without JS)
    document.addEventListener('click', e => {
      const m = e.target.closest('[data-mau]');                  // a colour suggestion fills the colour box
      if (m) { form.mau.value = m.dataset.mau; form.mau.dispatchEvent(new Event('input', { bubbles: true })); return; }
      const c = e.target.closest('[data-clear]');
      if (!c) return;
      e.preventDefault();
      for (const el of [...form.elements]) {
        if (!el.name || el.name === 'q' || el.name === 'sort') continue;
        if (c.dataset.clear !== '*' && (!c.dataset.clear.split(' ').includes(el.name) || (c.dataset.value && el.value !== c.dataset.value))) continue;
        if (el.type === 'hidden') el.remove();
        else if (el.type === 'checkbox' || el.type === 'radio') el.checked = el.type === 'radio' && el.value === ''; else el.value = '';
      }
      run();
    });
  }

  // "Xem thêm": add the next page under the ones already shown (the link still works without JS).
  document.addEventListener('click', e => {
    const more = e.target.closest('a.more');
    if (!more) return;
    e.preventDefault();
    more.textContent = 'Đang tải…';
    fetch(more.href).then(r => r.text()).then(html => {
      const doc = new DOMParser().parseFromString(html, 'text/html');
      $('#results .grid').append(...doc.querySelectorAll('#results .grid > li'));
      const next = doc.querySelector('#results a.more');
      more.textContent = 'Xem thêm';
      next ? more.setAttribute('href', next.getAttribute('href')) : more.remove();
      refreshPicks();
    }).catch(() => { location.href = more.href; });
  });

  // Login: "Hiện" shows the password while typing (phones make typos easy and five misses lock the account).
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-showpw]');
    if (!b) return;
    const inp = b.parentElement.querySelector('input'), show = inp.type === 'password';
    inp.type = show ? 'text' : 'password';
    b.textContent = show ? 'Ẩn' : 'Hiện'; b.setAttribute('aria-pressed', String(show));
  });

  // Login: warn when Caps Lock is on (a common reason for "wrong password"), and show that the form is being sent.
  const lf = $('#loginform');
  if (lf) {
    const caps = $('#capsmsg');
    lf.addEventListener('keyup', e => { if (e.getModifierState) caps.hidden = !e.getModifierState('CapsLock'); });
    lf.addEventListener('submit', () => { const b = $('#loginbtn'); b.disabled = true; b.textContent = 'Đang đăng nhập…'; });
  }

  // Previous / next product: the lookup page and the table remember the order of the products they show, the detail page
  // reads it back. Kept per tab (sessionStorage), so it follows the list you were just looking at.
  const LIST_KEY = 'kho.list';
  const idsOnPage = () => [...document.querySelectorAll('#results .grid a.card, table.bang td[data-col="code"] a')]
    .map(a => +(/\/p\/(\d+)/.exec(a.getAttribute('href')) || [])[1]).filter(Boolean);
  const rememberList = () => { const ids = idsOnPage(); if (ids.length) try { sessionStorage.setItem(LIST_KEY, JSON.stringify(ids)); } catch { /* private mode */ } };
  rememberList();
  new MutationObserver(rememberList).observe(document.body, { childList: true, subtree: true });   // live search, "Xem thêm"
  const pn = $('#prevnext');
  if (pn) {
    let ids = [];
    try { ids = JSON.parse(sessionStorage.getItem(LIST_KEY)) || []; } catch { /* none */ }
    const at = ids.indexOf(+pn.dataset.id);
    if (at >= 0 && ids.length > 1) {
      const link = (id, text) => id ? Object.assign(document.createElement('a'), { href: '/p/' + id, textContent: text, className: 'btn ghost smallbtn' }) : null;
      const info = Object.assign(document.createElement('span'), { className: 'hint', textContent: `${at + 1}/${ids.length}` });
      pn.append(...[link(ids[at - 1], '‹ Trước'), info, link(ids[at + 1], 'Sau ›')].filter(Boolean));
      pn.hidden = false;
    }
  }

  // Photo viewer: a click on a photo (or the ⤢ button on a search card) shows it large. ← → or swipe go to the next photo
  // on the page, Esc / a click outside closes, a click on the photo switches between "fit the screen" and "full size".
  const ZOOMABLE = '[data-zoom], img[data-full], figure img, .thumbs img';
  const lightUrl = el => el.dataset.zoom || el.dataset.full || (el.currentSrc || el.src).replace(/([?&])size=thumb&?/, '$1').replace(/[?&]$/, '');
  let lb;
  const lightbox = () => {
    if (lb) return lb;
    const mk = (tag, props) => Object.assign(document.createElement(tag), props);
    lb = { dlg: mk('dialog', { className: 'lightbox', ariaLabel: 'Xem ảnh lớn' }), list: [], at: 0 };
    lb.img = mk('img', { alt: '' });
    lb.cap = mk('span', { className: 'lbcap' });
    lb.prev = mk('button', { type: 'button', className: 'lbnav lbprev', textContent: '‹', ariaLabel: 'Ảnh trước' });
    lb.next = mk('button', { type: 'button', className: 'lbnav lbnext', textContent: '›', ariaLabel: 'Ảnh sau' });
    lb.close = mk('button', { type: 'button', className: 'lbclose', textContent: '✕', ariaLabel: 'Đóng' });
    const stage = mk('div', { className: 'lbstage' });
    stage.append(lb.img);
    lb.dlg.append(stage, lb.prev, lb.next, lb.close, lb.cap);
    document.body.append(lb.dlg);
    const go = d => { lb.at = (lb.at + d + lb.list.length) % lb.list.length; show(); };
    lb.prev.onclick = () => go(-1); lb.next.onclick = () => go(1); lb.close.onclick = () => lb.dlg.close();
    lb.dlg.addEventListener('click', e => { if (e.target === lb.dlg || e.target === stage) lb.dlg.close(); });
    lb.img.addEventListener('click', () => lb.dlg.classList.toggle('full'));
    lb.dlg.addEventListener('keydown', e => { if (e.key === 'ArrowLeft') go(-1); else if (e.key === 'ArrowRight') go(1); });
    let x0 = null;
    lb.dlg.addEventListener('touchstart', e => { x0 = e.touches[0].clientX; }, { passive: true });
    lb.dlg.addEventListener('touchend', e => { if (x0 != null && Math.abs(e.changedTouches[0].clientX - x0) > 60) go(e.changedTouches[0].clientX < x0 ? 1 : -1); x0 = null; });
    lb.dlg.addEventListener('close', () => { lb.img.removeAttribute('src'); lb.dlg.classList.remove('full'); });
    return lb;
  };
  const show = () => {
    const el = lb.list[lb.at];
    lb.dlg.classList.remove('full');
    lb.img.src = lightUrl(el);
    lb.img.alt = el.dataset.caption || el.alt || '';
    lb.cap.textContent = (lb.img.alt ? lb.img.alt + ' · ' : '') + (lb.at + 1) + '/' + lb.list.length;
    lb.prev.hidden = lb.next.hidden = lb.list.length < 2;
  };
  document.addEventListener('click', e => {
    const el = e.target.closest(ZOOMABLE);
    if (!el || el.closest('.lightbox, .previews')) return;
    e.preventDefault();
    const box = lightbox();
    box.list = [...document.querySelectorAll(ZOOMABLE)].filter(x => !x.closest('.lightbox, .previews, [hidden]'));
    box.at = Math.max(0, box.list.indexOf(el));
    show();
    box.dlg.showModal();
  });

  // A second tap on "Lưu" must not save twice: switch the submit buttons off once a POST form is sent.
  document.addEventListener('submit', e => {
    if (e.defaultPrevented || e.target.method !== 'post') return;
    setTimeout(() => e.target.querySelectorAll('[type=submit]').forEach(b => { b.disabled = true; }), 0);
  });
  window.addEventListener('pageshow', e => {                   // coming back with the Back button: usable again
    if (e.persisted) document.querySelectorAll('[type=submit]').forEach(b => { b.disabled = false; });
  });

  // "Gửi loạt": remember which products had their description copied today (to know what was already sent), and the
  // last selection (to send the same set again). Kept in this browser only.
  const SENT_KEY = 'kho.sent', LAST_KEY = 'kho.lastbatch';
  const sentMap = () => { try { return JSON.parse(localStorage.getItem(SENT_KEY)) || {}; } catch { return {}; } };
  const today = () => new Date().toDateString();
  const showSent = () => {
    const m = sentMap();
    document.querySelectorAll('#batchpage [data-pid]').forEach(li => {
      const t = m[li.dataset.pid], badge = li.querySelector('.sentbadge');
      const ok = t && new Date(t).toDateString() === today();
      badge.hidden = !ok;
      if (ok) badge.textContent = '✓ đã chép lúc ' + new Date(t).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
    });
  };
  function markSent(ids) {
    const m = sentMap(), now = new Date().toISOString();
    ids.forEach(i => { m[i] = now; });
    for (const k of Object.keys(m)) if (new Date(m[k]).toDateString() !== today()) delete m[k];   // only today's matter
    try { localStorage.setItem(SENT_KEY, JSON.stringify(m)); } catch { /* private mode */ }
    showSent();
  }
  showSent();
  document.addEventListener('click', e => {                    // remember the selection just before "Bỏ chọn tất cả" clears it
    if (e.target.closest('[data-unpick-all]') && picked().length) try { localStorage.setItem(LAST_KEY, JSON.stringify(picked())); } catch { /* private mode */ }
  }, true);
  const last = $('#lastbatch');
  if (last) {
    let ids = [];
    try { ids = JSON.parse(localStorage.getItem(LAST_KEY)) || []; } catch { /* none */ }
    if (ids.length) { last.hidden = false; last.querySelector('a').href = '/gui-loat?ids=' + ids.join(','); last.querySelector('.hint').textContent = `(${ids.length} mẫu)`; }
  }

  // Copy text. navigator.clipboard needs HTTPS, so fall back to a hidden textarea on plain http.
  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return; }
    } catch { /* permission or focus problem: use the textarea fallback below */ }
    const ta = Object.assign(document.createElement('textarea'), { value: text });
    ta.style.cssText = 'position:fixed;opacity:0';
    document.body.append(ta); ta.select();
    const ok = document.execCommand('copy'); ta.remove();
    if (!ok) throw new Error('copy failed');
  }
  document.addEventListener('click', async e => {
    const b = e.target.closest('[data-copy]');
    if (!b) return;
    try {
      await copyText(b.dataset.copy);
      const old = b.dataset.label || b.textContent; b.dataset.label = old;   // feedback on the button itself: always in view
      b.textContent = 'Đã chép ✓';
      if (b.dataset.sent) markSent(b.dataset.sent.split(',').map(Number));
      clearTimeout(b.resetTimer); b.resetTimer = setTimeout(() => { b.textContent = old; }, 2000);
    }
    catch { say('Không chép được, hãy bôi đen và chép tay'); }
  });

  // "Tải tất cả" on the detail page: each photo as its own JPG, a little apart so the browser keeps every one.
  document.addEventListener('click', async e => {
    const b = e.target.closest('[data-download-all]');
    if (!b) return;
    for (const code of b.dataset.downloadAll.split(',')) {
      Object.assign(document.createElement('a'), { href: '/img/' + code, download: code + '.jpg' }).click();
      await new Promise(r => setTimeout(r, 400));
    }
    say('Đã tải ' + b.dataset.downloadAll.split(',').length + ' ảnh. Nếu trình duyệt hỏi "tải nhiều tệp", hãy bấm Cho phép.');
  });

  // Copy the main photo to paste (Ctrl+V) into Zalo. Browsers only take PNG here, and only on HTTPS or localhost.
  async function copyImage(blob) {
    const png = (async () => {
      const bmp = await createImageBitmap(await blob);
      const cv = Object.assign(document.createElement('canvas'), { width: bmp.width, height: bmp.height });
      cv.getContext('2d').drawImage(bmp, 0, 0);
      return new Promise(r => cv.toBlob(r, 'image/png'));
    })();
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]);   // a promise inside: Safari needs write() right in the tap
  }
  // Send photos: Web Share on phones (HTTPS only); on desktop copy the main photo so it can be pasted into Zalo.
  const share = $('#share');
  if (share) share.addEventListener('click', async () => {
    const codes = share.dataset.photos.split(',');
    const blobs = await Promise.all(codes.map(c => fetch('/img/' + c).then(r => r.blob())));
    const files = blobs.map((b, i) => new File([b], codes[i] + '.jpg', { type: 'image/jpeg' }));
    if (navigator.canShare && navigator.canShare({ files })) {
      try { await navigator.share({ files, text: $('[data-copy]').dataset.copy }); say('Đã mở bảng chia sẻ'); }
      catch (e) { if (e.name !== 'AbortError') say('Không gửi được: ' + e.message); }
      return;
    }
    if (navigator.clipboard && window.ClipboardItem) {        // Chrome only accepts image/png here
      try {
        await copyImage(blobs[0]);
        say(files.length > 1 ? 'Đã chép ảnh đầu tiên. Gửi nhiều ảnh trên máy tính: bấm "Tải ZIP".' : 'Đã chép ảnh chính, dán (Ctrl+V) vào Zalo');
        return;
      } catch { /* fall through to the hint */ }
    }
    say('Trình duyệt này chưa hỗ trợ gửi trực tiếp (cần HTTPS). Nhấn giữ ảnh để lưu, hoặc bấm "Tải về".');
  });
})();

// Text size button in the footer: Vừa -> Lớn -> Rất lớn (page zoom, kept in this browser only).
(() => {
  const btn = document.getElementById('zoombtn');
  if (!btn) return;
  const STEPS = [['1', 'Vừa'], ['1.15', 'Lớn'], ['1.3', 'Rất lớn']];
  let at = 0;
  try { at = Math.max(0, STEPS.findIndex(([v]) => v === localStorage.getItem('zoom'))); } catch { /* none */ }
  const show = () => { btn.textContent = 'Cỡ chữ: ' + STEPS[at][1]; };
  show();
  btn.addEventListener('click', () => {
    at = (at + 1) % STEPS.length;
    document.documentElement.style.zoom = STEPS[at][0] === '1' ? '' : STEPS[at][0];
    try { at ? localStorage.setItem('zoom', STEPS[at][0]) : localStorage.removeItem('zoom'); } catch { /* private mode */ }
    show();
  });
})();

// Theme button in the footer: Tự động (follow the system) -> Sáng -> Tối. The choice is kept in this browser only.
(() => {
  const btn = document.getElementById('themebtn');
  if (!btn) return;
  const NAMES = { auto: 'Tự động', light: 'Sáng', dark: 'Tối' }, ORDER = ['auto', 'light', 'dark'];
  let cur = 'auto';
  try { cur = localStorage.getItem('theme') || 'auto'; } catch {}
  if (!NAMES[cur]) cur = 'auto';
  const show = () => { btn.textContent = 'Giao diện: ' + NAMES[cur]; };
  show();
  btn.addEventListener('click', () => {
    cur = ORDER[(ORDER.indexOf(cur) + 1) % ORDER.length];
    if (cur === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = cur;
    try { cur === 'auto' ? localStorage.removeItem('theme') : localStorage.setItem('theme', cur); } catch {}
    show();
  });
})();

// Search box: focus it on a computer so staff can type at once; on a phone it would pop the keyboard over the results.
(() => {
  const q = document.querySelector('#search [name=q]');
  if (q && matchMedia('(pointer: fine)').matches) q.focus();
})();
