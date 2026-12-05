/* Chat proposes changes; only explicit approval adds them to the editor draft. */
(() => {
  const panel = $("assistantPanel"), conversation = $("assistantConversation");
  const conversations = new Map();
  let pending = false;
  let reviewing = false;
  const element = (tag, text, className) => {
    const node = document.createElement(tag); if (text !== undefined) node.textContent = text;
    if (className) node.className = className; return node;
  };
  const pageChat = path => {
    if (!conversations.has(path)) conversations.set(path,{history:[],groups:[]});
    return conversations.get(path);
  };
  const status = text => { $("assistantChatStatus").textContent = text; };
  const currentDraft = async () => {
    if (!state.page) throw new Error("Open a page first.");
    if (state.inspectorChanged && !await stageInspectorChange()) throw new Error("Apply or correct the current edit first.");
    await state.draftQueue;
    return state.drafts.get(state.page.path) || await request(`/api/page?path=${encodeURIComponent(state.page.path)}`);
  };
  async function accept(group, change) {
    if (reviewing) throw new Error('Wait for the current review action.');
    reviewing = true;
    try { return await acceptOne(group,change); } finally { reviewing = false; }
  }
  async function acceptOne(group, change) {
    if (change.decision !== 'pending') return;
    if (state.saveInProgress) throw new Error('Wait for the current save or build.');
    if (state.page?.path !== group.path) throw new Error(`Open ${group.path} before applying this change.`);
    const draft = await currentDraft();
    if (draft.markdown !== group.expected) throw new Error('The page changed after this proposal. Ask the assistant to generate a fresh proposal.');
    const parts = draft.markdown.split(change.before);
    if (parts.length !== 2) throw new Error('The original text no longer matches uniquely. Request a fresh proposal.');
    const markdown = parts[0] + change.after + parts[1];
    await stageVisualChange({kind:'page',index:0,value:markdown},draft.markdown);
    group.expected = markdown; change.decision = 'accepted';
    selectElement({kind:'page',index:0});
    render(); status('Accepted into draft. Use Save to write it or Undo to revert it; Rebuild refreshes the preview.');
  }
  function diff(change) {
    const details = element('details',undefined,'assistant-diff'); details.open = true;
    details.append(element('summary','Before / after'));
    const columns = element('div',undefined,'assistant-diff-columns');
    for (const [label,source,className] of [['Before',change.before,'removed'],['After',change.after,'added']]) {
      const box = element('section',undefined,className); box.append(element('strong',label),element('pre',source || '(deleted)')); columns.append(box);
    }
    details.append(columns); return details;
  }
  function render() {
    conversation.replaceChildren();
    const chat = state.page && pageChat(state.page.path);
    if (!chat?.groups.length) conversation.append(element('p','Ask a question or describe an edit. You can review each proposed change before accepting it.','field-help'));
    for (const group of chat?.groups || []) {
      conversation.append(element('p',group.prompt,'assistant-user'),element('p',group.message,'assistant-answer'));
      for (const change of group.changes) {
        const card = element('article',undefined,'assistant-change'); card.dataset.decision = change.decision;
        card.append(element('p',change.reason),diff(change));
        const actions = element('div',undefined,'assistant-change-actions');
        if (change.decision === 'pending') {
          const yes = element('button','Accept change'), no = element('button','Decline');
          yes.type = no.type = 'button'; yes.className = 'button primary'; no.className = 'button';
          yes.onclick = () => { yes.disabled = no.disabled = true; void accept(group,change).catch(error => { status(error.message); yes.disabled = no.disabled = false; }); };
          no.onclick = () => { change.decision = 'declined'; render(); status('Change declined. Your page was not changed.'); };
          actions.append(yes,no);
        } else actions.append(element('span',change.decision === 'accepted' ? 'Accepted into draft (Undo remains available)' : 'Declined'));
        card.append(actions); conversation.append(card);
      }
    }
  }
  $("assistantButton").onclick = async () => {
    panel.classList.toggle('hidden'); $("assistantButton").setAttribute('aria-expanded',String(!panel.classList.contains('hidden')));
    if (panel.classList.contains('hidden')) return;
    render();
    try { const result = await request('/api/assistant/status'); $("assistantProvider").textContent = result.connected ? `${result.name} · ${result.model}` : 'Sign in through Connection settings to enable chat'; }
    catch (error) { status(error.message); }
  };
  $("closeAssistant").onclick = () => { panel.classList.add('hidden'); $("assistantButton").setAttribute('aria-expanded','false'); };
  $("assistantSettings").onclick = () => window.parent.postMessage({type:'pytexmd-open-settings'},'*');
  $("assistantChatForm").onsubmit = event => {
    event.preventDefault(); if (pending) return;
    const prompt = $("assistantPrompt").value.trim(); if (!prompt) return;
    pending = true; $("assistantSend").disabled = true; status('Preparing page context…');
    void (async () => {
      const draft = await currentDraft(), path = state.page.path, chat = pageChat(path);
      status('Waiting for assistant…');
      const result = await post('/api/assistant/propose',{path,markdown:draft.markdown,prompt,history:chat.history});
      const group = {path,expected:draft.markdown,prompt,message:result.message,changes:result.changes.map(change => ({...change,decision:'pending'}))};
      chat.groups.push(group); chat.history.push({role:'user',content:prompt},{role:'assistant',content:result.message});
      chat.history = chat.history.slice(-12); if (chat.groups.length > 20) chat.groups.shift();
      $("assistantPrompt").value = ''; render();
      status(group.changes.length ? 'Review the before/after changes below. Nothing has been applied.' : 'Assistant replied. No changes proposed.');
    })().catch(error => status(error.message)).finally(() => { pending = false; $("assistantSend").disabled = false; });
  };
  // Keep the conversation scoped to the page visible in the editor.
  const titleObserver = new MutationObserver(() => { if (!panel.classList.contains('hidden')) render(); });
  titleObserver.observe($("pageTitle"),{childList:true,characterData:true,subtree:true});
  if (!window.PYTEXMD_API_BASE) $("assistantButton").hidden = true;
})();
