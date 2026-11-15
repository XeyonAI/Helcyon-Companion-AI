/* Shared desktop/mobile review surface. No model-authored HTML or action code. */
(function (win) {
  'use strict';
  if (!win.document || win.HwuiConversationManagement) return;
  const revisions = new Map();
  // This identifier separates presence leases, not approvals/authentication.
  // randomUUID is unavailable on some otherwise supported HTTP LAN pages.
  const tabId = win.crypto && typeof win.crypto.randomUUID === 'function' ? win.crypto.randomUUID() :
    'tab-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);
  let activeConversation = null;
  const nativeFetch = win.fetch.bind(win);
  const style = document.createElement('style');
  style.textContent = `
    .hwui-management-overlay{position:fixed;inset:0;z-index:20000;background:rgba(0,0,0,.65);display:flex;align-items:center;justify-content:center;padding:12px;box-sizing:border-box}
    .hwui-management-panel{background:var(--surface,#202124);color:var(--text,#eee);border:1px solid var(--border,#666);border-radius:12px;padding:20px;width:960px;max-width:100%;max-height:92vh;max-height:92dvh;overflow:auto;box-sizing:border-box;font:14px/1.5 system-ui,sans-serif}
    .hwui-management-panel p{margin:8px 0}.hwui-management-panel pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.5 system-ui,sans-serif;margin:8px 0;max-height:40vh;overflow:auto}
    .hwui-management-toolbar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:12px 0}
    .hwui-management-toolbar>strong{margin-right:auto}.hwui-management-panel button,.hwui-management-panel select,.hwui-management-panel input:not([type=checkbox]),.hwui-management-panel textarea{font:inherit;color:inherit;background:var(--surface2,#303134);border:1px solid var(--border,#777);border-radius:6px;padding:8px;box-sizing:border-box}
    .hwui-management-panel button{cursor:pointer}.hwui-management-panel button:disabled{opacity:.5;cursor:default}.hwui-management-panel input[type=checkbox]{width:18px;height:18px;vertical-align:middle;margin-right:6px}
    .hwui-management-item{padding:14px 0;border-top:1px solid var(--border,#666)}.hwui-management-item strong{overflow-wrap:anywhere}.hwui-management-message{margin:12px 0;padding:10px;border-left:2px solid var(--border,#777)}
    .hwui-management-panel textarea{width:100%;min-height:100px}.hwui-management-panel details{margin:12px 0}.hwui-management-panel summary{cursor:pointer}.hwui-management-panel [hidden]{display:none!important}
    @media(max-width:600px){.hwui-management-overlay{padding:4px}.hwui-management-panel{padding:12px;max-height:97dvh}.hwui-management-toolbar>*{max-width:100%}}
  `;
  document.head.appendChild(style);
  let dialog = null;
  const autoAssessed = new Set();
  function presence() {
    if (!activeConversation) return;
    const current = activeConversation;
    api('presence', {filename: current.filename}, current.project).catch(() => {});
  }
  win.setInterval(presence, 30000);
  function project() { return win.HwuiChatCore.currentProject() || ''; }
  function key(name, scope = project()) { return scope + '\n' + name; }
  function withRevision(body) {
    const name = body.filename || body.current_chat_filename;
    return name ? Object.assign({}, body, {management_revision: revisions.get(key(name)) || '0'}) : body;
  }
  function node(tag, text, parent) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (parent) parent.appendChild(el);
    return el;
  }
  function button(label, parent, action) {
    const el = node('button', label, parent); el.type = 'button';
    el.onclick = async () => {
      el.disabled = true;
      try { await action(); } catch (error) { win.alert(error.message); }
      finally { el.disabled = false; }
    };
    return el;
  }
  async function api(path, body, scope) {
    const options = {headers: {'X-HWUI-Project': encodeURIComponent(scope || '')}};
    if (body) Object.assign(options, {method: 'POST', body: JSON.stringify(body),
      headers: Object.assign(options.headers, {'Content-Type': 'application/json'})});
    const response = await win.fetch('/chats/manage/' + path, options);
    const result = await response.json();
    if (!response.ok || result.error) throw new Error(result.error || 'Conversation operation failed.');
    return result;
  }
  function close() { if (dialog) dialog.remove(); dialog = null; }
  async function showReview(id, requestedProject) {
    const scope = requestedProject === undefined ? project() : requestedProject;
    const review = await api('review/' + encodeURIComponent(id), null, scope);
    close();
    const overlay = node('div'); overlay.className = 'hwui-management-overlay';
    const panel = node('section', undefined, overlay); panel.className = 'hwui-management-panel';
    panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-modal', 'true');
    panel.setAttribute('aria-label', 'Conversation review');
    const top = node('div', undefined, panel); top.className = 'hwui-management-toolbar';
    node('strong', 'Conversation review', top);
    button('Close', top, close);
    node('p', 'Project: ' + (review.project || 'Global chats') + '. Nothing has been changed.', panel);
    node('p', 'Search permission: ' + (review.scope === 'character' ? review.character + ' only' : 'All characters in this project') + '.', panel);
    node('p', 'Pinned and active conversations are protected. Open another chat or unpin, then search again to manage them. Other protection indicators are reasons to inspect carefully.', panel);
    const filters = node('details', undefined, panel);
    node('summary', 'Search plan and title provenance', filters);
    node('pre', JSON.stringify(review.plan, (key, value) => ['before', 'after'].includes(key) && typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value.split('-').reverse().join('/') : value, 2), filters);
    node('p', 'Dates filter last modification, in UTC. Legacy titles have unknown provenance; a placeholder-looking name does not prove who chose it.', filters);
    for (const warning of review.warnings) node('p', warning, panel);
    const status = node('p', review.total + ' matches. Full-text assessments are explicit and limited to ten selected chats per request.', panel);
    const selected = new Set();
    const toolbar = node('div', undefined, panel); toolbar.className = 'hwui-management-toolbar';
    const action = node('select', undefined, toolbar);
    for (const [value, label] of [['delete', 'Remove to recovery'], ['rename', 'Rename'], ['move', 'Move'],
      ['remove_messages', 'Remove selected messages'], ['edit_message', 'Edit one message']]) {
      const option = node('option', label, action); option.value = value;
    }
    if (review.plan.action !== 'find' && review.plan.action !== 'restore') action.value = review.plan.action;
    const title = node('input', undefined, toolbar); title.placeholder = 'New title';
    title.setAttribute('aria-label', 'New conversation title'); title.value = review.plan.new_title || '';
    const destination = node('select', undefined, toolbar); destination.setAttribute('aria-label', 'Destination project');
    const globalOption = node('option', 'Global chats', destination); globalOption.value = '';
    const projectsResponse = await win.fetch('/projects/list', {headers: {'X-HWUI-Project': encodeURIComponent(scope || '')}});
    if (projectsResponse.ok) {
      const projects = await projectsResponse.json();
      for (const p of projects.projects || []) { const option = node('option', p.display_name || p.name, destination); option.value = p.name; }
    }
    destination.value = review.plan.target_project || '';
    const updateFields = () => { title.hidden = action.value !== 'rename'; destination.hidden = action.value !== 'move'; };
    action.onchange = updateFields; updateFields();
    const messageSelection = new Map();
    const messageVersions = new Map();
    const replacements = new Map();
    button('Assess full transcripts', toolbar, async () => {
      if (!selected.size || selected.size > 10) throw new Error('Select one to ten conversations.');
      status.textContent = 'Reviewing the complete text of selected conversations. This may take several model calls. Nothing is being deleted.';
      await api('assess', {review_id: id, ids: Array.from(selected)}, scope);
      await showReview(id, scope);
    });
    const list = node('div', undefined, panel);
    let page = 0;
    function draw() {
      list.replaceChildren();
      const items = review.items.slice(page * 10, (page + 1) * 10);
      for (const item of items) {
        const row = node('article', undefined, list); row.className = 'hwui-management-item';
        const label = node('label', undefined, row);
        const check = node('input', undefined, label); check.type = 'checkbox';
        check.checked = selected.has(item.chat_id);
        // Protected rows may be assessed/read but cannot be actioned server-side.
        check.onchange = () => check.checked ? selected.add(item.chat_id) : selected.delete(item.chat_id);
        node('strong', ' ' + item.title, label);
        node('p', (item.project || 'Global') + ' · ' + (item.character || 'Unknown character') + ' · ' + item.message_count + ' messages · ' +
          new Date(item.modified * 1000).toLocaleString('en-GB', {timeZone: 'UTC'}) + ' · title: ' + item.title_source +
          (item.placeholder_like ? ' (placeholder-looking)' : ''), row);
        node('p', item.protections.length ? 'Protection indicators: ' + item.protections.join('; ') : 'No protection indicators recorded.', row);
        node('p', item.assessment + ': ' + item.reason, row);
        const detail = node('div', undefined, row);
        button('Read / select messages', row, async () => {
          detail.replaceChildren();
          const data = await api('messages', {review_id: id, chat_id: item.chat_id}, scope);
          node('p', data.editable ? 'Choose exact messages for removal, or one message for editing. Message changes preserve a recovery copy.' :
            'Read only: this legacy conversation has no verified message identities.', detail);
          const chosen = new Set(); messageSelection.set(item.chat_id, chosen);
          messageVersions.set(item.chat_id, data.messages);
          data.messages.forEach(message => {
            const entry = node('div', undefined, detail); entry.className = 'hwui-management-message';
            if (data.editable) {
              const pick = node('input', undefined, entry); pick.type = 'checkbox';
              pick.setAttribute('aria-label', 'Select ' + message.role + ' message');
              pick.onchange = () => pick.checked ? chosen.add(message.message_id) : chosen.delete(message.message_id);
            }
            node('strong', message.role || 'Message', entry);
            if (review.plan.message_find && (message.content || '').includes(review.plan.message_find)) {
              node('p', 'Matches the requested message text. Select explicitly to include it.', entry);
            }
            node('pre', message.content || '', entry);
          });
          const replacement = node('textarea', undefined, detail); replacement.rows = 5;
          replacement.placeholder = 'Exact replacement text for one selected message';
          replacement.setAttribute('aria-label', 'Exact replacement message');
          replacement.value = review.plan.replacement || '';
          replacements.set(item.chat_id, replacement);
        });
      }
    }
    draw();
    const pages = node('div', undefined, panel); pages.className = 'hwui-management-toolbar';
    const pageText = node('span', undefined, pages);
    function pageLabel() { pageText.textContent = 'Page ' + (page + 1) + ' / ' + Math.max(1, Math.ceil(review.items.length / 10)); }
    button('Previous', pages, () => { if (page > 0) { page--; draw(); pageLabel(); } });
    button('Next', pages, () => { if ((page + 1) * 10 < review.items.length) { page++; draw(); pageLabel(); } });
    pageLabel();
    const confirmation = node('div', undefined, panel);
    async function prepare(body) {
      confirmation.replaceChildren();
      const prepared = await api('prepare', Object.assign({review_id: id}, body), scope);
      node('strong', 'Confirm ' + prepared.action + ' for exactly ' + prepared.count + ' selected item(s)', confirmation);
      for (const name of prepared.titles) node('p', name, confirmation);
      if (prepared.recovery_id) node('p', 'Recovery bundle: ' + prepared.recovery_id, confirmation);
      node('pre', JSON.stringify(prepared.args, null, 2), confirmation);
      if (body.message_ids) {
        const originals = messageVersions.get(body.ids[0]) || [];
        for (const message of originals.filter(m => body.message_ids.includes(m.message_id))) {
          node('strong', 'Original ' + message.role + ' message (' + message.message_id + ')', confirmation);
          node('pre', message.content, confirmation);
        }
      }
      node('p', 'This approval applies only to the exact versions reviewed above. Changed conversations will be rejected. Memories and summaries remain unchanged.', confirmation);
      button('Confirm this exact action', confirmation, async () => {
        const result = await api('execute', {token: prepared.token, confirmed: true}, scope);
        confirmation.replaceChildren();
        node('p', result.ok ? 'Completed.' : 'Stopped after an operation failed.', confirmation);
        node('pre', JSON.stringify(result.results, null, 2), confirmation);
        if (result.not_run) node('p', result.not_run + ' operations were not run.', confirmation);
        // Do not reload/autosave open chats. Other clients are protected by the
        // server revision/tombstone guard, including pagehide beacons.
        win.dispatchEvent(new CustomEvent('hwui-conversations-managed', {detail: result}));
        if (project() === scope) {
          if (typeof win.loadChats === 'function') await win.loadChats();
          if (typeof win.loadChatList === 'function') await win.loadChatList();
        }
        toolbar.querySelectorAll('button,select,input').forEach(el => { el.disabled = true; });
        node('p', 'Close this panel and search again before another action. Restores are available by asking to recover conversations.', confirmation);
      });
      confirmation.scrollIntoView({block: 'nearest'});
    }
    button('Review selected action', toolbar, async () => {
      const ids = Array.from(selected);
      const body = {ids, action: action.value, new_title: title.value, target_project: destination.value};
      if (action.value === 'remove_messages' || action.value === 'edit_message') {
        body.message_ids = Array.from(messageSelection.get(ids[0]) || []);
        body.replacement = (replacements.get(ids[0]) || {}).value;
      }
      await prepare(body);
    });
    const recovery = node('details', undefined, panel);
    node('summary', 'Recover removed conversations / earlier message versions', recovery);
    for (const bundle of review.recovery) {
      const row = node('p', bundle.filename + ' · ' + bundle.kind + ' · ' + new Date(bundle.created * 1000).toLocaleString('en-GB', {timeZone: 'UTC'}) + ' ', recovery);
      button('Review restore', row, () => prepare({action: 'restore', ids: [bundle.id]}));
    }
    if (!review.recovery.length) node('p', 'No recovery bundles in this project.', recovery);
    document.body.appendChild(overlay); dialog = overlay;
    top.querySelector('button').focus();
    overlay.addEventListener('keydown', event => {
      if (event.key === 'Escape') close();
      if (event.key === 'Tab') {
        const controls = Array.from(panel.querySelectorAll('button,input,select,textarea,summary')).filter(el => !el.disabled && !el.hidden && el.getClientRects().length);
        if (event.shiftKey && document.activeElement === controls[0]) { event.preventDefault(); controls[controls.length - 1].focus(); }
        else if (!event.shiftKey && document.activeElement === controls[controls.length - 1]) { event.preventDefault(); controls[0].focus(); }
      }
    });
    if (review.plan.subjective && !autoAssessed.has(id)) {
      autoAssessed.add(id);
      const candidates = review.items.filter(item => !item.active && !item.pinned && item.assessment === 'not_assessed').slice(0, 3);
      if (candidates.length) {
        status.textContent = 'Reviewing the complete transcripts of the first ' + candidates.length + ' unprotected matches. Other matches remain unassessed until selected for assessment.';
        api('assess', {review_id: id, ids: candidates.map(item => item.chat_id)}, scope)
          .then(() => { if (dialog === overlay) return showReview(id, scope); })
          .catch(error => { if (dialog === overlay) status.textContent = 'Full-text assessment did not complete: ' + error.message + ' No disposability conclusion was accepted for unfinished reviews.'; });
      }
    }
  }
  win.fetch = async function (input, init) {
    let url;
    try { url = new URL(typeof input === 'string' ? input : input.url, win.location.href); }
    catch (_) { return nativeFetch(input, init); }
    if (url.origin !== win.location.origin) return nativeFetch(input, init);
    const tabHeaders = new Headers(init && init.headers || (typeof input !== 'string' && input.headers) || undefined);
    tabHeaders.set('X-HWUI-Conversation-Tab', tabId);
    init = Object.assign({}, init, {headers: tabHeaders});
    let body = {};
    try { body = JSON.parse(init && init.body || '{}'); } catch (_) { /* not a JSON request */ }
    const scope = (init && new Headers(init.headers).get('X-HWUI-Project'));
    const boundProject = scope !== null && scope !== undefined ? decodeURIComponent(scope) : project();
    const filename = body.filename || body.current_chat_filename;
    if (filename && ['/chat', '/chats/save', '/chats/update', '/save_chat'].includes(url.pathname)) {
      const headers = new Headers(init && init.headers);
      headers.set('X-HWUI-Chat-Revision', revisions.get(key(filename, boundProject)) || '0');
      init = Object.assign({}, init, {headers});
    }
    const response = await nativeFetch(input, init);
    const opened = url.pathname.startsWith('/chats/open/') ? decodeURIComponent(url.pathname.slice('/chats/open/'.length)) : filename;
    const value = response.headers.get('X-HWUI-Chat-Revision');
    if (response.ok && opened && value !== null) revisions.set(key(opened, boundProject), value);
    if (response.ok && url.pathname.startsWith('/chats/open/')) {
      activeConversation = {filename: opened, project: boundProject};
      presence();
    }
    if (response.ok && url.pathname === '/chats/new') {
      response.clone().json().then(data => {
        activeConversation = {filename: data.filename, project: boundProject}; presence();
      }).catch(() => {});
    }
    const id = response.headers.get('X-HWUI-Conversation-Review');
    if (id) {
      win.setTimeout(() => {
        let entry = document.getElementById('hwui-advanced-review');
        if (!entry) { entry = document.createElement('button'); entry.id = 'hwui-advanced-review'; entry.type = 'button'; entry.textContent = 'Detailed conversation review'; document.body.appendChild(entry); }
        entry.onclick = () => showReview(id, boundProject).catch(error => win.alert(error.message));
        if (response.headers.get('X-HWUI-Conversation-Advanced') === 'open') entry.click();
      }, 0);
    }
    return response;
  };
  win.HwuiConversationManagement = {showReview, withRevision, close};
})(window);
