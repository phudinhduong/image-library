(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const say = text => { const m = $('#msg'); if (m) m.textContent = text; };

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
      }).catch(e => { if (e.name !== 'AbortError') form.submit(); });
    };
    form.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(run, 250); });
    form.addEventListener('submit', e => { e.preventDefault(); run(); });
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
    try { await copyText(b.dataset.copy); say('Đã chép mô tả'); }
    catch { say('Không chép được, hãy bôi đen và chép tay'); }
  });

  // Send photos: Web Share on phones (HTTPS only); on desktop copy the main photo so it can be pasted into Zalo.
  const share = $('#share');
  if (share) share.addEventListener('click', async () => {
    const codes = share.dataset.photos.split(',');
    const blobs = await Promise.all(codes.map(c => fetch('/img/' + c).then(r => r.blob())));
    const files = blobs.map((b, i) => new File([b], codes[i] + '.jpg', { type: 'image/jpeg' }));
    if (navigator.canShare && navigator.canShare({ files })) {
      try { await navigator.share({ files, text: $('[data-copy]').dataset.copy }); }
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
        say('Đã chép ảnh chính, dán (Ctrl+V) vào Zalo');
        return;
      } catch { /* fall through to the hint */ }
    }
    say('Trình duyệt này chưa hỗ trợ gửi trực tiếp (cần HTTPS). Nhấn giữ ảnh để lưu, hoặc bấm "Tải về".');
  });
})();
