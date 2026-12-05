(() => {
  const $ = (s, r = document) => r.querySelector(s);

  // --- Add form only: flower rows and the live code preview --------------------------------------
  // --- Money inputs (add and edit pages): "đ" outside the box, dots added when leaving it, a typed "đ" is accepted by the server.
  const fmtMoney = v => { const d = v.replace(/\D/g, ''); return d ? Number(d).toLocaleString('vi-VN') : ''; };
  document.querySelectorAll('input[data-money]').forEach(inp => {
    const wrap = Object.assign(document.createElement('div'), { className: 'money' });
    inp.replaceWith(wrap);
    wrap.append(inp, Object.assign(document.createElement('span'), { textContent: 'đ', ariaHidden: 'true' }));
    inp.addEventListener('blur', () => { if (/^[\d.,\sđĐ₫]*$/.test(inp.value)) inp.value = fmtMoney(inp.value); });
    if (/^[\d.,\sđĐ₫]*$/.test(inp.value)) inp.value = fmtMoney(inp.value);
  });

  const form = $('#addform');
  if (form) {
    const rows = $('#flowers'), outs = document.querySelectorAll('.codeout');
    // Spikes per plant: two buttons, the choice lives in a hidden input (the server reads flower_spikes in row order).
    const setSpikes = (row, v) => {
      row.querySelector('[name=flower_spikes]').value = v;
      row.querySelectorAll('.seg button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === String(v))));
    };
    const addRow = () => { rows.append($('#flowerrow').content.cloneNode(true)); setSpikes(rows.lastElementChild, 1); return rows.lastElementChild; };
    [...rows.children].forEach(r => setSpikes(r, r.querySelector('[name=flower_spikes]').value));
    $('#addflower').addEventListener('click', () => addRow().querySelector('input').focus());
    rows.addEventListener('click', e => {
      const b = e.target.closest('.seg button');
      if (b) { setSpikes(b.closest('.fl'), b.dataset.v); showCode(); }
      if (e.target.matches('.rm') && rows.children.length > 1) { e.target.closest('.fl').remove(); showCode(); }
    });
    // Button groups (kiểu trồng, loại chậu): the value lives in the hidden input of the same name; an optional group can be cleared.
    const syncChoice = name => form.querySelectorAll(`[data-choice=${name}] button`).forEach(b =>
      b.setAttribute('aria-pressed', String(b.dataset.v === form.elements[name].value)));
    form.addEventListener('click', e => {
      const b = e.target.closest('[data-choice] button');
      if (!b) return;
      const g = b.closest('[data-choice]'), inp = form.elements[g.dataset.choice];
      inp.value = inp.value === b.dataset.v && g.hasAttribute('data-optional') ? '' : b.dataset.v;
      syncChoice(g.dataset.choice);
      $('#styleerr').hidden = true;
      form.dispatchEvent(new Event('input'));
    });
    syncChoice('style'); syncChoice('pot_type');
    // A flower code that is not in the list yet is allowed (new flower) but is probably a typo: warn, never block.
    const known = new Set([...document.querySelectorAll('#flowerlist option')].map(o => o.value.toUpperCase()));
    rows.addEventListener('focusout', e => {
      if (e.target.name !== 'flower_code') return;
      const row = e.target.closest('.fl'), c = e.target.value.trim().toUpperCase();
      row.querySelector('.fwarn')?.remove();
      if (c && !known.has(c)) row.append(Object.assign(document.createElement('p'), { className: 'fwarn',
        textContent: c + ' là mã hoa mới, chưa có trong danh mục. Đúng chưa?' }));
    });
    rows.addEventListener('input', e => { if (e.target.name === 'flower_code') e.target.closest('.fl').querySelector('.fwarn')?.remove(); });
    // Enter never submits from a text box (a phone's "Go" key would save without photos); only the Lưu button does.
    form.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.defaultPrevented && e.target.matches('input:not([type=checkbox]):not([type=radio])')) e.preventDefault();
    });
    // Leaving with unsaved input asks first.
    let dirty = false, saving = false;
    form.addEventListener('input', () => { dirty = true; });
    form.addEventListener('change', () => { dirty = true; });
    window.addEventListener('beforeunload', e => { if (dirty && !saving) { e.preventDefault(); e.returnValue = ''; } });

    // Enter walks through the rows instead of submitting: code -> plants -> next row (a new one after the last).
    rows.addEventListener('keydown', e => {
      if (e.key !== 'Enter' || !e.target.matches('input')) return;
      e.preventDefault();
      const row = e.target.closest('.fl');
      if (e.target.name === 'flower_code') return row.querySelector('[name=flower_plants]').focus();
      if (!e.target.value.trim()) return $('[data-choice=style] button').focus();
      (row.nextElementSibling || addRow()).querySelector('input').focus();
    });

    // Problems are shown next to the box they belong to; the server still checks everything again.
    const fieldError = (el, text) => {
      const old = (el.closest('.money') || el).nextElementSibling;
      if (old?.classList.contains('ferr')) old.remove();
      el.removeAttribute('aria-invalid');
      if (!text) return;
      el.setAttribute('aria-invalid', 'true');
      (el.closest('.money') || el).after(Object.assign(document.createElement('p'), { className: 'ferr', textContent: text }));
    };
    form.addEventListener('input', e => { if (e.target.matches('[aria-invalid]')) fieldError(e.target, ''); });
    form.addEventListener('change', e => { if (e.target.matches('[aria-invalid]')) fieldError(e.target, ''); });
    form.addEventListener('submit', e => {
      const bad = [];
      const flag = (el, t) => { fieldError(el, t); bad.push(el); };
      form.querySelectorAll('.ferr').forEach(p => p.remove());
      form.querySelectorAll('[aria-invalid]').forEach(x => x.removeAttribute('aria-invalid'));
      const q = $('#quicktext');
      if (!$('#quickpane').hidden && q.value !== (q.dataset.read ?? '')) {   // the line changed after it was last read: read it first
        e.preventDefault(); q.dispatchEvent(new Event('change')); return;
      }
      const serr = $('#styleerr');
      serr.hidden = !!form.elements.style.value;
      if (!serr.hidden) bad.push($('[data-choice=style] button'));
      let any = false;
      for (const r of rows.children) {
        const c = r.querySelector('[name=flower_code]'), n = r.querySelector('[name=flower_plants]');
        const code = c.value.trim(), plants = n.value.trim();
        if (!code && !plants) continue;
        any = true;
        if (!code) flag(c, 'Nhập mã hoa');
        if (!/^[1-9]\d*$/.test(plants)) flag(n, code ? 'Nhập số cây của ' + code.toUpperCase() : 'Nhập số cây');
      }
      if (!any) flag(rows.querySelector('[name=flower_code]'), 'Nhập ít nhất một loại hoa');
      for (const [name, label] of [['pot_price', 'Giá chậu']]) {
        const el = form.elements[name];
        if (el && el.value.trim() && !/^[\d.,\s]+(đ|vnđ|vnd|₫)?$/i.test(el.value.trim())) flag(el, label + ' chỉ gồm chữ số');
      }
      if (bad.length) {                                      // in "Gõ 1 dòng" the boxes are hidden: point at the line instead
        e.preventDefault();
        if (bad[0].closest('[hidden]')) {
          const qm = $('#quickmsg');
          if (qm.hidden) { qm.replaceChildren(Object.assign(document.createElement('li'), { textContent: 'Chưa đủ để tạo mã: gõ mã hoa, số cây và kiểu trồng' })); qm.hidden = false; }
          $('#quicktext').focus();
        } else bad[0].focus();
        return;
      }
      const files = $('#photos').files;
      if (!$('#previews').children.length && !form.elements.copy_photos?.checked && !confirm('Chưa có ảnh nào. Vẫn lưu mẫu?')) { e.preventDefault(); return; }
      try { localStorage.setItem('kho.lastMaker', form.elements.maker.value); localStorage.setItem('kho.lastPot', form.elements.pot_type.value); } catch { /* private mode */ }
      saving = true;                                         // lock: a second click would issue a second code
      const btn = $('#savebtn'), mb = [...files].reduce((t, f) => t + f.size, 0) / 1048576;
      btn.disabled = true;
      btn.textContent = files.length ? `Đang lưu… (tải ${files.length} ảnh, ${mb.toFixed(1)} MB)` : 'Đang lưu…';
    });
    window.addEventListener('pageshow', e => { if (e.persisted) { saving = false; $('#savebtn').disabled = false; $('#savebtn').textContent = 'Lưu mẫu'; } });
    // A code never changes after it is issued, so show it before saving.
    let timer;
    async function showCode() {
      const p = new URLSearchParams();
      for (const el of form.querySelectorAll('[name=style],[name=flower_code],[name=flower_spikes],[name=flower_plants]')) p.append(el.name, el.value);
      try {
        const j = await (await fetch('/them/ma?' + p)).json();
        outs.forEach(o => { o.textContent = j.code || j.error; o.classList.toggle('bad', !j.code); });
      } catch { outs.forEach(o => { o.textContent = '…'; }); }
      const codes = new Set([...rows.querySelectorAll('[name=flower_code]')].map(i => i.value.trim().toUpperCase()).filter(Boolean));
      $('#mixhint').hidden = codes.size < 2;
    }
    form.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(showCode, 250); });
    showCode();
  }

  // --- Edit page: same small helpers as the add page (button groups, leave warning, no double save, Enter never submits).
  const eform = $('#editform');
  if (eform) {
    eform.addEventListener('click', e => {
      const b = e.target.closest('[data-choice] button');
      if (!b) return;
      const g = b.closest('[data-choice]'), inp = eform.elements[g.dataset.choice];
      inp.value = inp.value === b.dataset.v && g.hasAttribute('data-optional') ? '' : b.dataset.v;
      g.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x.dataset.v === inp.value)));
      eform.dispatchEvent(new Event('change'));
    });
    eform.addEventListener('keydown', e => {
      if (e.key === 'Enter' && e.target.matches('input:not([type=checkbox]):not([type=radio])')) e.preventDefault();
    });
    let dirty = false, saving = false;
    eform.addEventListener('input', () => { dirty = true; });
    eform.addEventListener('change', () => { dirty = true; });
    window.addEventListener('beforeunload', e => { if (dirty && !saving) { e.preventDefault(); e.returnValue = ''; } });
    eform.addEventListener('submit', () => {
      saving = true;
      const btn = $('#savebtn'), files = $('#photos').files;
      btn.disabled = true;
      btn.textContent = files.length ? `Đang lưu… (tải ${files.length} ảnh)` : 'Đang lưu…';
    });
    window.addEventListener('pageshow', e => { if (e.persisted) { saving = false; $('#savebtn').disabled = false; $('#savebtn').textContent = 'Lưu thay đổi'; } });
  }

  // --- "Tạo mã" has two ways in: one typed line ("Gõ 1 dòng") or the boxes ("Điền từng ô"). The line is read by the
  // server as you type and written into the boxes, so switching shows exactly what was understood and lets you fix it.
  let setInternal = () => {};                                 // set below once the photo picker exists
  let quickInternal = false;                                  // line said "thiệp"/"nội bộ": photos chosen later start as internal
  const qtext = $('#quicktext');
  if (qtext && form) {
    const chips = $('#quickchips'), msg = $('#quickmsg'), warn = $('#quickwarn');
    const setMode = m => {
      $('#quickpane').hidden = m !== 'quick'; $('#manualpane').hidden = m !== 'manual';
      form.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.mode === m)));
      try { localStorage.setItem('addMode', m); } catch {}
    };
    let stored = null;
    try { stored = localStorage.getItem('addMode'); } catch {}
    const prefilled = form.elements.style.value || [...form.querySelectorAll('[name=flower_code]')].some(i => i.value);
    setMode(prefilled ? 'manual' : stored || 'quick');
    if (!prefilled) try {                                        // a batch is usually from one maker and one kind of pot: start from the last ones
      const m = localStorage.getItem('kho.lastMaker'), p = localStorage.getItem('kho.lastPot');
      if (m && !form.elements.maker.value) form.elements.maker.value = m;
      if (p) form.querySelector(`[data-choice=pot_type] [data-v="${p}"]`)?.click();
    } catch { /* private mode */ }        // a returned or copied form is shown in the boxes
    form.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => {
      setMode(b.dataset.mode);
      (b.dataset.mode === 'quick' ? qtext : form.querySelector('[name=flower_code]')).focus();
    }));

    $('#quickpane').addEventListener('click', e => {             // an example line: put it in the box and read it
      const b = e.target.closest('[data-ex]');
      if (!b) return;
      qtext.value = b.dataset.ex;
      qtext.dispatchEvent(new Event('change')); qtext.focus();
    });

    const label = (name, v) => !v ? '' : form.querySelector(`[data-choice=${name}] [data-v="${v}"]`)?.textContent
                                  || [...(form.elements[name].options || [])].find(o => o.value === v)?.textContent || v;
    const pressed = name => form.querySelectorAll(`[data-choice=${name}] button`).forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === form.elements[name].value)));
    // Flowers and style always follow the line; the other boxes are only filled when the line has them.
    const fill = j => {
      const rows = $('#flowers');
      rows.replaceChildren();
      for (const [c, sp, n] of j.flowers.length ? j.flowers : [['', 1, '']]) {
        rows.append($('#flowerrow').content.cloneNode(true));
        const r = rows.lastElementChild;
        r.querySelector('[name=flower_code]').value = c;
        r.querySelector('[name=flower_plants]').value = n;
        r.querySelector('[name=flower_spikes]').value = sp;
        r.querySelectorAll('.seg button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === String(sp))));
      }
      form.elements.style.value = j.style || ''; pressed('style');
      form.querySelectorAll('[name=extra]').forEach(b => { b.checked = j.extras.includes(b.value); });
      const set = (name, v) => { if (v != null && v !== '') form.elements[name].value = v; };
      set('maker', j.maker); set('pot_type', j.pot_type); pressed('pot_type');
      if (form.elements.pot_price) set('pot_price', j.pot_price?.toLocaleString('vi-VN'));
      set('note', j.note);
      if (j.internal) { quickInternal = true; setInternal(true); }
      form.dispatchEvent(new Event('input'));
    };
    const list = (ul, items) => { ul.replaceChildren(...items.map(t => Object.assign(document.createElement('li'), { textContent: t }))); ul.hidden = !items.length; };
    let timer, seq = 0;
    qtext.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(read, 400); });
    qtext.addEventListener('change', () => { clearTimeout(timer); read(); });
    async function read() {
      const mine = ++seq, fd = new FormData(), text = qtext.value;
      fd.append('text', text);
      if (!text.trim()) { qtext.dataset.read = text; list(msg, []); list(warn, []); chips.hidden = true; return; }
      let j;
      try { j = await (await fetch('/them/doc-nhanh', { method: 'POST', body: fd })).json(); } catch { return; }
      if (mine !== seq) return;                                // a newer keystroke already asked again
      qtext.dataset.read = text;
      list(msg, j.errors); list(warn, j.warnings);
      const parts = [
        ...j.flowers.map(([c, sp, n]) => ['Hoa', `${c} ×${n} cây, ${sp} vòi`]),
        ['Kiểu', label('style', j.style)], ['Giá thêm', j.extra_names.join(', ')], ['Thợ', label('maker', j.maker)], ['Chậu', label('pot_type', j.pot_type)],
        ['Giá chậu', j.pot_price == null ? '' : j.pot_price.toLocaleString('vi-VN') + 'đ'],
        ['Ghi chú', j.note], ['Ảnh', j.internal ? 'chỉ nội bộ' : '']].filter(([, v]) => v);
      chips.replaceChildren(...parts.map(() => Object.assign(document.createElement('span'), { className: 'chip', innerHTML: '<b></b> <i></i>' })));
      parts.forEach(([k, v], i) => { chips.children[i].firstChild.textContent = k; chips.children[i].lastChild.textContent = v; });
      chips.hidden = !parts.length;
      fill(j);
    }
  }

  // --- Photo picker (add and edit pages). Each selection is appended, so several camera shots can be added one by one.
  const input = $('#photos'), list = $('#previews');
  if (!input) return;
  const internalName = input.dataset.internalName || 'internal';
  const positionName = input.dataset.positionName || 'position';
  const defaultPos = input.dataset.defaultPosition || 'bottom_right';
  const hasLogo = input.dataset.hasLogo === '1';             // a logo file exists: offer a logo choice per photo
  const logoName = input.dataset.logoName || 'logo_mode', logoPosName = input.dataset.logoPosName || 'logo_pos';
  const defLogo = input.dataset.defaultLogo || 'none', defLogoPos = input.dataset.defaultLogoPos || 'top_left';
  const LOGO_MODES = [['none', 'Không logo'], ['color', 'Logo màu'], ['white', 'Logo trắng']];
  const LOGO_POS = [['top_left', 'Trên trái'], ['top_center', 'Trên giữa'], ['top_right', 'Trên phải'],
                    ['bottom_left', 'Dưới trái'], ['bottom_center', 'Dưới giữa'], ['bottom_right', 'Dưới phải']];
  const withMain = input.dataset.main !== undefined;          // radio "Ảnh chính" among the new photos (add page only)
  const POS = [['bottom_right', 'Dưới phải'], ['bottom_left', 'Dưới trái'], ['top_right', 'Trên phải'], ['top_left', 'Trên trái']];
  let items = [], main = 0;                                   // items: {file, internal, position, logo, logoPos, dup}

  const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };

  // Ask the server whether a very similar photo is already stored (nothing is saved by this call).
  // The same call also keeps the photo on the server (a token), so saving later sends no pictures: slow Wi-Fi or an error
  // message cannot lose them. If the call fails the file simply travels with the form as before.
  function check(it) {
    const fd = new FormData(); fd.append('photo', it.file);
    fetch('/anh/tam', { method: 'POST', body: fd }).then(r => r.json()).then(j => { if (j.token) it.token = j.token; it.dup = j; render(); }).catch(() => {});
  }

  function dupNote(it) {
    if (!it.dup) return null;
    if (it.dup.error) return el('p', { className: 'dupwarn err', textContent: it.dup.error });
    if (!it.dup.matches.length) return null;
    const p = el('p', { className: 'dupwarn' });
    p.append('Ảnh này có thể đã được nhập: ');
    it.dup.matches.forEach((m, i) => {
      if (i) p.append('; ');
      p.append(el('a', { href: m.hidden ? '/p/' + m.product_id + '/sua' : '/p/' + m.product_id, target: '_blank', textContent: m.product }),
               m.exact ? ' (giống hệt)' : ' (gần giống)');
    });
    return p;
  }

  function render() {
    const dt = new DataTransfer();
    items.forEach(it => { if (!it.token) dt.items.add(it.file); });
    input.files = dt.files;                                   // pictures not yet on the server travel with the form, in order
    list.replaceChildren(...items.map((it, i) => {
      const li = el('li', {}, el('input', { type: 'hidden', name: 'photo_token', value: it.token || '' }),
                    el('input', { type: 'hidden', name: 'photo_name', value: it.name }));
      const img = new Image();
      img.alt = it.name; img.src = it.file ? URL.createObjectURL(it.file) : '/anh/tam/' + it.token;
      img.onerror = () => img.replaceWith(el('span', { className: 'nopreview', textContent: 'HEIC' }));
      const mock = el('span', { className: 'stampmock pos-' + it.position, textContent: 'mã' });
      const lmock = el('span', { className: 'logomock lp-' + it.logoPos, textContent: 'logo', hidden: it.logo === 'none' });
      const ctl = el('div');
      if (withMain) {
        const r = el('input', { type: 'radio', name: 'main', value: i, checked: i === main, onchange: () => { main = i; } });
        ctl.append(el('label', {}, r, ' Ảnh chính'));
      }
      const posName = v => POS.find(([k]) => k === v)[1], logoLabel = () => it.logo === 'none' ? 'Không logo' : LOGO_MODES.find(([k]) => k === it.logo)[1] + ' ' + LOGO_POS.find(([k]) => k === it.logoPos)[1].toLowerCase();
      const sum = el('summary', { textContent: `Mã ${posName(it.position).toLowerCase()}${hasLogo ? ' · ' + logoLabel() : ''} · Chỉnh` });
      const upd = () => { sum.textContent = `Mã ${posName(it.position).toLowerCase()}${hasLogo ? ' · ' + logoLabel() : ''} · Chỉnh`; };
      const pos = el('select', { name: positionName, onchange: e => { it.position = e.target.value; mock.className = 'stampmock pos-' + it.position; upd(); } },
                     ...POS.map(([v, t]) => el('option', { value: v, textContent: t, selected: v === it.position })));
      const more = el('details', { className: 'photoopts' }, sum);
      more.append(el('label', { className: 'posrow' }, 'Vị trí mã ', pos));
      if (hasLogo) {
        const lm = el('select', { name: logoName, onchange: e => { it.logo = e.target.value; lmock.hidden = it.logo === 'none'; lp.closest('label').hidden = it.logo === 'none'; upd(); } },
                      ...LOGO_MODES.map(([v, t]) => el('option', { value: v, textContent: t, selected: v === it.logo })));
        const lp = el('select', { name: logoPosName, onchange: e => { it.logoPos = e.target.value; lmock.className = 'logomock lp-' + it.logoPos; upd(); } },
                      ...LOGO_POS.map(([v, t]) => el('option', { value: v, textContent: t, selected: v === it.logoPos })));
        more.append(el('label', { className: 'posrow' }, 'Logo ', lm));
        more.append(el('label', { className: 'posrow', hidden: it.logo === 'none' }, 'Vị trí logo ', lp));
      }
      const cb = el('input', { type: 'checkbox', name: internalName, value: i, checked: it.internal, onchange: e => { it.internal = e.target.checked; } });
      ctl.append(el('label', {}, cb, ' Chỉ nội bộ'));
      ctl.append(el('button', { type: 'button', className: 'rm', ariaLabel: 'Bỏ ảnh', textContent: '×', onclick: () => {
        items.splice(i, 1);
        main = Math.min(main > i ? main - 1 : main, Math.max(items.length - 1, 0));
        render();
      } }));
      if (items.length > 1) more.append(el('button', { type: 'button', className: 'ghostbtn smallbtn', textContent: 'Áp dụng cho tất cả ảnh', onclick: () => {
        items.forEach(x => { x.position = it.position; x.logo = it.logo; x.logoPos = it.logoPos; });
        render();
      } }));
      ctl.append(more);
      const tw = el('div', { className: 'thumbwrap tappable', title: 'Chạm vào một góc ảnh để đặt mã vào góc đó', onclick: e => {
        const r = tw.getBoundingClientRect();                     // which quarter of the picture was touched = where the code goes
        it.position = `${(e.clientY - r.top) / r.height < 0.5 ? 'top' : 'bottom'}_${(e.clientX - r.left) / r.width < 0.5 ? 'left' : 'right'}`;
        mock.className = 'stampmock pos-' + it.position; pos.value = it.position; upd();
      } }, img, mock, lmock);
      li.append(tw, ctl);
      const note = dupNote(it);
      if (note) li.append(note);
      return li;
    }));
  }

  try {                                                       // photos kept on the server after an error: show them again
    const kept = JSON.parse($('#kept')?.textContent || '[]');
    items = kept.map(k => ({ token: k.token, name: k.name, internal: !!k.internal, position: k.position || defaultPos,
                             logo: k.logo || defLogo, logoPos: k.logo_pos || defLogoPos, dup: null }));
    main = Math.max(0, kept.findIndex(k => k.main));
  } catch { items = []; }

  setInternal = on => { items.forEach(it => { it.internal = on; }); render(); };
  const take = files => {
    const bad = [], ok = [...files].filter(f => {
      if (!/\.(jpe?g|png|webp|heic|heif)$/i.test(f.name)) { bad.push(`Ảnh «${f.name}»: chỉ nhận JPG, PNG, WEBP, HEIC`); return false; }
      if (f.size > 40 << 20) { bad.push(`Ảnh «${f.name}» quá lớn (tối đa 40 MB)`); return false; }
      return true;
    });
    let errBox = $('#photoerr');
    if (!errBox) { errBox = el('ul', { id: 'photoerr', className: 'errors', hidden: true, role: 'alert' }); list.before(errBox); }
    errBox.replaceChildren(...bad.map(t => el('li', { textContent: t })));
    errBox.hidden = !bad.length;
    const added = ok.map(file => ({ file, name: file.name, internal: quickInternal, position: defaultPos, logo: defLogo, logoPos: defLogoPos, dup: null }));
    items = items.concat(added);
    render();
    added.forEach(check);
    input.form?.dispatchEvent(new Event('change'));         // counts as an edit (leave-page warning)
  };
  if (items.length) render();
  // Three ways in: the file picker (several at once), the camera button (one shot at a time), or dragging files onto the box.
  input.addEventListener('change', () => take(input.files));
  const cam = $('#photocam');
  cam?.addEventListener('change', () => { take(cam.files); cam.value = ''; });
  const zone = input.closest('fieldset') || input.parentElement;
  let depth = 0;                                              // dragenter/leave also fire for children: count them
  zone.addEventListener('dragenter', e => { if (e.dataTransfer?.types.includes('Files')) { depth++; zone.classList.add('dragging'); } });
  zone.addEventListener('dragleave', () => { if (--depth <= 0) { depth = 0; zone.classList.remove('dragging'); } });
  zone.addEventListener('dragover', e => { if (e.dataTransfer?.types.includes('Files')) e.preventDefault(); });
  zone.addEventListener('drop', e => {
    if (!e.dataTransfer?.files.length) return;
    e.preventDefault(); depth = 0; zone.classList.remove('dragging');
    take(e.dataTransfer.files);
  });
  // Ctrl+V (or paste from the menu) of a copied picture or screenshot: taken as photos. Text pastes are left alone.
  const pastebox = $('#pastebox'), pastenote = $('#pastenote');
  const takePasted = pics => {                                // clipboard pictures are all called image.png: give each its own name
    const stamp = Date.now();
    pastebox.hidden = pastenote.hidden = true;
    take(pics.map((f, i) => /\.\w+$/.test(f.name) && f.name.toLowerCase() !== 'image.png' ? f
      : new File([f], `dan-${stamp}-${i + 1}.${f.type.split('/')[1].replace('jpeg', 'jpg')}`, { type: f.type })));
  };
  window.addEventListener('paste', e => {
    const pics = [...(e.clipboardData?.files || [])].filter(f => f.type.startsWith('image/'));
    if (!pics.length) return;
    e.preventDefault();
    takePasted(pics);
  });
  // "Dán ảnh" button: reads the clipboard directly where the browser allows it (https or localhost). On plain http (the shop's
  // wifi address) it does not, so a box is shown to long-press and choose Paste there: that works on phones too.
  $('#photopaste')?.addEventListener('click', async () => {
    try {
      const pics = [];
      for (const it of await navigator.clipboard.read()) {
        const type = it.types.find(t => t.startsWith('image/'));
        if (type) pics.push(new File([await it.getType(type)], 'image.png', { type }));
      }
      if (pics.length) return takePasted(pics);
      pastenote.textContent = 'Chưa có ảnh nào được sao chép. Hãy sao chép ảnh trước rồi bấm lại.';
      pastebox.hidden = true;
    } catch {
      pastenote.textContent = 'Trình duyệt không cho nút đọc ảnh ở địa chỉ này. Nhấn giữ vào ô dưới rồi chọn Dán (máy tính: bấm Ctrl+V).';
      pastebox.hidden = false;
      pastebox.focus();
    }
    pastenote.hidden = false;
  });
  // A file dropped beside the box would make the browser open it and leave the page: take it as a photo instead.
  window.addEventListener('drop', e => {
    if (!e.dataTransfer?.types.includes('Files') || zone.contains(e.target)) return;
    e.preventDefault(); depth = 0; zone.classList.remove('dragging');
    take(e.dataTransfer.files);
  });
})();
