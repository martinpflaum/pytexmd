// Windows-only end-to-end smoke test of the actual release WebView2 application.
import { spawn } from "node:child_process";
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import assert from "node:assert/strict";

if (process.platform !== "win32") throw new Error("This test requires Windows WebView2.");
const executable = path.resolve(process.argv[2]);
const root = mkdtempSync(path.join(tmpdir(), "pytexmd-desktop-smoke-"));
const project = path.join(root, "project");
mkdirSync(path.join(project, "source"), { recursive: true });
mkdirSync(path.join(project, "build", "html"), { recursive: true });
writeFileSync(path.join(project, "source", "conf.py"), "extensions=['myst_parser']\n");
writeFileSync(path.join(project, "source", "index.md"), "# Desktop smoke\n\nAn editable paragraph.\n\n```{math}\nx^2\n```\n");
writeFileSync(path.join(project, "build", "html", "index.html"), "<!doctype html><html><body><aside class='sidebar-drawer'>Website navigation</aside><main role='main'><h1>Desktop smoke</h1><p>An editable paragraph.</p><div class='math'>x²</div></main></body></html>");
mkdirSync(path.join(root, "settings"));
writeFileSync(path.join(root, "settings", "settings.json"), JSON.stringify({ recent: [project], tool_directories: [] }));
const port = 19327;
const child = spawn(executable, [], { windowsHide: true, env: {
  ...process.env, PYTEXMD_APP_DATA: path.join(root, "settings"),
  WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${port}`,
} });
let diagnostics = "";
child.stderr.on("data", data => { diagnostics += data; });
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
let socket;
try {
  let target;
  for (let attempt = 0; attempt < 100; attempt++) {
    if (child.exitCode !== null) throw new Error("Desktop exited: " + diagnostics);
    try {
      const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      target = targets.find(item => item.type === "page" && !item.url.startsWith("devtools:"));
      if (target) break;
    } catch { /* WebView2 is still starting. */ }
    await delay(300);
  }
  if (!target) throw new Error("WebView2 debugging endpoint did not start. " + diagnostics);
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  let sequence = 0;
  const waiting = new Map();
  const browserErrors = [];
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(String(data));
    if (message.method === "Log.entryAdded" || message.method === "Runtime.exceptionThrown") browserErrors.push(message.params);
    if (message.id && waiting.has(message.id)) {
      const { resolve, reject, timer } = waiting.get(message.id); clearTimeout(timer); waiting.delete(message.id);
      if (message.error) reject(new Error(JSON.stringify(message.error))); else resolve(message.result);
    }
  };
  const call = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
    const id = ++sequence;
    const timer = setTimeout(() => { waiting.delete(id); reject(new Error(`CDP timeout: ${method}`)); }, 30_000);
    waiting.set(id, { resolve, reject, timer });
    socket.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  });
  const evaluate = async (expression, sessionId) => {
    const response = await call("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, sessionId);
    if (response.exceptionDetails) throw new Error(JSON.stringify(response.exceptionDetails));
    return response.result.value;
  };
  await call("Log.enable");
  await call("Runtime.enable");
  await call("Page.enable");
  for (let attempt = 0; attempt < 100; attempt++) {
    if (await evaluate("document.querySelector('#connection')?.textContent.includes('connected')")) break;
    await delay(200);
  }
  assert.equal(await evaluate("document.querySelector('#connection').textContent"), "● Python connected");
  assert.equal(await evaluate("document.querySelector('#convertButton').disabled"), false);
  assert.equal(await evaluate("document.querySelectorAll('#recent button').length"), 1);
  await evaluate("document.querySelector('#recent button').click()");
  let editorUrl;
  for (let attempt = 0; attempt < 100; attempt++) {
    editorUrl = await evaluate("document.querySelector('#editorFrame').getAttribute('src')");
    if (editorUrl) break;
    await delay(200);
  }
  assert.ok(editorUrl, "The recent-project button did not load the editor");
  assert.equal(await evaluate("document.querySelector('#editorView').hidden"), false);
  const editorHtml = await (await fetch(editorUrl)).text();
  assert.match(editorHtml, /PYTEXMD_API_BASE/);
  assert.match(editorHtml, /editor\.js/);
  // The loopback editor is an out-of-process iframe; inspect its own CDP target.
  const targets = await call("Target.getTargets");
  const editorTarget = targets.targetInfos.find(item => item.type === "iframe" && item.url === editorUrl);
  assert.ok(editorTarget, "The editor iframe did not navigate");
  const { sessionId } = await call("Target.attachToTarget", { targetId: editorTarget.targetId, flatten: true });
  await call("Runtime.enable", {}, sessionId);
  let previewReady = false;
  for (let attempt = 0; attempt < 100; attempt++) {
    previewReady = await evaluate("Boolean(document.querySelector('#preview')?.contentDocument?.body?.textContent.includes('An editable paragraph.'))", sessionId);
    if (previewReady) break;
    await delay(200);
  }
  assert.ok(previewReady, "The visual preview iframe did not load: " + JSON.stringify({ browserErrors }));
  const check = await evaluate(`(async () => {
    const doc = document.querySelector('#preview').contentDocument;
    if (!doc.querySelector('.pytexmd-document')) throw new Error('Document appearance did not initialize');
    if (doc.defaultView.getComputedStyle(doc.querySelector('.sidebar-drawer')).display !== 'none') throw new Error('Website sidebar still visible');
    document.querySelector('#previewTheme').value = 'dark'; updatePreviewAppearance();
    await new Promise(resolve => setTimeout(resolve, 50));
    if (doc.body.dataset.theme !== 'dark') throw new Error('Theme control failed');
    document.querySelector('#toggleInspector').click();
    if (!document.body.classList.contains('inspector-hidden')) throw new Error('Inspector toggle failed');
    document.querySelector('#toggleInspector').click();
    selectElement({kind:'paragraph',index:0});
    await stageVisualChange({kind:'paragraph',index:0,value:'Changed paragraph.'});
    document.dispatchEvent(new KeyboardEvent('keydown',{key:'z',ctrlKey:true,bubbles:true}));
    await new Promise(resolve => setTimeout(resolve, 100));
    if (state.drafts.get(state.page.path)?.markdown.includes('Changed paragraph.')) throw new Error('Ctrl+Z failed');
    document.dispatchEvent(new KeyboardEvent('keydown',{key:'y',ctrlKey:true,bubbles:true}));
    await new Promise(resolve => setTimeout(resolve, 100));
    if (!state.drafts.get(state.page.path)?.markdown.includes('Changed paragraph.')) throw new Error('Ctrl+Y failed');
    await travelHistory(false);
    const paragraph = doc.querySelector('p');
    paragraph.textContent = 'Typed in preview.';
    paragraph.dispatchEvent(new Event('input',{bubbles:true}));
    await new Promise(resolve => setTimeout(resolve, 150));
    await state.draftQueue;
    doc.defaultView.dispatchEvent(new doc.defaultView.KeyboardEvent('keydown',{key:'z',ctrlKey:true,bubbles:true}));
    await new Promise(resolve => setTimeout(resolve, 150));
    if (paragraph.textContent !== 'An editable paragraph.') throw new Error('Preview Ctrl+Z did not restore rendered content: '+JSON.stringify({text:paragraph.textContent,undo:state.undoStack,redo:state.redoStack,status:document.querySelector('#status').textContent}));
    doc.defaultView.dispatchEvent(new doc.defaultView.KeyboardEvent('keydown',{key:'y',ctrlKey:true,bubbles:true}));
    await new Promise(resolve => setTimeout(resolve, 150));
    if (paragraph.textContent !== 'Typed in preview.') throw new Error('Preview Ctrl+Y did not restore rendered content');
    return true;
  })()`, sessionId);
  assert.equal(check, true);
  await call('Page.bringToFront');
  const nativeText = await evaluate(`(() => {
    window.focus();
    selectElement({kind:'paragraph',index:0});
    const field = document.querySelector('#generalValue');
    field.focus(); field.setSelectionRange(field.value.length,field.value.length);
    const before = field.value;
    return {before,active:document.activeElement.id,rect:field.getBoundingClientRect().toJSON(),disabled:field.disabled};
  })()`, sessionId);
  const outer = await evaluate("document.querySelector('#editorFrame').getBoundingClientRect().toJSON()");
  const point = {x:outer.x+nativeText.rect.x+40,y:outer.y+nativeText.rect.y+30,button:'left',clickCount:1};
  await call('Input.dispatchMouseEvent',{type:'mousePressed',...point});
  await call('Input.dispatchMouseEvent',{type:'mouseReleased',...point});
  await call('Input.insertText',{text:' Native edit'});
  nativeText.after = await evaluate("document.querySelector('#generalValue').value",sessionId);
  assert.notEqual(nativeText.before, nativeText.after,JSON.stringify(nativeText));
  for (const [key, expected] of [['z',nativeText.before],['y',nativeText.after]]) {
    await call('Input.dispatchKeyEvent', {type:'keyDown',key,code:'Key'+key.toUpperCase(),modifiers:2,windowsVirtualKeyCode:key.toUpperCase().charCodeAt(0)});
    await call('Input.dispatchKeyEvent', {type:'keyUp',key,code:'Key'+key.toUpperCase(),modifiers:2,windowsVirtualKeyCode:key.toUpperCase().charCodeAt(0)});
    assert.equal(await evaluate("document.querySelector('#generalValue').value",sessionId),expected,`Native Ctrl+${key} failed`);
  }
  assert.equal(await evaluate(`(async () => {
    await stageInspectorChange();
    const doc = document.querySelector('#preview').contentDocument;
    const visible = kind => [...doc.querySelectorAll('[data-pytexmd-kind="'+kind+'"]')].filter(node => node.dataset.pytexmdDeleted !== 'true').length;
    selectElement({kind:'equation',index:0});
    document.querySelector('#deleteElementButton').click();
    await new Promise(resolve => setTimeout(resolve,200)); await state.draftQueue;
    if (visible('equation') !== 0 || state.drafts.get(state.page.path).markdown.includes('x^2')) throw new Error('Delete equation did not update draft and preview: '+JSON.stringify({visible:visible('equation'),markdown:state.drafts.get(state.page.path)?.markdown,selection:state.selection,toast:document.querySelector('#toast').textContent}));
    await travelHistory(false); await new Promise(resolve => setTimeout(resolve,50));
    if (visible('equation') !== 1) throw new Error('Undo delete did not restore equation');
    selectElement({kind:'paragraph',index:0});
    document.querySelector('#duplicateElementButton').click();
    await new Promise(resolve => setTimeout(resolve,200)); await state.draftQueue;
    if (visible('paragraph') !== 2) throw new Error('Duplicate did not update preview');
    selectElement({kind:'paragraph',index:0}); await transformElement(true);
    await new Promise(resolve => setTimeout(resolve,50));
    if (visible('paragraph') !== 1) throw new Error('Delete first paragraph failed');
    selectElement({kind:'paragraph',index:0}); await transformElement(true);
    await new Promise(resolve => setTimeout(resolve,50));
    if (visible('paragraph') !== 0) throw new Error('Delete reindexed paragraph failed');
    await travelHistory(false); await new Promise(resolve => setTimeout(resolve,50));
    if (visible('paragraph') !== 1) throw new Error('Undo paragraph deletion failed');
    document.querySelector('#deleteBuildButton').click();
    await new Promise(resolve => setTimeout(resolve,50));
    if (!document.querySelector('#confirmDialog').open) throw new Error('Delete Build confirmation unavailable');
    document.querySelector('#confirmDialog button[value="cancel"]').click();
    showLog('\\x1b[31mSingle build log\\x1b[0m');
    if (document.querySelector('#buildLog').classList.contains('visible')) throw new Error('Duplicate inner build log visible');
    return true;
  })()`, sessionId),true);
  await delay(50);
  assert.equal(await evaluate("document.querySelector('#log').textContent"),'Single build log');
  assert.equal(await evaluate(`(async () => {
    const originalPost = post;
    let turns = 0;
    post = async (url,body) => url === '/api/assistant/propose' ? {
      message:'<img src=x onerror=alert(1)> Suggested changes',
      changes: ++turns === 1 ? [
        {id:'heading',before:'# Desktop smoke',after:'# Reviewed desktop',reason:'Clearer title'},
        {id:'math',before:'x^2',after:'x^3',reason:'Requested equation edit'}
      ] : [{id:'heading2',before:'# Desktop smoke',after:'# Another title',reason:'Title'}]
    } : originalPost(url,body);
    try {
      document.querySelector('#assistantButton').click();
      await new Promise(resolve => setTimeout(resolve,100));
      const before = state.drafts.get(state.page.path).markdown;
      document.querySelector('#assistantPrompt').value = 'Suggest improvements';
      document.querySelector('#assistantChatForm').requestSubmit();
      await new Promise(resolve => setTimeout(resolve,150));
      if (state.drafts.get(state.page.path).markdown !== before) throw new Error('Proposal changed source before approval');
      if (document.querySelector('#assistantConversation img')) throw new Error('Assistant text was rendered as HTML');
      const cards = document.querySelectorAll('.assistant-change');
      if (cards.length !== 2 || !cards[0].querySelector('.removed') || !cards[0].querySelector('.added')) throw new Error('Before/after previews missing');
      cards[0].querySelectorAll('button')[1].click();
      if (state.drafts.get(state.page.path).markdown !== before) throw new Error('Decline changed source');
      document.querySelector('.assistant-change[data-decision="pending"] button').click();
      await new Promise(resolve => setTimeout(resolve,150)); await state.draftQueue;
      const accepted = state.drafts.get(state.page.path).markdown;
      if (!accepted.includes('x^3') || accepted.includes('Reviewed desktop')) throw new Error('Accept did not apply only the approved edit');
      await travelHistory(false);
      if (state.drafts.get(state.page.path).markdown !== before) throw new Error('Accepted edit was not undoable');
      document.querySelector('#assistantPrompt').value = 'Another suggestion';
      document.querySelector('#assistantChatForm').requestSubmit();
      await new Promise(resolve => setTimeout(resolve,150));
      await stageVisualChange({kind:'page',index:0,value:before+'\\nManual edit.\\n'});
      document.querySelector('.assistant-change[data-decision="pending"] button').click();
      await new Promise(resolve => setTimeout(resolve,100));
      if (!document.querySelector('#assistantChatStatus').textContent.includes('page changed')) throw new Error('Stale proposal was not rejected');
      if (!state.drafts.get(state.page.path).markdown.includes('Manual edit.')) throw new Error('Stale proposal overwrote manual work');
      document.querySelector('#closeAssistant').click();
      return true;
    } finally { post = originalPost; }
  })()`, sessionId),true);
  assert.match(readFileSync(path.join(project,'source','index.md'),'utf8'),/x\^2/);
  assert.doesNotMatch(readFileSync(path.join(project,'source','index.md'),'utf8'),/x\^3|Manual edit/);
  if (process.argv[3]) {
    await evaluate("document.querySelector('#previewTheme').value='light';updatePreviewAppearance()",sessionId);
    await delay(100);
    const screenshot = await call('Page.captureScreenshot',{format:'png'});
    writeFileSync(path.resolve(process.argv[3]),Buffer.from(screenshot.data,'base64'));
  }
  await call("Runtime.evaluate", { expression: "setTimeout(() => window.__TAURI_INTERNALS__.invoke('quit_app', {}), 50)" });
  if (child.exitCode === null) await new Promise(resolve => {
    const timer = setTimeout(resolve, 10_000);
    child.once("exit", () => { clearTimeout(timer); resolve(); });
  });
  if (child.exitCode === null) throw new Error("Desktop did not shut down cleanly");
  console.log("Windows desktop launch, preview appearance, draft and preview Ctrl+Z/Ctrl+Y, project open and shutdown passed.");
} finally {
  socket?.close();
  if (child.exitCode === null) {
    const kill = spawn("taskkill", ["/PID", String(child.pid), "/T", "/F"], { windowsHide: true, stdio: "ignore" });
    await new Promise(resolve => kill.once("exit", resolve));
  }
  rmSync(root, { recursive: true, force: true });
}
