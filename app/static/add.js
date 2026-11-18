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
    const rows = $('#flowers'), out = $('#codepreview');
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
    // Enter walks through the rows instead of submitting: code -> plants -> next row (a new one after the last).
    rows.addEventListener('keydown', e => {
      if (e.key !== 'Enter' || !e.target.matches('input')) return;
      e.preventDefault();
      const row = e.target.closest('.fl');
      if (e.target.name === 'flower_code') return row.querySelector('[name=flower_plants]').focus();
      if (!e.target.value.trim()) return form.elements.maker.focus();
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
      if (!form.elements.style.value) flag(form.elements.style, 'Chọn kiểu trồng');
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
      for (const [name, label] of [['retail_price', 'Giá lẻ'], ['wholesale_price', 'Giá sỉ']]) {
        const el = form.elements[name];
        if (el.value.trim() && !/^[\d.,\s]+(đ|vnđ|vnd|₫)?$/i.test(el.value.trim())) flag(el, label + ' chỉ gồm chữ số');
      }
      if (bad.length) { e.preventDefault(); bad[0].focus(); }
    });
    // A code never changes after it is issued, so show it before saving.
    let timer;
    async function showCode() {
      const p = new URLSearchParams();
      for (const el of form.querySelectorAll('[name=style],[name=flower_code],[name=flower_spikes],[name=flower_plants]')) p.append(el.name, el.value);
      try {
        const j = await (await fetch('/them/ma?' + p)).json();
        out.textContent = j.code || j.error;
        out.classList.toggle('bad', !j.code);
      } catch { out.textContent = '…'; }
    }
    form.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(showCode, 250); });
    showCode();
  }

  // --- "Điền nhanh": the server reads one line of text, the form is filled in, staff review and press Lưu.
  let setInternal = () => {};                                 // set below once the photo picker exists
  let quickInternal = false;                                  // line said "thiệp"/"nội bộ": photos chosen later start as internal
  // Two steps: "Xem trước" shows what was understood as chips, "Điền vào form" applies it.
  const qgo = $('#quickgo');
  let parsed = null;
  if (qgo && form) {
    const chips = $('#quickchips'), msg = $('#quickmsg');
    const optText = (name, v) => v ? [...form.elements[name].options].find(o => o.value === v)?.textContent || v : '';
    const reset = () => { parsed = null; qgo.textContent = 'Xem trước'; chips.hidden = true; };
    $('#quicktext').addEventListener('input', reset);
    qgo.addEventListener('click', async () => {
      if (parsed) {                                              // step 2: apply
        const j = parsed, set = (name, v) => { const e = form.elements[name]; if (e) e.value = v || ''; };
        const rows = $('#flowers');
        if (j.flowers.length) {
          rows.replaceChildren();
          for (const [c, sp, n] of j.flowers) {
            rows.append($('#flowerrow').content.cloneNode(true));
            const r = rows.lastElementChild;
            r.querySelector('[name=flower_code]').value = c;
            r.querySelector('[name=flower_plants]').value = n;
            r.querySelector('[name=flower_spikes]').value = sp;
            r.querySelectorAll('.seg button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === String(sp))));
          }
        }
        set('style', j.style); set('maker', j.maker); set('pot_type', j.pot_type);
        set('retail_price', j.retail == null ? '' : j.retail.toLocaleString('vi-VN'));
        set('wholesale_price', j.wholesale == null ? '' : j.wholesale.toLocaleString('vi-VN'));
        set('note', j.note);
        quickInternal = j.internal;
        setInternal(j.internal);
        form.dispatchEvent(new Event('input'));
        reset();
        return;
      }
      const fd = new FormData();
      fd.append('text', $('#quicktext').value);
      let j;
      try { j = await (await fetch('/them/doc-nhanh', { method: 'POST', body: fd })).json(); } catch { return; }
      msg.replaceChildren(...[...j.errors, ...j.warnings].map(t => Object.assign(document.createElement('li'), { textContent: t })));
      msg.hidden = !msg.children.length;
      const parts = [
        ...j.flowers.map(([c, sp, n]) => ['Hoa', `${c} ×${n}${sp == 2 ? ' (2 vòi)' : ''}`]),
        ['Kiểu', optText('style', j.style)], ['Thợ', optText('maker', j.maker)], ['Chậu', optText('pot_type', j.pot_type)],
        ['Giá lẻ', j.retail == null ? '' : j.retail.toLocaleString('vi-VN') + 'đ'],
        ['Giá sỉ', j.wholesale == null ? '' : j.wholesale.toLocaleString('vi-VN') + 'đ'],
        ['Ghi chú', j.note], ['Ảnh', j.internal ? 'chỉ nội bộ' : '']].filter(([, v]) => v);
      chips.replaceChildren(...parts.map(([k, v]) => Object.assign(document.createElement('span'), { className: 'chip', innerHTML: '<b></b> <i></i>' })));
      parts.forEach(([k, v], i) => { chips.children[i].firstChild.textContent = k; chips.children[i].lastChild.textContent = v; });
      chips.hidden = !parts.length;
      if (parts.length) { parsed = j; qgo.textContent = 'Điền vào form'; }
    });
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
  function check(it) {
    const fd = new FormData(); fd.append('photo', it.file);
    fetch('/anh/kiem-tra', { method: 'POST', body: fd }).then(r => r.json()).then(j => { it.dup = j; render(); }).catch(() => {});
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
    items.forEach(it => dt.items.add(it.file));
    input.files = dt.files;                                   // the form submits exactly this list, in this order
    list.replaceChildren(...items.map((it, i) => {
      const li = el('li');
      const img = new Image();
      img.alt = it.file.name; img.src = URL.createObjectURL(it.file);
      img.onerror = () => img.replaceWith(el('span', { className: 'nopreview', textContent: 'HEIC' }));
      const mock = el('span', { className: 'stampmock pos-' + it.position, textContent: 'mã' });
      const lmock = el('span', { className: 'logomock lp-' + it.logoPos, textContent: 'logo', hidden: it.logo === 'none' });
      const ctl = el('div');
      if (withMain) {
        const r = el('input', { type: 'radio', name: 'main', value: i, checked: i === main, onchange: () => { main = i; } });
        ctl.append(el('label', {}, r, ' Ảnh chính'));
      }
      const pos = el('select', { name: positionName, onchange: e => { it.position = e.target.value; mock.className = 'stampmock pos-' + it.position; } },
                     ...POS.map(([v, t]) => el('option', { value: v, textContent: t, selected: v === it.position })));
      ctl.append(el('label', { className: 'posrow' }, 'Vị trí mã ', pos));
      if (hasLogo) {
        const lm = el('select', { name: logoName, onchange: e => { it.logo = e.target.value; lmock.hidden = it.logo === 'none'; lp.closest('label').hidden = it.logo === 'none'; } },
                      ...LOGO_MODES.map(([v, t]) => el('option', { value: v, textContent: t, selected: v === it.logo })));
        const lp = el('select', { name: logoPosName, onchange: e => { it.logoPos = e.target.value; lmock.className = 'logomock lp-' + it.logoPos; } },
                      ...LOGO_POS.map(([v, t]) => el('option', { value: v, textContent: t, selected: v === it.logoPos })));
        ctl.append(el('label', { className: 'posrow' }, 'Logo ', lm));
        const lpl = el('label', { className: 'posrow', hidden: it.logo === 'none' }, 'Vị trí logo ', lp);
        ctl.append(lpl);
      }
      const cb = el('input', { type: 'checkbox', name: internalName, value: i, checked: it.internal, onchange: e => { it.internal = e.target.checked; } });
      ctl.append(el('label', {}, cb, ' Chỉ nội bộ'));
      ctl.append(el('button', { type: 'button', className: 'rm', ariaLabel: 'Bỏ ảnh', textContent: '×', onclick: () => {
        items.splice(i, 1);
        main = Math.min(main > i ? main - 1 : main, Math.max(items.length - 1, 0));
        render();
      } }));
      li.append(el('div', { className: 'thumbwrap' }, img, mock, lmock), ctl);
      const note = dupNote(it);
      if (note) li.append(note);
      return li;
    }));
  }

  setInternal = on => { items.forEach(it => { it.internal = on; }); render(); };
  input.addEventListener('change', () => {
    const added = [...input.files].map(file => ({ file, internal: quickInternal, position: defaultPos, logo: defLogo, logoPos: defLogoPos, dup: null }));
    items = items.concat(added);
    render();
    added.forEach(check);
  });
})();
