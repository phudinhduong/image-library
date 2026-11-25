// Internal table: choose columns (remembered in this browser). Row ticks are handled by app.js (data-pick).
(() => {
  const KEY = 'kho.cols', boxes = [...document.querySelectorAll('input[data-col]')];
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY)); } catch {}
  const apply = () => {
    const on = new Set(boxes.filter(b => b.checked).map(b => b.dataset.col));
    document.querySelectorAll('#bang [data-col]').forEach(c => { c.hidden = !on.has(c.dataset.col); });
  };
  if (saved) boxes.forEach(b => { b.checked = saved.includes(b.dataset.col); });
  boxes.forEach(b => b.addEventListener('change', () => {
    apply();
    try { localStorage.setItem(KEY, JSON.stringify(boxes.filter(x => x.checked).map(x => x.dataset.col))); } catch {}
  }));
  apply();

  // "Hiện ảnh" / "Ẩn ảnh": the photo column is one of the columns, this is just a shortcut to it.
  const thumbBox = boxes.find(b => b.dataset.col === 'thumb'), thumbBtn = document.getElementById('thumbtoggle');
  const syncThumb = () => { if (thumbBtn && thumbBox) { thumbBtn.textContent = thumbBox.checked ? '🖼 Ẩn ảnh' : '🖼 Hiện ảnh'; thumbBtn.setAttribute('aria-pressed', String(thumbBox.checked)); } };
  thumbBox?.addEventListener('change', syncThumb);
  thumbBtn?.addEventListener('click', () => { thumbBox.checked = !thumbBox.checked; thumbBox.dispatchEvent(new Event('change')); });
  syncThumb();

  // "Sửa": the edit page opens in a pop-up over the table (it is the same page, shown without the site header);
  // when it reports "saved" the table is reloaded so the row shows the new values.
  const dlg = document.getElementById('editdlg'), frame = document.getElementById('editframe');
  const closeEdit = () => { if (dlg?.open) dlg.close(); frame.src = 'about:blank'; };
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-edit]');
    if (b && dlg) {
      document.getElementById('editttl').textContent = 'Sửa ' + b.dataset.code;
      frame.src = '/p/' + b.dataset.edit + '/sua?embed=1';
      dlg.showModal();
    } else if (e.target.closest('[data-closeedit]')) closeEdit();
  });
  dlg?.addEventListener('click', e => { if (e.target === dlg) closeEdit(); });           // click on the dark area
  window.addEventListener('message', e => {
    if (e.origin !== location.origin || !e.data?.kho) return;
    if (e.data.kho === 'saved') location.reload(); else if (e.data.kho === 'close') closeEdit();
  });

  // --- Edit a cell in place: Enter/F2/typing opens it, Enter saves and goes down, Esc cancels, arrows move between cells.
  const table = document.getElementById('bang'), msg = document.getElementById('cellmsg');
  if (!table) return;
  const say = (t, err) => { msg.textContent = t; msg.classList.toggle('err', !!err); };
  const cells = () => [...table.querySelectorAll('td.edit:not([hidden])')];
  const money = n => n === '' || n == null ? '' : Number(n).toLocaleString('vi-VN');
  const show = (td, raw) => {
    td.dataset.raw = raw ?? '';
    if (td.dataset.col === 'note') {
      td.replaceChildren(Object.assign(document.createElement('span'), { className: 'note', title: td.dataset.raw,
        textContent: td.dataset.raw.length > 40 ? td.dataset.raw.slice(0, 39) + '…' : td.dataset.raw }));
    } else td.textContent = money(td.dataset.raw);
  };
  const neighbour = (td, dr, dc) => {
    const tr = td.parentElement, col = [...tr.children].indexOf(td);
    if (dr) {                                                     // same column, next row that has an editable cell
      let r = tr;
      while ((r = dr > 0 ? r.nextElementSibling : r.previousElementSibling)) {
        const c = r.children[col];
        if (c?.classList.contains('edit') && !c.hidden) return c;
      }
      return null;
    }
    const row = [...tr.querySelectorAll('td.edit:not([hidden])')];
    return row[row.indexOf(td) + dc] || null;
  };

  function open(td, first) {
    if (td.classList.contains('editing')) return;
    const note = td.dataset.col === 'note';
    const inp = Object.assign(document.createElement('input'), { value: first ?? td.dataset.raw, inputMode: note ? 'text' : 'numeric' });
    inp.setAttribute('aria-label', note ? 'Ghi chú' : 'Giá chậu');
    td.classList.add('editing');
    td.replaceChildren(inp);
    inp.focus();
    if (first == null) inp.select();
    let done = false;
    const finish = async (save, then) => {
      if (done) return;
      done = true;
      const before = td.dataset.raw;
      td.classList.remove('editing');
      if (!save || inp.value.trim() === before) { show(td, before); then?.(); return; }
      const fd = new FormData();
      fd.append('pid', td.dataset.pid); fd.append('field', td.dataset.col); fd.append('value', inp.value);
      show(td, before);                                           // keep the old value on screen until the server agrees
      td.classList.remove('bad-cell');
      try {
        const r = await fetch('/bang/sua', { method: 'POST', body: fd }), j = await r.json();
        if (!r.ok) { td.classList.add('bad-cell'); say(`${td.parentElement.querySelector('[data-col=code]')?.textContent.trim()}: ${j.error}`, true); return; }
        show(td, j.value ?? '');
        td.classList.add('saved');
        setTimeout(() => td.classList.remove('saved'), 1000);
        say('Đã lưu.');
      } catch { td.classList.add('bad-cell'); say('Không lưu được, kiểm tra kết nối rồi thử lại.', true); }
      finally { then?.(); }
    };
    inp.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); const nx = neighbour(td, 1, 0); finish(true, () => (nx || td).focus()); }
      else if (e.key === 'Escape') { e.preventDefault(); finish(false, () => td.focus()); }
      else if (e.key === 'Tab') { e.preventDefault(); const nx = neighbour(td, 0, e.shiftKey ? -1 : 1); finish(true, () => (nx || td).focus()); }
    });
    inp.addEventListener('blur', () => finish(true));
  }

  table.addEventListener('click', e => { const td = e.target.closest('td.edit'); if (td && !e.target.closest('a')) { td.focus(); open(td); } });
  table.addEventListener('keydown', e => {
    const td = e.target.closest?.('td.edit');
    if (!td || e.target !== td) return;
    const go = (dr, dc) => { const n = neighbour(td, dr, dc); if (n) { e.preventDefault(); n.focus(); } };
    if (e.key === 'ArrowDown') go(1, 0);
    else if (e.key === 'ArrowUp') go(-1, 0);
    else if (e.key === 'ArrowRight') go(0, 1);
    else if (e.key === 'ArrowLeft') go(0, -1);
    else if (e.key === 'Enter' || e.key === 'F2') { e.preventDefault(); open(td); }
    else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); open(td, e.key); }
  });
})();
