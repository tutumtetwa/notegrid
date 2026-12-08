(() => {
  const $ = (s) => document.querySelector(s);
  const root = document.documentElement;
  const store = { get(k) { try { return localStorage.getItem(k); } catch { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch {} } };

  const saved = store.get('theme');
  if (saved) root.dataset.theme = saved;
  $('#theme')?.addEventListener('click', () => {
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    store.set('theme', root.dataset.theme);
  });

  const toast = (msg) => {
    const t = $('#toast'); if (!t) return;
    t.textContent = msg; t.classList.add('show');
    clearTimeout(toast.timer); toast.timer = setTimeout(() => t.classList.remove('show'), 2600);
  };

  // word count
  const text = $('#text'), count = $('#count');
  const recount = () => { const n = (text.value.match(/\S+/g) || []).length; count.textContent = `${n.toLocaleString()} word${n === 1 ? '' : 's'}`; };
  text?.addEventListener('input', recount); if (text) recount();

  // file picker + drag and drop
  const file = $('#file'), drop = $('#drop'), fileLabel = $('#file-label');
  const showFile = () => {
    const f = file.files[0];
    drop.classList.toggle('has-file', !!f);
    fileLabel.textContent = f ? `${f.name} (${Math.max(1, Math.round(f.size / 1024))} KB)` : 'or upload a file';
  };
  file?.addEventListener('change', showFile);
  ['dragenter', 'dragover'].forEach((e) => drop?.addEventListener(e, () => drop.classList.add('over')));
  ['dragleave', 'drop'].forEach((e) => drop?.addEventListener(e, () => drop.classList.remove('over')));

  // submit: block empty, show progress
  $('#compose')?.addEventListener('submit', (e) => {
    if (!text.value.trim() && !file.files.length) { e.preventDefault(); toast('Paste some text or pick a file first.'); text.focus(); return; }
    const go = $('#go'); go.disabled = true; go.textContent = 'Summarizing…';
  });

  // copy
  $('#copy')?.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText($('#summary').innerText.trim()); toast('Summary copied'); }
    catch { toast("Couldn't copy. Select the text instead."); }
  });

  // listen
  const listen = $('#listen'), player = $('#player');
  listen?.addEventListener('click', async () => {
    if (player.src) { player.hidden = false; player.play(); return; }
    listen.disabled = true; listen.textContent = 'Preparing audio…';
    try {
      const r = await fetch(listen.dataset.url, { method: 'POST' });
      if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.error || 'Audio failed'); }
      player.src = URL.createObjectURL(await r.blob());
      player.hidden = false; player.play().catch(() => {});
    } catch (err) { toast(err.message); }
    finally { listen.disabled = false; listen.textContent = 'Listen'; }
  });
})();
