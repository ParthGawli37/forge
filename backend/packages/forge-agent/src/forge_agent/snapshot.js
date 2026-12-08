() => {
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const clean = (t) => (t || '').replace(/\s+/g, ' ').trim().slice(0, 120);
  const nameOf = (el) => {
    if (el.getAttribute('aria-label')) return clean(el.getAttribute('aria-label'));
    const by = el.getAttribute('aria-labelledby');
    if (by) {
      const text = by.split(/\s+/).map((id) => document.getElementById(id))
        .filter(Boolean).map((l) => l.innerText).join(' ');
      if (clean(text)) return clean(text);
    }
    if (el.labels && el.labels.length) return clean(el.labels[0].innerText);
    if (el.placeholder) return clean(el.placeholder);
    if (['BUTTON', 'A'].includes(el.tagName) || ['button', 'link'].includes(el.getAttribute('role'))) {
      return clean(el.innerText);
    }
    if (el.tagName === 'INPUT' && ['submit', 'button'].includes(el.type)) return clean(el.value);
    // The HTML name attribute is not an accessible name: a field with only that stays unnamed.
    return clean(el.getAttribute('title') || '');
  };
  const forms = [...document.forms];
  const formOf = (el) => (el.form ? forms.indexOf(el.form) : -1);
  const out = [];
  const sel = 'input, select, textarea, button, a[href], [role=button], [role=link]';
  for (const el of document.querySelectorAll(sel)) {
    if (!visible(el) || el.disabled) continue;
    const tag = el.tagName.toLowerCase();
    let kind = 'field';
    if (tag === 'a' || el.getAttribute('role') === 'link') kind = 'link';
    else if (tag === 'button' || el.getAttribute('role') === 'button'
             || (tag === 'input' && ['submit', 'button', 'reset'].includes(el.type))) kind = 'button';
    const type = tag === 'input' ? (el.type || 'text') : tag;
    if (type === 'hidden') continue;
    out.push({
      kind, tag, type,
      name: nameOf(el),
      required: !!el.required,
      min_length: el.minLength > 0 ? el.minLength : null,
      max_length: el.maxLength > 0 && el.maxLength < 100000 ? el.maxLength : null,
      min: el.min !== undefined && el.min !== '' ? String(el.min) : null,
      max: el.max !== undefined && el.max !== '' ? String(el.max) : null,
      pattern: el.pattern || null,
      options: tag === 'select' ? [...el.options].map((o) => o.label)  // what select_option(label=) matches, kept whole
        .filter((l) => l.trim() && l.length <= 200).slice(0, 20) : [],
      href: kind === 'link' ? (el.getAttribute('href') || '') : null,
      form: formOf(el),
      submits: kind === 'button' && el.type !== 'button' && el.type !== 'reset' && formOf(el) >= 0,
    });
  }
  const headings = [...document.querySelectorAll('h1, h2')].filter(visible)
      .map(h => clean(h.innerText)).filter(Boolean).slice(0, 10);
  return { title: document.title, headings, elements: out.slice(0, 200) };
}
