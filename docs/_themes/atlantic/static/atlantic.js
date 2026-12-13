(() => {
  const root = document.documentElement;
  const mode = document.querySelector('#mode');
  const menu = document.querySelector('#chapters');
  const narrow = matchMedia('(max-width: 860px)');
  const resize = () => { menu.open = !narrow.matches; };
  resize();
  narrow.addEventListener('change', resize);
  const active = document.querySelector('.chapters a.current, .chapters a.active');
  if (active) {
    active.setAttribute('aria-current', 'page');
    const nav = document.querySelector('.chapters');
    if (!narrow.matches && active.offsetTop > nav.clientHeight - 60) {
      nav.scrollTop = active.offsetTop - nav.clientHeight / 2;
    }
  }
  mode.hidden = false;
  mode.onclick = () => {
    root.dataset.mode = root.dataset.mode === 'light' ? 'dark' : 'light';
    try { localStorage.setItem('atlantic-mode', root.dataset.mode); } catch {}
  };
  document.addEventListener('keydown', e => {
    if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey &&
        !e.target.matches('input,textarea,[contenteditable]')) {
      e.preventDefault();
      document.querySelector('.lookup input').focus();
    }
  });
  document.querySelectorAll('article table').forEach(table => {
    const box = document.createElement('div');
    box.className = 'table-scroll';
    box.tabIndex = 0;
    table.before(box);
    box.append(table);
  });
  if (navigator.clipboard) document.querySelectorAll('.highlight-bash pre, .highlight-shell pre, .highlight-json pre').forEach(pre => {
    const copy = document.createElement('button');
    copy.className = 'copy';
    copy.textContent = 'Copy';
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(pre.innerText);
        copy.textContent = 'Copied';
      } catch {
        const range = document.createRange();
        range.selectNodeContents(pre);
        const selection = getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        copy.textContent = 'Selected';
      }
      setTimeout(() => { copy.textContent = 'Copy'; }, 1800);
    };
    pre.before(copy);
  });
})();
