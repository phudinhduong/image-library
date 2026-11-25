(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const say = text => { const m = $('#msg'); if (m) m.textContent = text; };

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
    document.querySelectorAll('.navmore[open]').forEach(d => { if (!d.contains(e.target)) d.open = false; });   // menu closes on outside tap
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

  // Live search: refetch the page and swap #results (the form still works without JS).
  const form = $('#search');
  if (form) {
    let timer, ctl;
    const run = () => {
      const url = '/?' + new URLSearchParams(new FormData(form));
      ctl?.abort(); ctl = new AbortController();
      fetch(url, { signal: ctl.signal }).then(r => r.text()).then(html => {
        $('#results').innerHTML = new DOMParser().parseFromString(html, 'text/html').querySelector('#results').innerHTML;
        history.replaceState(null, '', url);
        refreshPicks();
      }).catch(e => { if (e.name !== 'AbortError') form.submit(); });
    };
    form.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(run, 250); });
    form.addEventListener('submit', e => { e.preventDefault(); run(); });
  }

  // "Xem thêm": add the next page under the ones already shown (the link still works without JS).
  document.addEventListener('click', e => {
    const more = e.target.closest('a.more');
    if (!more) return;
    e.preventDefault();
    fetch(more.href).then(r => r.text()).then(html => {
      const doc = new DOMParser().parseFromString(html, 'text/html');
      $('#results .grid').append(...doc.querySelectorAll('#results .grid > li'));
      const next = doc.querySelector('#results a.more');
      next ? more.setAttribute('href', next.getAttribute('href')) : more.remove();
      refreshPicks();
    }).catch(() => { location.href = more.href; });
  });

  // A second tap on "Lưu" must not save twice: switch the submit buttons off once a POST form is sent.
  document.addEventListener('submit', e => {
    if (e.defaultPrevented || e.target.method !== 'post') return;
    setTimeout(() => e.target.querySelectorAll('[type=submit]').forEach(b => { b.disabled = true; }), 0);
  });
  window.addEventListener('pageshow', e => {                   // coming back with the Back button: usable again
    if (e.persisted) document.querySelectorAll('[type=submit]').forEach(b => { b.disabled = false; });
  });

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
      clearTimeout(b.resetTimer); b.resetTimer = setTimeout(() => { b.textContent = old; }, 2000);
    }
    catch { say('Không chép được, hãy bôi đen và chép tay'); }
  });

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
        const bmp = await createImageBitmap(blobs[0]);
        const cv = Object.assign(document.createElement('canvas'), { width: bmp.width, height: bmp.height });
        cv.getContext('2d').drawImage(bmp, 0, 0);
        const png = await new Promise(r => cv.toBlob(r, 'image/png'));
        await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]);
        say(files.length > 1 ? 'Đã chép ảnh đầu tiên. Gửi nhiều ảnh trên máy tính: bấm "Tải ZIP".' : 'Đã chép ảnh chính, dán (Ctrl+V) vào Zalo');
        return;
      } catch { /* fall through to the hint */ }
    }
    say('Trình duyệt này chưa hỗ trợ gửi trực tiếp (cần HTTPS). Nhấn giữ ảnh để lưu, hoặc bấm "Tải về".');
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
