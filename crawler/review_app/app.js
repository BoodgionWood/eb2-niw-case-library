(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const $$ = query => Array.from(document.querySelectorAll(query));
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[c]);
  const paths = {
    search: 'M19 10.5a8 8 0 1 1-16 0 8 8 0 1 1 16 0ZM16.4 16.4 21 21',
    help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM9.3 9a2.8 2.8 0 1 1 4 2.5c-1 .6-1.3 1.1-1.3 2.5M12 17h.01',
    export: 'M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
    sort: 'M3 6h10M3 12h7M3 18h4M17 4v16m-4-4 4 4 4-4',
    sidebar: 'M4 4h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1V5q0-1 1-1ZM9 4v16M5.5 8h1m-1 4h1',
    split: 'M3 5h7v14H3zM14 5h7v14h-7z',
    left: 'm15 6-6 6 6 6', right: 'm9 6 6 6-6 6', up: 'm6 15 6-6 6 6', down: 'm6 9 6 6 6-6',
    close: 'm6 6 12 12M6 18 18 6', plus: 'M5 12h14M12 5v14', minus: 'M5 12h14',
    toTop: 'M5 4h14M12 20V9m-5 5 5-5 5 5', jump: 'M5 4v9q0 2 2 2h12m-5-5 5 5-5 5',
    scan: 'M3 8V5q0-2 2-2h3M16 3h3q2 0 2 2v3M3 16v3q0 2 2 2h3M16 21h3q2 0 2-2v-3M7 9h10M7 12h10M7 15h6',
    check: 'm4.5 12.5 5 5 10-11',
    saved: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0Zm-14 0 3 3 5-6',
    bookmark: 'M6 3h12a1 1 0 0 1 1 1v17l-7-4-7 4V4a1 1 0 0 1 1-1Z',
    flag: 'M5 21V4c5-4 10 4 15 0v11c-5 4-10-4-15 0',
    info: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v6M12 7h.01',
    pdf: 'M14 2H6q-2 0-2 2v16q0 2 2 2h12q2 0 2-2V8l-6-6ZM14 2v6h6M8 12h8m-8 4h6',
    external: 'M14 4h6v6M10 14 20 4M19 14v5q0 1-1 1H5q-1 0-1-1V6q0-1 1-1h5',
    alert: 'M10.4 4.3 2 18.6c-.7 1.2.1 2.4 1.6 2.4h16.8c1.5 0 2.3-1.2 1.6-2.4L13.6 4.3a1.8 1.8 0 0 0-3.2 0ZM12 10v4m0 3h.01',
    note: 'M10 3H5v18h14V9M9 10h4m-4 4h6m-6 3h5M16 4l2-2v6m-2 0h4',
    calendar: 'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM7 3v4M17 3v4M3 10h18m-13 5h4',
    comment: 'M4 18V6q0-2 2-2h12q2 0 2 2v9q0 2-2 2H9l-5 4v-3ZM8 9h8m-8 4h5',
    quote: 'M9.5 6H4v6h5.5c0 4-2.2 5.5-5 6M20 6h-5.5v6H20c0 4-2.2 5.5-5 6',
    undo: 'M3 10h11a6 6 0 0 1 0 12h-3M9 4l-6 6 6 6',
    copy: 'M10 9h10v12H10zM6 15H4V3h10v2',
    file: 'M12 3v12M7 8l5-5 5 5M4 14v5q0 2 2 2h12q2 0 2-2v-5',
    go: 'M3 12h17m-6-6 6 6-6 6'
  };
  function icon(name, size = 17) {
    return '<svg aria-hidden="true" width="' + size + '" height="' + size +
      '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
      paths[name] + '"/></svg>';
  }
  $$('[data-icon]').forEach(el => {
    el.innerHTML = icon(el.dataset.icon, el.dataset.icon === 'help' ? 20 : 17);
  });

  const VERDICTS = {after: 'Prefer after', before: 'Prefer before', fix: 'Needs work'};
  const VERSION = 'aao-review-v1';
  const PREFIX = VERSION + '/case/';
  const prefsKey = VERSION + '/view';
  const number = n => n.toLocaleString('en-US');
  const date = (s, short = false) => new Date(s + 'T12:00:00').toLocaleDateString('en-US',
    {month: short ? 'short' : 'long', day: 'numeric', year: 'numeric'});
  const unit = (n, name) => number(n) + ' ' + name + (n === 1 ? '' : 's');
  const isPolicy = c => c.kind === 'policy_manual_eb2_niw';
  const isReference = c => isPolicy(c) || c.kind === 'precedent_dhanasar';
  const shortName = c => isReference(c) ? c.ref : c.name;
  const referenceFiles = new Map();
  const storageKey = c => PREFIX + (c.previousId || c.id);
  const issueType = flag => !flag ? '' : ['date', 'unassigned'].includes(flag) ? flag : 'note';
  function flagsText(c) {
    const labels = [];
    if (c.flags.includes('date')) labels.push('Date mismatch');
    if (c.flags.includes('unassigned')) labels.push('Conflicting note number');
    const numbers = c.flags.filter(flag => issueType(flag) === 'note');
    if (numbers.length) labels.push((numbers.length === 1 ? 'Unlinked note ' : 'Unlinked notes ') + numbers.join(', '));
    return labels.join(' · ');
  }
  let catalog, cases, current, doc, activeFlag, list = [], scope = 'all', mode = 'a', fontSize = 17;
  let newest = true, position = 0, changeIndex = -1, changes = [], previousScroll = null;
  let request = 0, toastTimeout, rowWindow = '', lastIssue, selectedText = null, savedView = {};
  const records = new Map();
  const lookup = new Map();
  const batches = new Map();
  const small = matchMedia('(max-width: 960px)');
  const stacked = matchMedia('(max-width: 760px)');
  let pdfVisible = false, pdfShare = 50, pdfFocus = null;
  let caseReading = {mode:'a', pdfVisible:false};
  let storageOK = true;

  async function decode(id) {
    const b64 = $(id).textContent.trim();
    const bytes = bytesOf(b64);
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    return new Response(stream).json();
  }
  const bytesOf = s => Uint8Array.fromBase64 ? Uint8Array.fromBase64(s) :
    Uint8Array.from(atob(s), c => c.charCodeAt(0));
  // IDs and exports stay repository-relative. Only browser links need the parent folder.
  const libraryFile = path => '../' + path;
  function pdfSource() {
    if (!doc?.referencePdf) return referenceFiles.get(current.id) || libraryFile(current.pdf);
    if (!referenceFiles.has(current.id)) {
      const file = new File([bytesOf(doc.referencePdf)], current.pdf.split('/').at(-1), {type:'application/pdf'});
      referenceFiles.set(current.id, URL.createObjectURL(file));
    }
    return referenceFiles.get(current.id);
  }
  async function loadCase(index) {
    const batch = Math.floor(index / catalog.size);
    if (!batches.has(batch)) {
      if (batches.size >= 4) batches.delete(batches.keys().next().value);
      batches.set(batch, decode('part-' + batch));
    }
    return (await batches.get(batch))[index % catalog.size];
  }

  function toast(message, time = 2600) {
    clearTimeout(toastTimeout);
    $('toast').textContent = message;
    $('toast').hidden = false;
    toastTimeout = setTimeout(() => $('toast').hidden = true, time);
  }
  function storageWarning() {
    storageOK = false;
    $('saveState').classList.add('error');
    $('saveState').textContent = 'Unsaved · export before closing';
    toast('Browser storage is unavailable. Export your feedback before closing.', 6500);
  }
  function record(c = current) {
    return records.get(c.id) || {selected: false, verdict: '', comment: '', quotes: [], dateChoice: ''};
  }
  const hasFeedback = r => Boolean(r.comment.trim() || r.quotes.length || r.dateChoice);
  const reviewed = r => Boolean(r?.verdict || r?.dateChoice);
  const hasData = r => Boolean(r.selected || r.verdict || hasFeedback(r));
  function update(c, fields) {
    const next = {...record(c), ...fields, sha: c.sha, updated: new Date().toISOString()};
    const keep = hasData(next);
    if (keep) records.set(c.id, next);
    else records.delete(c.id);
    try {
      if (keep) localStorage.setItem(storageKey(c), JSON.stringify(next));
      else localStorage.removeItem(storageKey(c));
    } catch { if (storageOK) storageWarning(); }
  }
  function persistView() {
    if (!storageOK) return;
    try {
      localStorage.setItem(prefsKey, JSON.stringify({
        scope, id: current?.id, mode, fontSize, only: $('changesOnly').checked, newest, pdfVisible, pdfShare, caseReading,
        filter: $('filter').value, status: $('status').value, query: $('search').value, flag: activeFlag
      }));
    } catch { storageWarning(); }
  }
  function parseRecord(c, obj) {
    if (!obj || obj.sha !== c.sha || typeof obj.selected !== 'boolean' ||
        !(obj.verdict === '' || Object.hasOwn(VERDICTS, obj.verdict)) ||
        !['', 'filename', 'printed'].includes(obj.dateChoice) ||
        (obj.dateChoice && !c.pdfDate) || typeof obj.comment !== 'string' || obj.comment.length > 12000 ||
        !Array.isArray(obj.quotes) || obj.quotes.length > 100) return null;
    const quotes = [];
    for (const q of obj.quotes) {
      if (!q || !['before', 'after'].includes(q.version) ||
          typeof q.text !== 'string' || q.text.length > 3000 || (q.flag && !c.flags.includes(q.flag))) return null;
      if (q.place && (q.version !== 'after' || !/^\d+$/.test(q.flag))) return null;
      quotes.push({version:q.version, text:q.text, flag:q.flag || '', place:!!q.place,
        block:Number.isSafeInteger(q.block) ? q.block : null,
        page:Number.isInteger(q.page) && q.page >= 1 && q.page <= c.pages ? q.page : null});
    }
    return {selected:obj.selected, verdict:obj.verdict, comment:obj.comment, quotes, dateChoice:obj.dateChoice,
      sha:c.sha, updated:typeof obj.updated === 'string' ? obj.updated.slice(0,32) : ''};
  }
  function loadLocal() {
    try {
      savedView = JSON.parse(localStorage.getItem(prefsKey) || '{}') || {};
      for (let i = 0; i < localStorage.length; i++) {
        const key = localStorage.key(i);
        if (!key.startsWith(PREFIX)) continue;
        const c = lookup.get(key.slice(PREFIX.length));
        if (!c) continue;
        try {
          const r = parseRecord(c, JSON.parse(localStorage.getItem(key)));
          if (r && hasData(r)) records.set(c.id, r);
        } catch { /* Leave an unreadable entry untouched. */ }
      }
      $('saveState').innerHTML = icon('saved',16) + ' Saved locally';
    } catch { storageWarning(); }
  }

  function inScope(c) {
    if (scope === 'references') return isReference(c);
    if (scope === 'all') return !isPolicy(c);
    return scope === 'selected' ? !!records.get(c.id)?.selected : !!c.flags.length;
  }
  function matching(c) {
    const r = records.get(c.id);
    const filter = $('filter').value;
    if (filter === 'initial' ? !c.initialReview : filter === 'new' ? !c.new : filter === 'archived' ? c.new :
        filter === 'flagged' ? !c.flags.length : filter && filter !== c.date.slice(0,4) &&
        !c.flags.some(flag => filter === issueType(flag))) return false;
    switch ($('status').value) {
      case 'open': return !reviewed(r);
      case 'done': return reviewed(r);
      case 'comment': return !!r && hasFeedback(r);
      case '': return true;
      default: return r?.verdict === $('status').value;
    }
  }
  function filters() {
    const options = scope === 'review' ? [
      ['', 'All issues'], ['initial', 'Original review list (' + cases.filter(c=>c.initialReview).length + ')'],
      ['note', 'Unlinked notes'], ['date', 'Date mismatch'], ['unassigned', 'Note conflict']
    ] : [['', 'All cases'], ['new', 'New additions'], ['archived', 'Previously held'], ['flagged', 'Flagged'],
      ...[...new Set(cases.filter(c=>c.date).map(c => c.date.slice(0,4)))].sort().reverse().map(y => [y,y])];
    $('filter').innerHTML = options.map(([id,label]) => '<option value="' + id + '">' + label + '</option>').join('');
  }
  function counts() {
    let chosen = 0, done = 0, total = 0, checked = 0;
    for (const c of cases) {
      const r = records.get(c.id);
      if (r?.selected) chosen++;
      if (inScope(c)) { total++; if (reviewed(r)) done++; }
    }
    for (const c of list) if (records.get(c.id)?.selected) checked++;
    $('totalSelected').textContent = number(chosen);
    $('selectionBar').hidden = chosen === 0;
    $('seeSelection').textContent = unit(chosen, 'decision') + ' selected';
    $('progress').max = total || 1;
    $('progress').value = done;
    $('percent').textContent = (total ? Math.floor(done / total * 100) : 0) + '%';
    $('done').textContent = number(done) + ' of ' + number(total);
    $('count').textContent = unit(list.length,scope === 'references' ? 'reference' : 'decision');
    $('selectAll').checked = checked > 0 && checked === list.length;
    $('selectAll').disabled = list.length === 0;
    $('selectAll').indeterminate = checked > 0 && checked < list.length;
    renderSelection();
  }
  function renderSelection() {
    const selected = !!current && record().selected;
    $('selectCurrent').setAttribute('aria-pressed', selected);
    $('selectCurrent').title = selected ? 'Remove from Selected (S)' : 'Select this decision (S)';
    $('selectCurrent').setAttribute('aria-label', $('selectCurrent').title);
  }
  function resultIcon(r) {
    if (r.verdict) {
      const label = {before:'Before', after:'After', fix:'Needs work'}[r.verdict];
      return '<span class="row-status" data-choice="' + r.verdict + '">' +
        icon(r.verdict === 'fix' ? 'flag' : 'check',14) + label + '</span>';
    }
    if (r.dateChoice) return '<span class="row-status" data-choice="after">' + icon('check',14) + 'Date chosen</span>';
    return hasFeedback(r) ? '<span class="row-status" title="Feedback saved">' + icon('comment',15) + '</span>' : '';
  }
  function listOption(c) {
    const r = record(c);
    const active = current?.id === c.id;
    const type = issueType(c.flags[0]);
    const tag = isReference(c) ?
      '<span class="row-detail">' + unit(c.pages,'page') + ' · ' + unit(c.notes,'footnote') + '</span>' :
      type ? '<span class="flag-tag ' + type + '">' +
      icon(type === 'date' ? 'calendar' : type === 'unassigned' ? 'alert' : 'note',14) +
      esc(flagsText(c)) + '</span>' :
      '<span class="row-detail clip">' + esc(c.ref && c.ref !== 'Matter of Dhanasar' ? 'In Re ' + c.ref : 'AAO decision') +
      (c.new ? ' · New' : '') + ' · ' + unit(c.pages,'page') + '</span>';
    return '<div class="case-option' + (active ? ' active' : '') + '" data-index="' + c.index + '">' +
      '<input aria-label="Select ' + esc(shortName(c)) + '" type="checkbox" ' + (r.selected ? 'checked' : '') + '>' +
      '<button aria-current="' + active + '" title="' + esc(c.intro || shortName(c)) + '">' +
      '<span class="row-title">' + (isReference(c) ? esc(c.ref) : date(c.date,true)) + resultIcon(r) + '</span>' +
      '<span class="name">' + esc(isPolicy(c) ? 'Volume 6 · Part F · Chapter 5' :
        isReference(c) ? '26 I&N Dec. 884 · AAO 2016' : c.name) + (c.duplicate ? ' · ' + c.folder : '') + '</span>' + tag + '</button></div>';
  }
  // Draw only the visible portion of a several-thousand-case collection.
  const ROW_HEIGHT = 90;
  function renderList(force = false) {
    const el = $('list');
    const first = Math.max(0, Math.floor(el.scrollTop / ROW_HEIGHT) - 6);
    const end = Math.min(list.length, Math.ceil((el.scrollTop + el.clientHeight)/ ROW_HEIGHT) + 7);
    const key = first + ':' + end;
    if (!force && key === rowWindow) return;
    rowWindow = key;
    el.innerHTML = list.length ? '<div style="height:' + first * ROW_HEIGHT + 'px"></div>' +
      list.slice(first, end).map(listOption).join('') +
      '<div style="height:' + (list.length-end) * ROW_HEIGHT + 'px"></div>' :
      '<p class="list-end">No matching decisions</p>';
  }
  function revealCase() {
    const el = $('list');
    const y = position * ROW_HEIGHT;
    if (y < el.scrollTop) el.scrollTop = y;
    else if (y + ROW_HEIGHT > el.scrollTop + el.clientHeight) el.scrollTop = y + ROW_HEIGHT - el.clientHeight;
    renderList(true);
  }
  function showList(expand) {
    if (small.matches) {
      $('app').classList.toggle('mobile-open', expand);
      $('scrim').hidden = !expand;
      if (expand) revealCase();
    } else {
      $('app').classList.toggle('narrow', !expand);
    }
  }
  function placeholder(title, description, button = '', action = null) {
    $('document').hidden = true;
    $('placeholder').hidden = false;
    $('placeholder').innerHTML = icon('split',34) + '<h2>' + esc(title) + '</h2><p>' + esc(description) + '</p>' +
      (button ? '<button class="btn outline" id="emptyAction">' + esc(button) + '</button>' : '');
    if (action) $('emptyAction').onclick = action;
  }
  function refresh(preferred = current?.id, usePosition = false) {
    const query = $('search').value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    list = cases.filter(c => inScope(c) && matching(c) && query.every(word => c.search.includes(word)));
    if (!newest && scope !== 'references') list.reverse();
    $('app').classList.toggle('references',scope === 'references');
    $('toc').hidden = scope !== 'references' || !list.length;
    $('sort').innerHTML = (newest ? 'Newest first ' : 'Oldest first ') + icon('sort',14);
    for (const el of [$('status'), $('filter')]) el.parentElement.classList.toggle('active', !!el.value);
    $$('[data-scope]').forEach(el => el.setAttribute('aria-pressed', el.dataset.scope === scope));
    counts();
    const oldPos = position;
    position = list.findIndex(c => c.id === preferred);
    if (position < 0) position = usePosition ? Math.max(0, Math.min(oldPos, list.length-1)) : 0;
    $('list').scrollTop = 0;
    renderList(true);
    if (!list.length) {
      current = doc = null;
      $('pdfViewer').replaceChildren();
      request++;
      if (scope === 'selected' && ![...records.values()].some(r => r.selected)) {
        placeholder('No selections yet', 'Use the checkboxes in the list to collect decisions here.',
          'Browse decisions', () => setScope('all'));
      } else {
        placeholder('No decisions match', 'Try a different search or clear the filters.',
          'Clear filters', () => setScope(scope));
      }
      persistView();
    } else if (list[position].id === current?.id && doc) {
      revealCase(); renderNav(); persistView();
    } else {
      openCase(position);
    }
  }
  function setScope(value) {
    if (scope !== 'references' && value === 'references') caseReading = {mode, pdfVisible};
    if (scope === 'references' && value !== scope) {
      mode = caseReading.mode; pdfVisible = caseReading.pdfVisible;
      doc = null;
    }
    scope = value; filters();
    if (scope === 'references') { mode = 'a'; pdfVisible = true; }
    $('search').value = ''; $('status').value = '';
    if (current && scope === 'references') doc = null;
    refresh(current && isReference(current) && scope === 'references' ? current.id : null);
    if (small.matches) showList(true);
  }
  function renderNav() {
    $('previous').disabled = position === 0;
    $('forward').disabled = position >= list.length - 1;
    $('position').textContent = number(position+1) + ' / ' + number(list.length);
    const end = position === list.length - 1;
    $('next').innerHTML = end ? 'Finish' + icon('check') : 'Next' + icon('right');
    $('next').title = end ? 'Review progress and export' : 'Next decision (J)';
  }
  function moveCase(direction) {
    const next = position + direction;
    if (next >= 0 && next < list.length) openCase(next);
  }
  async function openCase(index) {
    const ticket = ++request;
    const target = list[index];
    // Keep the current decision open for comments even when the user's
    // verdict makes it fall out of a filtered queue. Reconcile on navigation.
    if (current && current !== target && !matching(current)) {
      list = list.filter(matching);
      counts();
    }
    current = target;
    position = list.indexOf(target);
    doc = null;
    $('pdfViewer').replaceChildren();
    activeFlag = current.flags.find(f => issueType(f) === $('filter').value) || current.flags[0] || '';
    if (savedView.id === current.id && current.flags.includes(savedView.flag)) activeFlag = savedView.flag;
    savedView = {};
    $('quoteTools').hidden = true; selectedText = null; previousScroll = lastIssue = null;
    revealCase(); persistView();
    $('reader').classList.add('loading');
    $('document').inert = true;
    try {
      const data = await loadCase(current.index);
      if (ticket !== request) return;
      doc = data;
      $('document').hidden = false; $('placeholder').hidden = true;
      $('reader').classList.remove('loading'); $('document').inert = false;
      $('heading').textContent = isReference(current) ? current.ref : date(current.date);
      const meta = [isPolicy(current) ? 'Volume 6 · Part F · Chapter 5' :
        isReference(current) ? '26 I&N Dec. 884 (AAO 2016)' : current.name];
      if (current.duplicate) meta.push('Folder ' + current.folder);
      if (current.ref && !isReference(current)) meta.push('In Re ' + current.ref);
      meta.push(unit(current.pages,'page'));
      if (current.notes) meta.push(unit(current.notes,'note'));
      $('meta').innerHTML = meta.map((x,i) => '<span class="' + (i ? '' : 'name') + '">' + esc(x) + '</span>').join('<span class="dot"></span>');
      $('pdf').href = pdfSource();
      $('pdf').title = isPolicy(current) ? 'Open the chapter print copy in a new tab' : 'Open the original PDF in a new tab';
      $('pdf').setAttribute('aria-label',$('pdf').title);
      $('officialPdf').href = current.url;
      $('officialLabel').textContent = isPolicy(current) ? 'USCIS chapter' : 'Official PDF';
      $('sourceLabel').textContent = isPolicy(current) ? 'Print copy' : 'Original PDF';
      document.title = shortName(current) + ' · EB-2 NIW Case Library';
      renderSelection(); renderNav(); renderIssue(); referenceNav(); layoutPdf(); renderReader(); renderFeedback();
      if (pdfVisible) openPdfPage(matchPage());
    } catch (err) {
      if (ticket === request) placeholder('Could not open this decision', err.message, 'Try again', () => openCase(index));
    }
  }

  function referenceNav() {
    $('referenceBar').hidden = !isReference(current);
    $('toc').replaceChildren();
    if (!isReference(current)) return;
    $('refNotice').textContent = isPolicy(current) ?
      'Advanced Degree or Exceptional Ability · PDF printed from USCIS HTML' :
      'Precedent decision · December 27, 2016 · Original DOJ PDF';
    const sections = [], notes = [];
    doc.a.forEach((text,i) => {
      if (/^#{2,4} /.test(text) || /^\*(First|Second|Third) Prong:/.test(text)) {
        const title = text.replace(/^#+ /,'').replace(/^\*|\*$/g,'');
        sections.push([i,title,doc.page.a[i]]);
      }
      const note = text.match(/^\[\^(\d+)\]:/);
      if (note) notes.push([note[1],doc.page.a[i]]);
    });
    $('jumpSection').innerHTML = '<option value="">Jump to section</option><option value="top">Beginning</option>' +
      sections.map(([i,s])=>'<option value="' + i + '">' + esc(s) + '</option>').join('');
    $('jumpNote').innerHTML = '<option value="">Footnotes (' + notes.length + ')</option>' +
      notes.map(([n,p])=>'<option value="' + n + '">Note ' + n + ' · p. ' + p + '</option>').join('');
    $('toc').innerHTML = '<h2>Contents</h2>' + sections.map(([i,s,p])=>
      '<button data-section="' + i + '" class="' + (doc.a[i].startsWith('## ') ? 'major' : '') +
      '"><span>' + esc(s) + '</span><small>' + (p || '') + '</small></button>').join('');
  }
  function goToSection(i) {
    if (!doc || !i) return;
    if (small.matches) showList(false);
    if (mode !== 'a') switchMode('a');
    if (i === 'top') { $('top').click(); return; }
    const block = revealBlock('a','[data-block="' + i + '"]');
    if (block && doc.a[i] === '## Notes' && !pageOf(block)) {
      const firstNote = document.querySelector('#reader .note');
      if (pdfVisible && firstNote) openPdfPage(pageOf(firstNote),true,firstNote);
    }
  }
  // Render only the structures in decision Markdown. Source words and
  // feedback always enter the page as escaped text, including OCR fragments.
  function painted(text, start, marks) {
    if (!marks?.length) return esc(text);
    let html = '', cursor = 0;
    for (const [x,y] of marks) {
      const from = Math.max(x-start,0), to = Math.min(y-start,text.length);
      if (to <= from) continue;
      html += esc(text.slice(cursor,from)) + '<mark>' + esc(text.slice(from,to)) + '</mark>';
      cursor = to;
    }
    return html + esc(text.slice(cursor));
  }
  function inline(text, start, marks) {
    const regex = isPolicy(current) ?
      /\[\^(\d+)\]|\[([^\[\]\n]+)\]\((https?:\/\/(?:[^()\s]|\([^()\s]*\))+)\)|(\*{1,2})([^\n*]+)\4|\\\*/g :
      /\[\^(\d+)\]|\[redacted\]|\b(?:FURTHER )?ORDER:/g;
    let result = '', cursor = 0;
    for (const token of text.matchAll(regex)) {
      result += painted(text.slice(cursor, token.index), start+cursor, marks);
      const offset = start+token.index;
      if (token[1]) {
        result += '<button type="button" class="ref" data-ref="' + token[1] +
          '" aria-label="Go to footnote ' + token[1] + '">' + painted(token[1],offset+2,marks) + '</button>';
      } else if (token[2]) {
        result += '<a href="' + esc(token[3]) + '" target="_blank" rel="noopener noreferrer">' +
          inline(token[2],offset+1,marks) + '</a>';
      } else if (token[4]) {
        const tag = token[4] === '**' ? 'strong' : 'em';
        result += '<' + tag + '>' + inline(token[5],offset+token[4].length,marks) + '</' + tag + '>';
      } else if (isPolicy(current)) {
        result += '*';
      } else {
        result += '<span class="' + (token[0][0] === '[' ? 'redacted' : 'rule') + '">' +
          painted(token[0],offset,marks) + '</span>';
      }
      cursor = token.index + token[0].length;
    }
    return result + painted(text.slice(cursor),start+cursor,marks);
  }
  function blockHtml(side, i, start, marks) {
    const block = doc[side][i];
    const note = block.match(/^\[\^(\d+)\]:\s*/);
    const heading = block.match(/^(#{1,6})\s+/);
    const lines = block.split('\n');
    let text = '', cursor = start;
    if (heading) {
      const tag = heading[1].length < 3 ? 'h2' : 'h3';
      text = '<' + tag + '>' + inline(block.slice(heading[0].length),start+heading[0].length,marks) + '</' + tag + '>';
    } else if (note) {
      const n = note[1];
      const linked = doc[side].some(t => !t.startsWith('[^') && t.includes('[^' + n + ']'));
      const tag = linked ? 'button' : 'span';
      text = '<' + tag + ' class="note-num"' + (linked ? ' title="Back to reference" data-backref="' + n + '"' : '') +
        '>' + n + '</' + tag + '>' + inline(block.slice(note[0].length),start+note[0].length,marks);
    } else if (lines.length > 2 && lines[1].includes('| --- |')) {
      text = '<div class="table-scroll"><table>';
      lines.forEach((line,row) => {
        if (row !== 1) {
          const tag = row ? 'td' : 'th';
          text += '<tr>';
          let offset = line.startsWith('|') ? 1 : 0;
          for (const cell of line.replace(/^\||\|$/g, '').split('|')) {
            const money = /\$\s*[\d(]/.test(cell);
            text += '<' + tag + (money ? ' class="money"' : '') + '>' + inline(cell, cursor+offset, marks) + '</' + tag + '>';
            offset += cell.length+1;
          }
          text += '</tr>';
        }
        cursor += line.length+1;
      });
      text += '</table></div>';
    } else {
      let bullets = false;
      for (const line of lines) {
        const bullet = line.match(/^( *)- /);
        if (bullet) {
          if (!bullets) text += '<ul>';
          bullets = true;
          const prefix = bullet[0].length;
          text += (bullet[1] ? '<li class="subitem">' : '<li>') + inline(line.slice(prefix),cursor+prefix,marks) + '</li>';
        } else {
          if (bullets) text += '</ul>';
          else if (text) text += '<br>';
          bullets = false;
          text += inline(line,cursor,marks);
        }
        cursor += line.length+1;
      }
      if (bullets) text += '</ul>';
    }
    const page = doc.page[side][i];
    return '<div class="passage' + (note ? ' note' : '') + '" data-block="' + i + '"' +
      (page ? ' data-page="' + page + '"' : '') + (note ? ' data-note="' + note[1] + '"' : '') + '>' + text + '</div>';
  }
  function cell(row, side) {
    let cursor = 0;
    const marks = row.diff?.[side === 'b' ? 0 : 1];
    const inner = row[side].map(i => {
      const html = blockHtml(side,i,cursor,marks);
      cursor += doc[side][i].length + 2;
      return html;
    }).join('');
    const desc = side === 'a' ? 'After' : (current.new ? 'Before · Reconstructed' : 'Before');
    const moved = row.moved ? '<div class="move-caption">' + icon('jump',13) +
      (side === 'b' ? 'Previously inline' : 'At end of decision') + '</div>' : '';
    return '<div class="cell ' + side + (!inner ? ' absent' : !row.diff && !row.moved ? ' same' : '') +
      '" data-side="' + side + '" data-title="' + desc + '">' + (inner ? moved + inner : '—') + '</div>';
  }
  function renderColumns() {
    const beforeText = isPolicy(current) ? 'Notes inline' : current.new ? 'Reconstructed from PDF' : 'Previous extraction';
    $('columnHead').hidden = mode !== 'compare' && !pdfVisible;
    $('columnHead').classList.toggle('single',mode !== 'compare');
    const before = '<div class="col b"><span class="badge">' + icon('minus',14) +
      '</span>Before<span class="sub">' + beforeText + '</span></div>';
    const after = '<div class="col a"><span class="badge">' + icon('plus',14) +
      '</span>After<span class="sub">Current extraction</span></div>';
    $('columnHead').innerHTML = (mode === 'a' ? '' : before) + (mode === 'b' ? '' : after);
  }
  const changed = row => row.diff || row.moved;
  function renderReader() {
    pdfFocus = null;
    const compare = mode === 'compare';
    const only = compare && $('changesOnly').checked;
    renderColumns();
    $('changesToggle').hidden = $('changeNav').hidden = !compare;
    $$('[data-mode]').forEach(el => el.setAttribute('aria-pressed', el.dataset.mode === mode));
    let html = '';
    if (compare) {
      let notes = false;
      doc.rows.forEach((row,i) => {
        if (only && !changed(row)) return;
        if (!notes && row.note) {
          notes = true;
          html += '<div class="notes-title">Footnotes <small>Aligned by number for comparison</small></div>';
        }
        html += '<section class="comparison' + (row.diff ? ' changed' : '') + (row.moved ? ' moved' : '') +
          '" data-row="' + i + '">' + cell(row,'b') + cell(row,'a') + '</section>';
      });
      if (!html) html = '<div class="list-end">The decision text is unchanged.</div>';
    } else {
      if (mode === 'b' && current.new) {
        html += '<div class="rebuild">This decision was added in the refresh. The earlier converter was run on its original PDF.</div>';
      }
      html += '<div class="paper" data-side="' + mode + '">' +
        doc[mode].map((_, i) => blockHtml(mode,i,0,[])).join('') + '</div>';
    }
    html += '<div class="end-of-doc">' + (only ? 'End of changes' : 'End of decision') +
      ' <button data-action="start">Back to top ↑</button></div>';
    $('reader').innerHTML = html;
    $('reader').scrollTop = 0;
    changes = $$('#reader .comparison.changed, #reader .comparison.moved');
    changeIndex = -1;
    setChange(changes.length ? 0 : -1);
    $('quoteTools').hidden = true; selectedText = null; previousScroll = null;
    if (lastIssue) { lastIssue = null; renderIssue(); }
    renderHint(); matchPage();
  }
  function setChange(idx) {
    changes[changeIndex]?.classList.remove('current');
    changeIndex = idx;
    changes[idx]?.classList.add('current');
    const label = (idx+1) + ' / ' + changes.length;
    $('changeCount').innerHTML = label + '<span class="wide"> changes</span>';
    $('changeCount').setAttribute('aria-label', 'Change ' + label);
    $('prevChange').disabled = !changes.length || idx <= 0;
    $('nextChange').disabled = idx >= changes.length-1;
  }

  // Only mount the active file while the pane
  // is visible. A fragment-only change leaves some PDF plug-ins on the old page.
  function openPdfPage(page, force = false, passage = null) {
    if (!pdfVisible || !doc || !Number.isInteger(page) || page < 1 || page > current.pages) return;
    // FitH uses unscaled CSS pixels. Leave some context above the match and
    // avoid pushing the requested page off screen when the whole sheet fits.
    const [width,height] = doc.dims[page-1];
    const pane = $('pdfViewer');
    const visible = Math.max(0,pane.clientHeight-56) * width / Math.max(1,pane.clientWidth-22);
    const side = passage?.closest('[data-side]')?.dataset.side;
    let y = side && pageOf(passage) === page ? doc.y[side][passage.dataset.block] : 0;
    const scan = activeScan();
    if (!y && scan?.page === page && passage?.dataset.note === activeFlag) y = scan.crop[1]/2;
    const top = visible >= height ? 0 : Math.max(0, Math.min(y - visible * .22, height - visible * .88));
    const view = top > 10 ? 'FitH,' + Math.round(top * 4/3) : 'FitH';
    const src = pdfSource() + '#page=' + page + '&view=' + view + '&navpanes=0';
    const attribute = isReference(current) ? 'src' : 'data';
    if (!force && $('pdfFrame')?.getAttribute(attribute) === src) return;
    const frame = document.createElement(isReference(current) ? 'iframe' : 'object');
    frame.id = 'pdfFrame';
    frame.title = (isPolicy(current) ? 'HTML print copy of ' : 'Original PDF for ') + shortName(current);
    if (!isReference(current)) {
      frame.type = 'application/pdf';
      frame.innerHTML = '<div class="missing-pdf">' + icon('pdf',30) +
        '<h2>Open the original PDF</h2><p>Case PDFs are separate downloads. Open the USCIS copy or choose a saved file to compare here.</p>' +
        '<strong>' + esc(current.name) + '.pdf</strong>' +
        '<div class="row"><a class="btn blue" target="_blank" rel="noopener noreferrer" href="' +
        esc(current.url) + '#page=' + page + '">USCIS PDF ' + icon('external',14) + '</a>' +
        '<button class="btn outline" type="button">Choose PDF…</button></div>' +
        '<small>The file is verified on this device and stays in this tab.</small></div>';
      frame.querySelector('button').onclick = () => $('choosePdf').click();
      const owner = current;
      frame.onerror = () => {
        if (current !== owner || !frame.isConnected) return;
        $('pdf').href = owner.url;
        $('pdf').title = 'Open the official PDF at USCIS';
        $('pdf').setAttribute('aria-label',$('pdf').title);
      };
    }
    frame.setAttribute(attribute,src);
    pane.replaceChildren(frame);
  }
  async function choosePdf(file) {
    if (!file || !doc) return;
    const item = current;
    $('choosePdf').value = '';
    try {
      const hash = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
      if (item !== current || !doc) return;
      const digest = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2,'0')).join('');
      if (digest !== item.sha) return toast('This file does not match the decision and version in the archive.',5000);
      if (referenceFiles.has(item.id)) URL.revokeObjectURL(referenceFiles.get(item.id));
      referenceFiles.set(item.id,URL.createObjectURL(file));
      $('pdf').href = pdfSource();
      $('pdf').title = 'Open the verified PDF in a new tab';
      $('pdf').setAttribute('aria-label',$('pdf').title);
      openPdfPage(matchPage(),true,visiblePassage());
      toast('PDF verified. You can compare the original in this tab.');
    } catch {
      toast('Unable to verify this file. Use the official source link.',5000);
    }
  }
  function passageOf(el) {
    return el?.closest('[data-page]') || el?.querySelector('.a [data-page]') || el?.querySelector('[data-page]');
  }
  const pageOf = el => Number(passageOf(el)?.dataset.page) || null;
  function visiblePassage() {
    const viewport = $('reader').getBoundingClientRect();
    function visible(el) {
      const rect = el.getBoundingClientRect();
      return rect.bottom > viewport.top + 5 && rect.top < viewport.bottom;
    }
    if (pdfFocus?.isConnected && visible(pdfFocus)) return pdfFocus;
    pdfFocus = null;
    for (const el of $('reader').querySelectorAll('.passage[data-page]')) if (visible(el)) return el;
    return null;
  }
  function matchPage() {
    if (!pdfVisible || !doc) return;
    const page = pageOf(visiblePassage());
    $('matchPdf').disabled = !page;
    const label = page ? 'Match text · p. ' + page : 'Match text';
    if ($('matchLabel').textContent !== label) $('matchLabel').textContent = label;
    return page || 1;
  }
  function sizePanes(share) {
    const area = $('readingArea'), vertical = stacked.matches;
    const extent = vertical ? area.clientHeight : area.clientWidth;
    const min = Math.min(50,Math.max(25,Math.ceil((vertical ? 105 : 288)*100/(extent || 1))));
    const width = Math.round(Math.max(min,Math.min(100-min,share)));
    area.style.setProperty('--share', width + '%');
    const separator = $('divider');
    separator.setAttribute('aria-orientation',vertical ? 'horizontal' : 'vertical');
    separator.setAttribute('aria-valuemin',min);
    separator.setAttribute('aria-valuemax',100-min);
    separator.setAttribute('aria-valuenow',width);
    return width;
  }
  function layoutPdf() {
    $('togglePdf').setAttribute('aria-pressed', pdfVisible);
    $('pdfLabel').textContent = pdfVisible ? 'Hide PDF' : 'Show PDF';
    $('pdfPane').hidden = $('divider').hidden = !pdfVisible;
    $('quoteTools').hidden = true;
    if (pdfVisible) sizePanes(pdfShare);
    else $('pdfViewer').replaceChildren();
  }
  function togglePdf(show = !pdfVisible, page = null) {
    if (!doc) return;
    const anchor = visiblePassage();
    const atTop = $('reader').scrollTop < 5 && !pdfFocus;
    const offset = anchor ? (at(anchor) - $('reader').scrollTop) / anchor.offsetHeight : 0;
    pdfVisible = show;
    layoutPdf(); renderColumns();
    if (atTop) $('reader').scrollTop = 0;
    else if (anchor?.offsetHeight) $('reader').scrollTop = at(anchor) - offset * anchor.offsetHeight;
    const start = matchPage();
    const keepPosition = page || pdfFocus || $('reader').scrollTop;
    if (show) openPdfPage(page || start,true,keepPosition ? anchor : null);
    persistView();
  }
  function bindPdf() {
    const divider = $('divider'), area = $('readingArea');
    $('choosePdf').onchange = e => choosePdf(e.target.files[0]);
    $('togglePdf').onclick = () => togglePdf();
    $('matchPdf').onclick = () => openPdfPage(matchPage(),true,visiblePassage());
    $('locatePdf').onclick = () => {
      if (!selectedText) return;
      const {version, block} = selectedText;
      const side = version === 'after' ? 'a' : 'b';
      pdfFocus = document.querySelector('#reader [data-side="' + side + '"] [data-block="' + block + '"]');
      togglePdf(true,doc.page[side][block]);
    };
    divider.onpointerdown = e => {
      if (e.button !== 0) return;
      divider.setPointerCapture(e.pointerId);
      area.classList.add('resizing');
    };
    divider.onpointermove = e => {
      if (!divider.hasPointerCapture(e.pointerId)) return;
      const rect = area.getBoundingClientRect();
      const fraction = stacked.matches ? (e.clientY-rect.top)/rect.height : (e.clientX-rect.left)/rect.width;
      pdfShare = sizePanes(100*fraction);
    };
    divider.onlostpointercapture = () => {
      area.classList.remove('resizing');
      matchPage(); persistView();
    };
    divider.ondblclick = () => {
      pdfShare = sizePanes(50); matchPage(); persistView();
    };
    divider.onkeydown = e => {
      const delta = {ArrowLeft:-5,ArrowRight:5,ArrowUp:-5,ArrowDown:5}[e.key];
      if (!delta) return;
      e.preventDefault();
      pdfShare = sizePanes(Number(divider.getAttribute('aria-valuenow')) + delta);
      matchPage(); persistView();
    };
    new ResizeObserver(() => {
      if (doc && pdfVisible) { sizePanes(pdfShare); matchPage(); }
    }).observe(area);
  }
  function at(el) {
    return el.getBoundingClientRect().top - $('reader').getBoundingClientRect().top + $('reader').scrollTop;
  }
  function goToChanged(n) {
    if (mode !== 'compare' || !changes[n]) return;
    $('reader').scrollTop = at(changes[n]);
    setChange(n);
    pdfFocus = passageOf(changes[n]);
    if (pdfVisible) openPdfPage(matchPage(),false,pdfFocus);
  }
  function flash(el) {
    const target = el.closest('.comparison') || el.closest('.passage') || el;
    $$('#reader .target').forEach(n => n.classList.remove('target'));
    target.classList.add('target');
    $('reader').scrollTop = Math.max(0,at(el) - 40);
    const idx = changes.indexOf(target);
    if (idx >= 0) setChange(idx);
    pdfFocus = passageOf(el);
    if (pdfVisible) { matchPage(); openPdfPage(pageOf(el),true,pdfFocus); }
  }
  function switchMode(value) {
    if (!doc || value === mode) return;
    const anchor = visiblePassage();
    const focused = anchor && pdfFocus === anchor;
    const highlighted = focused && anchor.closest('.target');
    const previous = previousScroll, issue = lastIssue;
    const side = focused ? anchor.closest('[data-side]').dataset.side : mode === 'compare' ? value : mode;
    const top = $('reader').getBoundingClientRect().top;
    const first = focused ? anchor : $$('#reader [data-side="' + side + '"] .passage').find(t => t.getBoundingClientRect().bottom > top + 8);
    const index = Number(first?.dataset.block);
    const nearTop = $('reader').scrollTop < 10;
    const match = doc.rows.find(row => row[side].includes(index));
    mode = value;
    renderReader();
    if ((!nearTop || focused) && match) {
      const to = mode === 'compare' ? side : mode;
      const wanted = side === to ? index : match[to][0];
      const el = document.querySelector('#reader [data-side="' + to + '"] [data-block="' + wanted + '"]');
      if (el) {
        $('reader').scrollTop = Math.max(0,at(el) - (highlighted ? 40 : 0));
        if (focused) pdfFocus = el;
        if (highlighted) {
          (el.closest('.comparison') || el).classList.add('target');
          lastIssue = issue; previousScroll = previous;
          renderIssue();
        }
      }
    }
    matchPage(); persistView();
  }
  function revealBlock(side, selector, allowSwap = true) {
    let el = document.querySelector('#reader [data-side="' + side + '"] ' + selector);
    if (!el && mode === 'compare' && $('changesOnly').checked) {
      $('changesOnly').checked = false; renderReader(); persistView();
      el = document.querySelector('#reader [data-side="' + side + '"] ' + selector);
    }
    if (!el && allowSwap && mode === 'b') {
      switchMode('a');
      return revealBlock('a', selector, false);
    }
    if (el) flash(el);
    else toast('No matching passage in this version.');
    return el;
  }
  function activeScan() {
    return doc.scans.find(scan => scan.flags.includes(activeFlag));
  }
  function unassignedIndex() {
    const heading = doc.a.indexOf('## Notes');
    return doc.a.findIndex((text,i) => i > heading && text.startsWith('- '));
  }
  function noteBody() {
    if (activeFlag === 'date') return '';
    if (activeFlag === 'unassigned') return doc.a[unassignedIndex()]?.replace(/^- /,'') || '';
    return doc.a.find(p => p.startsWith('[^' + activeFlag + ']:'))?.replace(/^\[\^\d+\]:\s*/,'') || '';
  }
  function renderIssue() {
    const type = issueType(activeFlag);
    $('issue').hidden = !type;
    if (!type) { $('issue').innerHTML = ''; return; }
    const flag = activeFlag, scan = activeScan();
    const multi = current.flags.length > 1;
    let label = type === 'unassigned' ? 'Conflicting note number' :
      multi ? 'Unlinked notes' : 'Unlinked footnote ' + flag;
    const noteSwitch = multi ? current.flags.map(n =>
      '<button class="flag-number" data-issue="' + esc(n) + '" aria-pressed="' + (flag===n) + '">' +
      (n === 'date' ? 'Date' : n === 'unassigned' ? 'Conflict' : esc(n)) + '</button>').join('') : '';
    let subtitle = '', primary = '';
    if (type === 'date') {
      label = 'Date mismatch · Suggest a date';
      subtitle = [['filename','Filename',current.date],['printed','PDF',current.pdfDate]].map(([id,name,d]) =>
        '<button class="date-option" data-date="' + id + '" aria-pressed="' + (record().dateChoice === id) + '">' +
        name + ' · ' + date(d,true) + '</button>').join('');
    } else {
      const description = type === 'unassigned' ? 'The printed note number conflicts with the body reference.' : '“' + noteBody() + '”';
      subtitle = '<span class="issue-text" title="' + esc(description) + '">' + esc(description) + '</span>';
      primary = '<button class="jump" data-action="jump">' + (lastIssue ? 'Return' + icon('undo',15) :
        'Jump to note' + icon('jump',15)) + '</button>';
    }
    $('issue').innerHTML = '<span class="issue-symbol">' + icon(type === 'date' ? 'calendar' : 'alert',19) +
      '</span><div class="issue-body"><div class="issue-heading">' + esc(label) + noteSwitch + '</div>' +
      subtitle + '</div><div class="issue-actions">' + primary +
      '<button data-action="scan" class="scan" title="Check the original PDF excerpt on page ' + scan.page + '">' +
      icon('scan',16) + 'Scan<span class="wide"> · p. ' + scan.page + '</span></button></div>';
  }
  function jumpToIssue() {
    if (lastIssue) {
      const {mode:oldMode, only, top} = previousScroll;
      lastIssue = null; previousScroll = null;
      mode = oldMode; $('changesOnly').checked = only;
      renderIssue(); renderReader(); $('reader').scrollTop = top;
      if (pdfVisible) openPdfPage(matchPage(),true,top ? visiblePassage() : null);
      persistView();
      return;
    }
    const prev = {mode, only:$('changesOnly').checked, top:$('reader').scrollTop};
    const selector = activeFlag === 'unassigned' ?
      '[data-block="' + unassignedIndex() + '"]' : '[data-note="' + activeFlag + '"]';
    if (mode === 'b' && !doc.b.some(t=> t.startsWith('[^' + activeFlag + ']:'))) switchMode('a');
    const target = revealBlock(mode === 'b' ? 'b' : 'a', selector);
    if (target) {
      previousScroll = prev; lastIssue = activeFlag;
      renderIssue();
    }
  }
  function renderHint() {
    if (!current) return;
    const guide = issueType(activeFlag) === 'note' ?
      'Select text to quote it or suggest where note ' + activeFlag + ' belongs.' : 'Select text to quote it in your feedback.';
    $('helper').innerHTML = (storageOK ? icon('saved',14) + ' Choices save locally.' :
      'Export before closing.') + ' ' + guide +
      (record().verdict || hasFeedback(record()) ? '<button class="reset" data-action="reset">Reset review</button>' : '');
  }
  function resizeComment(expanded) {
    const input = $('comment');
    input.style.height = '37px';
    if (expanded) input.style.height = Math.min(135, Math.max(68,input.scrollHeight)) + 'px';
  }
  function renderFeedback() {
    const r = record();
    $$('[data-verdict]').forEach(b => b.setAttribute('aria-pressed',b.dataset.verdict === r.verdict));
    $('comment').value = r.comment;
    resizeComment(document.activeElement === $('comment'));
    $('attachmentBar').hidden = !r.quotes.length;
    $('attachmentBar').innerHTML = r.quotes.map((q,i) =>
      '<div class="attachment"><strong>' + esc(quoteLabel(q)) + '</strong>' +
      '<button class="clip" data-find="' + i + '" title="' + esc(q.text) + '">' + esc(q.text) + '</button>' +
      '<button data-remove="' + i + '" class="icon-btn" title="Remove quote" aria-label="Remove quote">' + icon('close',15) + '</button></div>').join('');
    renderHint();
  }
  function saveFeedback(fields) {
    update(current, fields); counts(); renderFeedback(); renderIssue(); renderList(true);
  }
  function setVerdict(value) {
    if (!doc) return;
    const choice = record().verdict === value ? '' : value;
    saveFeedback({verdict: choice});
    if (choice === 'fix') $('comment').focus();
  }
  function selectionChanged() {
    $('quoteTools').hidden = true;
    selectedText = null;
    const selection = getSelection();
    if (!doc || !selection.rangeCount || selection.isCollapsed) return;
    const range = selection.getRangeAt(0);
    const container = node => (node.nodeType === 1 ? node : node.parentElement)?.closest('[data-side]');
    const from = container(range.startContainer);
    if (!from || !$('reader').contains(from) || from.dataset.side !== container(range.endContainer)?.dataset.side) return;
    if (mode === 'compare' && from !== container(range.endContainer)) return;
    const text = selection.toString().trim();
    if (!text) return;
    const first = range.startContainer;
    const block = (first.nodeType === 1 ? first : first.parentElement)?.closest('[data-block]');
    selectedText = {text, version: from.dataset.side === 'a' ? 'after' : 'before', flag: activeFlag,
      block:block ? Number(block.dataset.block) : null, page:pageOf(block)};
    const bounds = range.getBoundingClientRect();
    const button = $('quoteTools');
    const canPlace = from.dataset.side === 'a' && issueType(activeFlag) === 'note' && block &&
      !block.closest('[data-note],.note') && !block.querySelector('h2,h3');
    $('placeNote').hidden = !canPlace;
    $('placeNote').textContent = 'Place note ' + activeFlag + ' after this';
    $('locatePdf').hidden = !selectedText.page;
    $('locatePdf').textContent = 'PDF p. ' + selectedText.page;
    $('locatePdf').title = 'Show the page where this passage begins';
    button.hidden = false;
    button.style.left = Math.min(innerWidth-button.offsetWidth-12,Math.max(10,bounds.left + (bounds.width-button.offsetWidth)/2)) + 'px';
    const y = bounds.top - button.offsetHeight - 6;
    button.style.top = Math.max(8, y > 75 ? y : Math.min(bounds.bottom+5,innerHeight-button.offsetHeight-12)) + 'px';
  }
  function attachQuote(place = false) {
    if (!selectedText) return;
    const q = {...selectedText, place};
    if (q.text.length > 3000 || record().quotes.length >= 100) {
      toast('Choose a shorter passage or remove an earlier quote.'); return;
    }
    const quotes = record().quotes.filter(p => !(place && p.place && p.flag === q.flag));
    if (!quotes.some(p=>p.text === q.text && p.version === q.version && p.flag === q.flag &&
        p.block === q.block && p.place === place)) quotes.push(q);
    saveFeedback({quotes});
    getSelection().removeAllRanges(); $('quoteTools').hidden = true;
    $('comment').focus();
  }

  function modal(title, html, type = '') {
    $('modalTitle').textContent = title;
    $('modalBody').innerHTML = html;
    $('modal').className = type;
    $('modal').setAttribute('aria-labelledby','modalTitle');
    if (!$('modal').open) $('modal').showModal();
    $('modal').scrollTop = 0;
  }
  function confirmAction(title, prompt, action, callback) {
    modal(title, '<p>' + esc(prompt) + '</p><div class="row"><button class="btn outline" id="cancel">Cancel</button>' +
      '<button class="btn blue" id="confirm">' + esc(action) + '</button></div>');
    $('cancel').onclick = () => $('modal').close();
    $('confirm').onclick = () => { $('modal').close(); callback(); };
  }
  function scanModal() {
    const scan = activeScan(), type = issueType(activeFlag);
    const caption = type === 'date' ? 'Printed date' : 'Footnote area';
    const summary = type === 'date' ? 'Filename · ' + date(current.date) + '    /    PDF · ' + date(current.pdfDate) :
      (type === 'note' ? 'Note ' + activeFlag + ' · ' : '') + noteBody();
    modal(caption + ' · Page ' + scan.page + ' of ' + current.pages,
      '<div class="scan-tools"><p>' + esc(shortName(current)) + '</p>' +
      '<div class="segments"><button id="excerpt" aria-pressed="true">Excerpt</button>' +
      '<button id="fullPage" aria-pressed="false">Full page</button></div></div>' +
      '<div class="scan-frame" id="scanFrame"><button id="scanView" type="button" title="Click to zoom" aria-label="Zoom scan" aria-pressed="false"><img id="image" src="data:image/png;base64,' + scan.image +
      '" alt="Original ' + caption.toLowerCase() + ' on page ' + scan.page + ' of ' + esc(current.name) +
      '"></button></div>' +
      '<h3>Current extraction</h3><div class="scan-summary">' + esc(summary) + '</div>' +
      '<div class="row"><a class="btn outline" href="' + esc(pdfSource()) + '#page=' + scan.page +
      '" target="_blank" rel="noopener">' + icon('pdf') + 'Open PDF ' + icon('external',14) + '</a>' +
      '<button class="btn outline" id="scanCompare">' + icon('split') + 'Compare with PDF</button>' +
      '<button class="btn blue" id="scanComment">' + icon('comment') + 'Add feedback</button></div>', 'source');
    const image = $('image'), view = $('scanView'), frame = $('scanFrame');
    function showPage(full) {
      $('fullPage').setAttribute('aria-pressed',full);
      $('excerpt').setAttribute('aria-pressed',!full);
      const [x,y,w,h] = full ? [0,0,image.naturalWidth,image.naturalHeight] : scan.crop;
      view.style.aspectRatio = w + '/' + h;
      view.classList.remove('zoom');
      view.setAttribute('aria-pressed','false');
      image.classList.remove('zoomed');
      image.style.width = image.naturalWidth * 100 / w + '%';
      image.style.left = -x * 100 / w + '%';
      image.style.top = -y * 100 / h + '%';
      frame.scrollTo(0, 0);
    }
    image.onload = () => { if (image.isConnected) showPage(false); };
    if (image.complete && image.naturalWidth) showPage(false);
    $('excerpt').onclick = () => showPage(false);
    $('fullPage').onclick = () => showPage(true);
    view.onclick = e => {
      const bounds = view.getBoundingClientRect();
      const x = e.detail ? (e.clientX - bounds.left)/bounds.width : .5;
      const y = e.detail ? (e.clientY - bounds.top)/bounds.height : .5;
      const zoom = view.classList.toggle('zoom');
      view.setAttribute('aria-pressed',zoom);
      image.classList.toggle('zoomed',zoom);
      frame.scrollTo(x * view.clientWidth - frame.clientWidth/2, y * view.clientHeight - frame.clientHeight/2);
    };
    $('scanComment').onclick = () => { $('modal').close(); $('comment').focus(); };
    $('scanCompare').onclick = () => {
      $('modal').close();
      if (type === 'date') {
        $('reader').scrollTop = 0;
      } else {
        lastIssue = null;
        jumpToIssue();
      }
      togglePdf(true,scan.page);
    };
  }
  function detailsModal() {
    const fields = [
      [isReference(current) ? 'Reference' : 'Decision', shortName(current)],
      ...(current.date ? [['Filename date', date(current.date)]] : []),
      ...(current.pdfDate ? [['Printed date',date(current.pdfDate)]] : []),
      ['Before',isPolicy(current) ? 'The same chapter with notes after each paragraph' :
        current.new ? 'Reconstructed using the earlier converter on the original PDF' : 'Archived Markdown before the refresh'],
      ...(isPolicy(current) ? [['PDF source','Local print of the USCIS HTML chapter']] : []),
      ['Local PDF', current.pdf], ['Current Markdown', current.id], ['Source SHA-256', current.sha]
    ];
    const details = fields.map(([label,value]) => '<div class="detail"><strong>' + label +
      '</strong>' + esc(value) + '</div>').join('');
    modal(isReference(current) ? 'Reference details' : 'Decision details', details + '<div class="row">' +
      (current.snapshot ? '<a class="btn outline" href="' + esc(libraryFile(current.snapshot)) +
        '" target="_blank" rel="noopener">Saved HTML ' + icon('external',14) + '</a>' : '') +
      '<a class="btn outline" href="' +
      esc(libraryFile(current.id)) + '" target="_blank" rel="noopener">Open Markdown ' + icon('external',14) +
      '</a><a class="btn outline" href="' + esc(current.url) +
      '" target="_blank" rel="noopener noreferrer">Official source ' + icon('external',14) + '</a></div>');
  }
  function showHelp() {
    const keys = [
      ['Previous / next decision', 'K J'], ['Previous / next change', '[ ]'], ['Show or hide PDF', 'P'], ['Select or deselect', 'S'],
      ['Prefer before / after', '1 2'], ['Needs work', '3'], ['Add feedback', 'F'], ['Search list', '/'],
      ['Next while typing', 'Ctrl+Enter'], ['Close', 'Esc']
    ];
    modal('Using the EB-2 NIW Case Library',
      '<p>Use the checkboxes to build a shortlist. Choose a preferred extraction or mark a case for more work. Click your choice again to clear it.</p>' +
      '<h3>Compare and read</h3><p>Pink marks the previous text and green marks the current text. Footnotes are paired by number here. The Before and After tabs preserve each version’s original order. Catalog metadata is hidden.</p>' +
      '<p>Show PDF displays the original file beside any view. Drag the divider to resize it. Match text opens the starting page of the focused or top visible passage. You can also select a passage and choose its PDF page. Scrolling is independent.</p>' +
      '<p>References includes the original Dhanasar PDF and a print copy of the USCIS Policy Manual chapter. Use the section and footnote menus to check the corresponding pages. For policy, Before shows the same chapter with notes inline.</p>' +
      '<p>Case PDFs use the local pdfs folder. If a PDF is missing, open the USCIS link or choose a local file. Its SHA-256 hash must match the recorded source. The two references and flagged scans are built in.</p>' +
      '<p>For newly added decisions, Before was recreated using the earlier converter. The Scan button shows the printed area in question.</p>' +
      '<h3>Give feedback</h3><p>Select text to attach a quote. In After, select the words a missing note should follow and choose the placement option. A placement is a suggestion for review. Choosing a date or version, or marking Needs work, counts as reviewed.</p>' +
      '<p>Reviews save in this browser for this file. Export JSON for a backup or to share. The PDFs and Markdown are never changed.</p>' +
      '<hr><h3>Keyboard shortcuts</h3>' +
      keys.map(([name,key])=>'<div class="keyrow">' + name + '<span>' + key.split(' ').map(k=>'<kbd>' + k + '</kbd>').join('') + '</span></div>').join(''));
  }
  function exportRows(selectedOnly) {
    const rows = [];
    for (const c of cases) {
      const r = records.get(c.id);
      if (!r || (selectedOnly && !r.selected)) continue;
      rows.push({
        id: c.id, case: c.name, sha: c.sha, source: c.pdf, originalUrl: c.url,
        before: isPolicy(c) ? 'inline notes' : c.new ? 'reconstructed' : 'archived', filenameDate:c.date, printedDateIfDifferent:c.pdfDate,
        issue:flagsText(c), selected:r.selected, verdict:r.verdict, dateChoice:r.dateChoice,
        suggestedDate:r.dateChoice === 'printed' ? c.pdfDate : r.dateChoice === 'filename' ? c.date : '',
        comment:r.comment, quotes:r.quotes, updated:r.updated
      });
    }
    return rows;
  }
  const quoteLabel = q => (q.place ? 'Note ' + q.flag + ' follows' : (q.version === 'after' ? 'After' : 'Before') +
    (q.flag ? ' · ' + (q.flag === 'date' ? 'date' : q.flag === 'unassigned' ? 'note conflict' : 'note ' + q.flag) : '')) +
    (q.page ? ' · PDF p. ' + q.page : '');
  function csv(rows) {
    const cols = Object.keys(rows[0]);
    function field(value) {
      let text = String(value ?? '');
      // Avoid spreadsheet formula interpretation in exported free text.
      if (/^[\s]*[=+\-@]/.test(text)) text = "'" + text;
      return '"' + text.replace(/"/g,'""') + '"';
    }
    return '\ufeff' + [cols, ...rows.map(r => cols.map(col => col === 'quotes' ?
      r.quotes.map(q => quoteLabel(q) + ' — ' + q.text).join('\n') : r[col]))]
      .map(row => row.map(field).join(',')).join('\r\n') + '\r\n';
  }
  function copyText(rows) {
    return rows.map(r => [
      r.id + (r.selected ? ' · Selected' : ''),
      VERDICTS[r.verdict], r.issue, r.suggestedDate && 'Use date ' + r.suggestedDate,
      ...r.quotes.map(q => quoteLabel(q) + ' — “' + q.text + '”'), r.comment
    ].filter(Boolean).join('\n')).join('\n\n');
  }
  function download(data, type, extension) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([data], {type}));
    link.download = 'aao-review-' + new Date().toISOString().slice(0,10) + '.' + extension;
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
  }
  function exportDialog(finished = false) {
    const all = records.size, chosen = [...records.values()].filter(r => r.selected).length;
    const pick = chosen > 0 && scope === 'selected';
    modal(finished ? 'End of this list' : 'Export feedback',
      (finished ? '<p>You have reviewed ' + list.filter(c => reviewed(record(c))).length +
        ' of ' + number(list.length) + ' decisions in the current list.</p>' : '') +
      '<p>Save your choices, notes and quotes. Share a file or paste the summary into chat.</p>' +
      '<label class="radio"><input type="radio" name="which" value="all" ' + (pick ? '' : 'checked') +
      '> All feedback and selections (' + number(all) + ')</label>' +
      '<label class="radio"><input type="radio" name="which" value="selected" ' + (pick ? 'checked ' : '') +
      (chosen ? '' : 'disabled') + '> Selected decisions only (' + number(chosen) + ')</label>' +
      '<button class="btn blue wide-btn" id="jsonOut">' + icon('export') + 'Download JSON</button>' +
      '<button class="btn outline wide-btn" id="copyOut">' + icon('copy') + 'Copy for chat</button>' +
      '<button class="btn outline wide-btn" id="csvOut">' + icon('export') + 'Download CSV</button>' +
      '<div id="exportStatus" class="dialog-status" role="status"></div><hr>' +
      '<p>Progress is local to this browser and file. Use JSON to continue on another device.</p>' +
      '<div class="row"><button class="inline" id="loadJSON">' + icon('file') + 'Import JSON</button></div>' +
      '<input hidden type="file" id="fileInput" accept=".json,application/json">');
    const rows = () => exportRows(document.querySelector('input[name=which]:checked').value === 'selected');
    for (const id of ['jsonOut','csvOut','copyOut']) $(id).disabled = !all;
    if (!all) $('exportStatus').textContent = 'Select a decision or add feedback to enable export.';
    $('jsonOut').onclick = () => {
      const obj = {format:VERSION, baseline:catalog.baseline, exported:new Date().toISOString(), records:rows()};
      download(JSON.stringify(obj,null,2)+'\n','application/json','json');
      $('exportStatus').textContent = 'JSON prepared for ' + unit(obj.records.length,'decision') + '.';
    };
    $('csvOut').onclick = () => {
      const records = rows();
      download(csv(records),'text/csv;charset=utf-8','csv');
      $('exportStatus').textContent = 'CSV prepared for ' + unit(records.length,'decision') + '.';
    };
    $('copyOut').onclick = async () => {
      const value = copyText(rows());
      try {
        await navigator.clipboard.writeText(value);
        if ($('exportStatus')) $('exportStatus').textContent = 'Copied. Paste the feedback into chat.';
      } catch {
        if (!$('exportStatus')) return;
        $('exportStatus').innerHTML = 'Select and copy this text.<textarea readonly id="copyManual"></textarea>';
        $('copyManual').value = value; $('copyManual').select();
      }
    };
    $('loadJSON').onclick = () => $('fileInput').click();
    $('fileInput').onchange = e => loadFile(e.target.files[0]);
  }
  async function loadFile(file) {
    if (!file) return;
    try {
      if (file.size > 24*1024*1024) throw new Error('This file exceeds 24 MB.');
      const value = JSON.parse(await file.text());
      if (value.format !== VERSION || !Array.isArray(value.records)) throw new Error('Choose a JSON feedback file from this reader or AAO Review.');
      const imported = new Map();
      let conflicts = 0;
      for (const row of value.records) {
        const c = lookup.get(row?.id), parsed = c && parseRecord(c,row);
        if (!parsed || !hasData(parsed) || imported.has(c.id)) throw new Error('Invalid or mismatched case data. No changes were made.');
        if (records.has(c.id)) conflicts++;
        imported.set(c.id,parsed);
      }
      if (!imported.size) throw new Error('No reviews found in this file.');
      if (!$('fileInput')) return;
      confirmAction('Import feedback', unit(imported.size,'decision') + ' will be added. ' +
        (conflicts ? unit(conflicts,'existing review') + ' will be replaced. ' : '') +
        'Other decisions will stay unchanged.', 'Import', () => {
          for (const [id,r] of imported) update(lookup.get(id),r);
          refresh();
          if (doc) { renderFeedback(); renderIssue(); }
          toast('Imported ' + unit(imported.size,'decision') + '.');
        });
    } catch (err) {
      if ($('exportStatus')) {
        $('exportStatus').textContent = err instanceof SyntaxError ? 'Could not read that JSON file.' : err.message;
        $('exportStatus').classList.add('warning'); $('fileInput').value = '';
      }
    }
  }

  function toggleSelection(c) {
    update(c,{selected:!record(c).selected});
    if (scope === 'selected') refresh(current?.id, true);
    else { counts(); renderList(true); }
  }
  function configureSelection(collection, selected) {
    const changed = collection.filter(c => record(c).selected !== selected);
    const run = () => {
      for (const c of changed) update(c,{selected});
      refresh(current?.id,true);
      toast((selected ? 'Selected ' : 'Deselected ') + unit(changed.length,'decision') + '.');
    };
    if (changed.length > 1) {
      counts();
      confirmAction((selected ? 'Select ' : 'Deselect ') + unit(changed.length,'decision') + '?',
        'Review choices and comments will stay unchanged.', selected ? 'Select all' : 'Deselect',run);
    } else run();
  }
  function textSize(delta) {
    const scrolling = $('reader');
    const pos = scrolling.scrollTop/Math.max(1,scrolling.scrollHeight);
    fontSize = Math.max(14, Math.min(24, fontSize + delta));
    document.documentElement.style.setProperty('--text-size',fontSize+'px');
    $('smaller').disabled = fontSize <= 14;
    $('larger').disabled = fontSize >= 24;
    scrolling.scrollTop = pos * scrolling.scrollHeight;
    persistView();
  }

  function bind() {
    bindPdf();
    $('toc').onclick = e => goToSection(e.target.closest('[data-section]')?.dataset.section);
    $('jumpSection').onchange = e => { goToSection(e.target.value); e.target.value = ''; };
    $('jumpNote').onchange = e => {
      const n = e.target.value;
      if (!n) return;
      if (mode !== 'a') switchMode('a');
      revealBlock('a','[data-note="' + n + '"]');
      e.target.value = '';
    };
    $$('[data-scope]').forEach(btn => btn.onclick = () => setScope(btn.dataset.scope));
    $$('[data-mode]').forEach(btn => btn.onclick = () => switchMode(btn.dataset.mode));
    $$('[data-verdict]').forEach(btn => btn.onclick = () => setVerdict(btn.dataset.verdict));
    $('help').onclick = showHelp;
    $('export').onclick = () => exportDialog();
    $('closeModal').onclick = () => $('modal').close();
    $('modal').addEventListener('click', e => {
      const rect = $('modal').getBoundingClientRect();
      if (e.target === $('modal') && (e.clientX < rect.left || e.clientX > rect.right ||
          e.clientY < rect.top || e.clientY > rect.bottom)) $('modal').close();
    });
    $('closeList').onclick = $('scrim').onclick = () => showList(false);
    $('showList').onclick = () => showList(small.matches || $('app').classList.contains('narrow'));
    small.addEventListener('change', () => {
      $('app').classList.remove('narrow','mobile-open'); $('scrim').hidden = true;
    });
    let scrolling = false;
    $('list').addEventListener('scroll',() => {
      if (!scrolling) {
        scrolling = true;
        requestAnimationFrame(() => { renderList(); scrolling = false; });
      }
    });
    $('search').oninput = () => refresh();
    $('search').onkeydown = e => {
      if (e.key === 'Enter' && list.length) {
        openCase(0); $('search').blur(); if (small.matches) showList(false);
      }
    };
    $('filter').onchange = $('status').onchange = () => refresh();
    $('sort').onclick = () => { newest = !newest; refresh(null); };
    $('selectAll').onchange = () => configureSelection([...list], $('selectAll').checked);
    $('clearSelection').onclick = () => configureSelection(cases.filter(c => records.get(c.id)?.selected),false);
    $('seeSelection').onclick = () => setScope('selected');
    $('list').onclick = e => {
      const item = e.target.closest('[data-index]');
      if (!item) return;
      const c = cases[+item.dataset.index];
      if (e.target.matches('input')) toggleSelection(c);
      else {
        if (c !== current) openCase(list.indexOf(c));
        if (small.matches) showList(false);
      }
    };
    $('previous').onclick = () => moveCase(-1);
    $('forward').onclick = () => moveCase(1);
    $('next').onclick = () => position === list.length-1 ? exportDialog(true) : moveCase(1);
    $('details').onclick = detailsModal;
    $('selectCurrent').onclick = () => toggleSelection(current);
    $('issue').onclick = e => {
      const button = e.target.closest('button');
      if (!button) return;
      const {issue,action,date} = button.dataset;
      if (issue) {
        activeFlag = issue; previousScroll = lastIssue = null;
        renderIssue(); renderHint(); persistView();
        if (activeFlag !== 'date') jumpToIssue();
        else $('top').click();
      } else if (action === 'jump') jumpToIssue();
      else if (action === 'scan') scanModal();
      else if (date) saveFeedback({dateChoice:record().dateChoice === date ? '' : date});
    };
    $('changesOnly').onchange = () => {
      const first = changes[changeIndex];
      const row = first?.dataset.row;
      const offset = first ? at(first) - $('reader').scrollTop : 0;
      const nearTop = $('reader').scrollTop < 10;
      renderReader();
      const target = row && document.querySelector('[data-row="' + row + '"]');
      if (target && !nearTop) $('reader').scrollTop = Math.max(0,at(target)-Math.max(0,offset));
      persistView();
    };
    $('top').onclick = () => {
      pdfFocus = null;
      $('reader').scrollTop = 0; setChange(changes.length ? 0 : -1);
      if (pdfVisible) openPdfPage(1,true);
    };
    $('prevChange').onclick = () => goToChanged(changeIndex-1);
    $('nextChange').onclick = () => goToChanged(changeIndex+1);
    $('smaller').onclick = () => textSize(-1);
    $('larger').onclick = () => textSize(1);
    $('reader').onclick = e => {
      const target = e.target.closest('button');
      if (!target || !doc) return;
      const side = target.closest('[data-side]')?.dataset.side;
      if (target.dataset.ref) revealBlock(side,'[data-note="' + target.dataset.ref + '"]');
      else if (target.dataset.backref) revealBlock(side,'[data-ref="' + target.dataset.backref + '"]');
      else if (target.dataset.action === 'start') $('top').click();
    };
    let scrollUpdate = false;
    $('reader').addEventListener('scroll',() => {
      $('quoteTools').hidden = true;
      if (scrollUpdate || (!changes.length && !pdfVisible)) return;
      scrollUpdate = true;
      requestAnimationFrame(() => {
        scrollUpdate = false;
        matchPage();
        if (!changes.length || !doc) return;
        const view = $('reader');
        const y = view.scrollTop;
        // Keep button navigation deterministic when several short changes
        // fit on screen together at the very end of the decision.
        if (y && y + view.clientHeight >= view.scrollHeight - 2 &&
            changes[changeIndex] && at(changes[changeIndex]) >= y-2) return;
        let idx = 0;
        for (let i=1; i<changes.length && at(changes[i]) <= y+5; i++) idx=i;
        if (idx !== changeIndex) setChange(idx);
      });
    });
    $('comment').oninput = e => {
      update(current, {comment:e.target.value});
      resizeComment(true); renderHint(); renderList(true);
    };
    $('comment').onfocus = () => resizeComment(true);
    $('comment').onblur = () => resizeComment(false);
    $('attachmentBar').onclick = e => {
      const button = e.target.closest('[data-remove]');
      if (button) saveFeedback({quotes: record().quotes.filter((_,i) => i !== Number(button.dataset.remove))});
      const find = e.target.closest('[data-find]');
      if (find) {
        const q = record().quotes[+find.dataset.find];
        const side = q.version === 'after' ? 'a' : 'b';
        let block = q.block;
        // Recover a reviewed passage if a corrected note split moved its block.
        const norm = s => s.replace(/\s+/g, ' ').trim().toLowerCase();
        const quote = norm(q.text);
        if (quote && (!doc[side][block] || !norm(doc[side][block]).includes(quote))) {
          const matches = doc[side].map((t,i) => norm(t).includes(quote) ? i : -1).filter(i => i >= 0);
          if (matches.length === 1) block = matches[0];
        }
        if (block === null || !doc[side][block]) return toast('This quote has no saved position.');
        if (mode !== 'compare' && mode !== side) switchMode(side);
        revealBlock(side, '[data-block="' + block + '"]');
      }
    };
    $('helper').onclick = e => {
      if (!e.target.closest('[data-action=reset]')) return;
      confirmAction('Reset review?', 'Remove the choice, feedback and quotes for ' + shortName(current) +
        '? Your shortlist stays unchanged.', 'Reset review', () => {
          saveFeedback({verdict:'', comment:'', quotes:[], dateChoice:''});
          refresh(current.id,true);
        });
    };
    document.addEventListener('selectionchange',selectionChanged);
    $('quoteTools').onmousedown = e => e.preventDefault();
    $('quote').onclick = () => attachQuote();
    $('placeNote').onclick = () => attachQuote(true);

    window.addEventListener('keydown',e => {
      if ($('modal').open || e.altKey) return;
      if (e.key==='Escape') {
        if (small.matches) showList(false);
        document.activeElement.blur(); $('quoteTools').hidden = true;
        return;
      }
      if (e.target === $('comment') && (e.ctrlKey || e.metaKey) && e.key==='Enter') {
        e.preventDefault(); $('comment').blur(); $('next').click(); return;
      }
      if (e.metaKey || e.ctrlKey || e.target.closest('textarea,input,select,[contenteditable]')) return;
      if (e.key==='/') { e.preventDefault(); showList(true); $('search').focus(); return; }
      if (e.key==='?') { showHelp(); return; }
      if (!doc) return;
      const shortcuts = {
        j:()=>moveCase(1), k:()=>moveCase(-1), '[':()=>$('prevChange').click(), ']':()=>$('nextChange').click(),
        s:()=>toggleSelection(current), f:()=>$('comment').focus(), p:()=>togglePdf(),
        '1':()=>setVerdict('before'), '2':()=>setVerdict('after'), '3':()=>setVerdict('fix')
      };
      const key = e.key.toLowerCase();
      if (Object.hasOwn(shortcuts,key) && !e.repeat) { e.preventDefault(); shortcuts[key](); }
    });
    window.addEventListener('storage',e => {
      if (!e.key?.startsWith(PREFIX)) return;
      const c = lookup.get(e.key.slice(PREFIX.length));
      if (!c) return;
      const data = e.newValue && parseRecord(c,JSON.parse(e.newValue));
      if (data) records.set(c.id,data); else records.delete(c.id);
      if (current === c && doc && document.activeElement !== $('comment')) {
        renderFeedback(); renderIssue();
      }
      counts(); renderList(true);
    });
    window.addEventListener('resize',() => { renderList(true); $('quoteTools').hidden = true; });
  }

  async function start() {
    if (!window.DecompressionStream) throw new Error('Use a current Chrome, Edge, Firefox or Safari browser to open the offline reviewer.');
    catalog = await decode('catalog');
    cases = catalog.cases;
    const names = new Set(), repeated = new Set();
    for (const c of cases) {
      if (names.has(c.name)) repeated.add(c.name);
      names.add(c.name);
    }
    cases.forEach((c,i) => {
      c.index = i;
      c.folder = c.id.split('/').at(-2);
      c.duplicate = repeated.has(c.name);
      // Preserve selections and JSON backups from the old directory layout.
      if (!isPolicy(c)) c.previousId = isReference(c) ?
        'markdown/01_precedent_dhanasar/Matter_of_Dhanasar_26_IN_Dec_884_AAO_2016.md' :
        c.id.replace('markdown/cases/', 'markdown/03_aao_nonprecedent_b5/');
      c.search = [c.name, c.id, c.previousId, c.date, c.pdfDate, c.date && date(c.date), c.date && date(c.date,true), c.ref, c.intro,
        flagsText(c), c.new ? 'new' : ''].join(' ').toLocaleLowerCase();
      lookup.set(c.id,c);
      if (c.previousId) lookup.set(c.previousId,c);
    });
    loadLocal();
    $('totalAll').textContent = number(cases.filter(c=>!isPolicy(c)).length);
    $('totalRefs').textContent = number(cases.filter(isReference).length);
    $('totalReview').textContent = number(cases.filter(c=>c.flags.length).length);
    const view = savedView;
    if (['a','b','compare'].includes(view.caseReading?.mode)) {
      caseReading = {mode:view.caseReading.mode, pdfVisible:view.caseReading.pdfVisible === true};
    }
    if (lookup.has(view.id)) view.id = lookup.get(view.id).id;
    const reference = location.hash === '#policy' ? cases.find(isPolicy) :
      location.hash === '#dhanasar' ? cases.find(c=>c.kind === 'precedent_dhanasar') : null;
    if (reference) {
      if (view.scope !== 'references' && ['a','b','compare'].includes(view.mode))
        caseReading = {mode:view.mode,pdfVisible:view.pdfVisible === true};
      Object.assign(view, {id:reference.id,scope:'references',pdfVisible:true,mode:'a',filter:'',status:'',query:''});
    }
    if (['all','selected','review','references'].includes(view.scope)) scope = view.scope;
    if (['a','b','compare'].includes(view.mode)) mode = view.mode;
    pdfVisible = view.pdfVisible === true || location.hash === '#with-pdf';
    if (reference || location.hash === '#with-pdf') history.replaceState(null,'',location.pathname + location.search);
    if (Number.isFinite(view.pdfShare)) pdfShare = Math.max(25,Math.min(75,view.pdfShare));
    filters();
    if (view.filter) $('filter').value = view.filter;
    if (view.status) $('status').value = view.status;
    $('search').value = view.query || '';
    $('changesOnly').checked = view.only !== false;
    newest = view.newest !== false;
    fontSize = Number(view.fontSize) || 17;
    textSize(0);
    savedView = view;
    bind();
    refresh(view.id);
  }
  start().catch(err => placeholder('Could not load the collection', err.message));
})();
