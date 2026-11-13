(() => {
  const $ = (s, r = document) => r.querySelector(s);

  // --- Add form only: flower rows and the live code preview --------------------------------------
  const form = $('#addform');
  if (form) {
    const rows = $('#flowers'), out = $('#codepreview');
    $('#addflower').addEventListener('click', () => {
      rows.append($('#flowerrow').content.cloneNode(true));
      rows.lastElementChild.querySelector('input').focus();
    });
    rows.addEventListener('click', e => {
      if (e.target.matches('.rm') && rows.children.length > 1) { e.target.closest('.fl').remove(); showCode(); }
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

  input.addEventListener('change', () => {
    const added = [...input.files].map(file => ({ file, internal: false, position: defaultPos, logo: defLogo, logoPos: defLogoPos, dup: null }));
    items = items.concat(added);
    render();
    added.forEach(check);
  });
})();
