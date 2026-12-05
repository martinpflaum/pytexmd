(() => {
  const root = document.querySelector(
    '.article-container article,main article,[role="main"]',
  );
  if (!root) return;
  root.classList.add('pytexmd-document');
  const appearance = document.createElement('style');
  appearance.textContent = `
    html { color-scheme:light; --color-background-primary:#fff; --color-background-secondary:#f4f6fa; --color-foreground-primary:#243247; --color-foreground-secondary:#526179; --color-brand-primary:#176b59; }
    body { background:#edf1f6!important; color:#243247!important; }
    body[data-theme="dark"] { color-scheme:dark; --color-background-primary:#202630; --color-background-secondary:#29313d; --color-foreground-primary:#e5eaf2; --color-foreground-secondary:#b6c1d1; background:#171d26!important; color:#e5eaf2!important; }
    .sidebar-drawer,.sidebar-container,.toc-drawer,.mobile-header,.related-pages,.back-to-top,.article-container>header,.article-container>footer,body>footer { display:none!important; }
    .main,.main-content,.content,.article-container { width:100%!important; max-width:none!important; margin:0!important; padding:0!important; }
    .page { display:block!important; min-width:0!important; }
    .pytexmd-document { box-sizing:border-box; width:calc(100% - 32px)!important; max-width:900px!important; margin:24px auto!important; padding:40px 48px!important; background:var(--color-background-primary)!important; color:var(--color-foreground-primary)!important; border:1px solid #8090a226; border-radius:12px; box-shadow:0 6px 24px #172b4d08; font-size:17px!important; line-height:1.75!important; }
    h1 { font-size:2em!important; line-height:1.25!important; margin-top:0!important; letter-spacing:-.025em; }
    h2 { font-size:1.5em!important; line-height:1.35!important; }
    .admonition { border-radius:8px; overflow:hidden; margin:22px 0!important; box-shadow:none!important; }
    .admonition p { line-height:1.7; }
    img,svg { max-width:100%; } .math { overflow-x:auto; }
    [contenteditable=true]:focus { background:#176b5909; border-radius:3px; }
    [data-pytexmd-deleted="true"] { display:none!important; }
    @media(max-width:700px) { .pytexmd-document { margin:12px auto!important; padding:24px!important; } }
  `;
  document.head.append(appearance);
  document.body.dataset.theme = 'light';
  const snapshots = new WeakMap();
  const remember = node => {
    let history = snapshots.get(node);
    if (!history) { history = new Map(); snapshots.set(node, history); }
    history.set(value(node), node.innerHTML);
    if (history.size > 100) history.delete(history.keys().next().value);
  };

  const counts = {
    heading: 0,
    paragraph: 0,
    directive_title: 0,
    rubric: 0,
    equation: 0,
    tikz: 0,
    admonition: 0,
    list: 0,
    page: 0,
  };

  const clean = (node) => {
    const clone = node.cloneNode(true);
    clone.querySelectorAll('.headerlink').forEach((link) => link.remove());
    return clone.textContent.trim();
  };
  const inlineSource = node => {
    if (node.nodeType === Node.TEXT_NODE) return node.textContent;
    if (node.nodeType !== Node.ELEMENT_NODE) return '';
    if (node.classList.contains('headerlink') || node.classList.contains('fn-backref')) return '';
    if (node.matches('.math')) {
      const math = window.MathJax?.startup?.document?.getMathItemsWithin?.([node]);
      const item = math && [...math][0];
      const source = item?.math || node.dataset.pytexmdMathSource || node.textContent.replace(/^\\\(|\\\)$/g, '');
      return '$' + source + '$';
    }
    if (node.matches('[role="doc-noteref"]')) return '[^' + (node.dataset.pytexmdNote || clean(node).replace(/[\[\]]/g, '')) + ']';
    if (node.tagName === 'BR') return '\n';
    const body = [...node.childNodes].map(inlineSource).join('');
    if (['STRONG', 'B'].includes(node.tagName)) return '**' + body + '**';
    if (['EM', 'I'].includes(node.tagName)) return '*' + body + '*';
    if (node.tagName === 'CODE') {
      const fence = '`'.repeat(Math.max(1, ...[...body.matchAll(/`+/g)].map(match => match[0].length + 1)));
      return fence + body + fence;
    }
    if (node.tagName === 'A' && node.getAttribute('href')) return '[' + body + '](<' + node.getAttribute('href') + '>)';
    return body;
  };
  const value = node => ['heading', 'paragraph', 'directive_title', 'rubric'].includes(node.dataset.pytexmdKind)
    ? [...node.childNodes].map(inlineSource).join('').trim() : clean(node);
  const parentAdmonitionIndex = (node) => {
    const parentBlock = node.parentElement?.closest(
      '[data-pytexmd-kind="admonition"]',
    );
    return parentBlock ? Number(parentBlock.dataset.pytexmdIndex) : null;
  };
  const siblingIndex = (node) => {
    const kind = node.dataset.pytexmdKind;
    const parentIndex = parentAdmonitionIndex(node);
    return [...root.querySelectorAll(`[data-pytexmd-kind="${kind}"]`)]
      .filter((item) => parentAdmonitionIndex(item) === parentIndex)
      .indexOf(node);
  };
  const admonitionTitle = (node) => {
    if (node.dataset.pytexmdKind !== 'admonition') return null;
    const title = [...node.children].find((child) =>
      child.classList.contains('admonition-title'),
    );
    return title ? clean(title) : null;
  };
  const send = (node, dirty = false) =>
    parent.postMessage(
      {
        type: 'pytexmd-select',
        previewPath: location.pathname,
        kind: node.dataset.pytexmdKind,
        index: Number(node.dataset.pytexmdIndex),
        value: value(node),
        parentAdmonitionIndex: parentAdmonitionIndex(node),
        siblingIndex: siblingIndex(node),
        admonitionTitle: admonitionTitle(node),
        dirty,
      },
      location.origin,
    );
  const select = (node) => {
    [root, ...root.querySelectorAll('[data-pytexmd-kind]')]
      .forEach((item) => (item.style.outline = ''));
    node.style.outline = '2px solid #c65232';
    send(node);
  };
  const register = (node, kind, editable = false) => {
    node.dataset.pytexmdKind = kind;
    node.dataset.pytexmdIndex = counts[kind] || 0;
    counts[kind] = (counts[kind] || 0) + 1;
    // Complex roles/raw HTML remain editable in the source inspector; direct
    // typing is reserved for inline syntax we can round-trip without loss.
    editable = editable && !node.querySelector('.reference.internal,.citation-reference,[role="doc-noteref"],img,svg,span[style],u,sup,sub');
    if (editable) {
      node.dataset.pytexmdInlineEditable = 'true';
      node.contentEditable = 'true';
      node.spellcheck = true;
      node.dataset.pytexmdChanged = 'false';
      node.addEventListener('pointerdown', () => select(node));
    }
    node.style.outlineOffset = '4px';
    node.addEventListener('focus', () => select(node));
    node.addEventListener('click', (event) => {
      event.stopPropagation();
      select(node);
    });
    if (editable) {
      remember(node);
      node.addEventListener('input', () => {
        remember(node);
        node.dataset.pytexmdChanged = 'true';
        send(node, true);
      });
      node.addEventListener('blur', () => {
        if (node.dataset.pytexmdChanged !== 'true') return;
        node.dataset.pytexmdChanged = 'false';
        parent.postMessage(
          {
            type: 'pytexmd-commit',
            previewPath: location.pathname,
            kind: node.dataset.pytexmdKind,
            index: Number(node.dataset.pytexmdIndex),
            value: value(node),
            parentAdmonitionIndex: parentAdmonitionIndex(node),
            siblingIndex: siblingIndex(node),
            admonitionTitle: admonitionTitle(node),
          },
          location.origin,
        );
      });
    }
  };

  root
    .querySelectorAll('h1,h2,h3,h4,h5,h6')
    .forEach((node) => register(node, 'heading', true));
  root.querySelectorAll('p').forEach((node) => {
    if (
      node.closest(
        'nav,.sidebar,.math,.admonition-title,li,dd,dt,blockquote,figure,table,.topic,aside.footnote,.pytexmd-figure,.pytexmd-subfigure',
      ) || node.classList.contains('admonition-title') || node.classList.contains('rubric')
    )
      return;
    register(node, 'paragraph', true);
  });
  [...root.querySelectorAll('.pytexmd-admonition > .admonition-title')]
    .forEach((node) => register(node, 'directive_title', true));
  root.querySelectorAll('.rubric').forEach((node) => register(node, 'rubric', true));
  root.querySelectorAll('div.math').forEach((node) => register(node, 'equation'));
  root.querySelectorAll('img,.tikz-fallback').forEach((node) => {
    if (
      !node.classList.contains('tikz-fallback') &&
      !/tikz-/i.test(node.getAttribute('src') || '')
    ) return;
    register(node, 'tikz');
  });
  root.querySelectorAll('figure,.pytexmd-figure,.pytexmd-subfigure').forEach(node => register(node, 'figure'));
  root.querySelectorAll('img').forEach(node => {
    if (!node.closest('figure,.pytexmd-figure,.pytexmd-subfigure') && !/tikz-/i.test(node.getAttribute('src') || '')) register(node, 'image');
  });
  root.querySelectorAll('table').forEach(node => register(node, 'table'));
  root.querySelectorAll('pre').forEach(node => {
    if (!node.closest('.tikz-fallback,.admonition.warning')) register(node, 'code');
  });
  root.querySelectorAll('aside.footnote,[role="doc-footnote"]').forEach(node => register(node, 'footnote'));
  [...new Set(root.querySelectorAll('.proof,.admonition'))]
    .filter((node) => !node.classList.contains('tikz-fallback'))
    .forEach((node) => {
      register(node, 'admonition');
      node.classList.add('pytexmd-editable-admonition');
      node.addEventListener(
        'click',
        (event) => {
          const nearestBlock = event.target.closest(
            '[data-pytexmd-kind="admonition"]',
          );
          const nearestEditable = event.target.closest('[data-pytexmd-kind]');
          if (
            nearestBlock !== node ||
            nearestEditable !== node ||
            event.target.closest('.admonition-title')
          )
            return;
          event.preventDefault();
          event.stopPropagation();
          select(node);
        },
        true,
      );
    });
  root.querySelectorAll('ul,ol,dl').forEach((node) => {
    if (
      node.closest('nav,.sidebar') ||
      node.parentElement?.closest('ul,ol,dl') ||
      node.classList.contains('field-list') ||
      node.classList.contains('citation-list')
    )
      return;
    register(node, 'list');
  });
  register(root, 'page');

  const structures = new Map();
  const editableNodes = () => [...root.querySelectorAll('[data-pytexmd-kind]')];
  const captureStructure = markdown => {
    structures.set(markdown, editableNodes().map(node => ({node, deleted:node.dataset.pytexmdDeleted, kind:node.dataset.pytexmdKind,index:node.dataset.pytexmdIndex})));
    if (structures.size > 100) structures.delete(structures.keys().next().value);
  };
  const restoreStructure = markdown => {
    const saved = structures.get(markdown);
    if (!saved) return;
    editableNodes().forEach(node => { node.dataset.pytexmdDeleted = 'true'; });
    for (const item of saved) {
      item.node.dataset.pytexmdDeleted = item.deleted || 'false';
      item.node.dataset.pytexmdKind = item.kind;
      item.node.dataset.pytexmdIndex = item.index;
    }
  };
  const updateStructure = ({before,after,source,remove}) => {
    if (!after) return;
    captureStructure(before.markdown);
    const oldNodes = editableNodes().filter(node => node.dataset.pytexmdDeleted !== 'true');
    const oldBindings = oldNodes.map(node => ({node,element:before.elements.find(item => item.kind === node.dataset.pytexmdKind && item.index === Number(node.dataset.pytexmdIndex))}));
    const target = oldBindings.find(item => item.element?.kind === source.kind && item.element.index === source.index)?.node;
    const [start,end] = source.metadata.block_span || source.metadata.span;
    const delta = after.markdown.split('\n').length - before.markdown.split('\n').length;
    for (const {node,element} of oldBindings) {
      if (!element) continue;
      const [a,b] = element.metadata.span;
      if (remove && a >= start && b <= end) { node.dataset.pytexmdDeleted = 'true'; continue; }
      const newStart = a >= end ? a + delta : a;
      const newEnd = b >= end ? b + delta : b;
      const replacement = after.elements.find(item => item.kind === element.kind && item.metadata.span[0] === newStart && item.metadata.span[1] === newEnd);
      if (replacement) node.dataset.pytexmdIndex = replacement.index;
    }
    if (!remove && target) {
      const clone = target.cloneNode(true);
      clone.removeAttribute('id'); clone.querySelectorAll('[id]').forEach(node => node.removeAttribute('id'));
      target.after(clone);
      const nodes = [clone,...clone.querySelectorAll('[data-pytexmd-kind]')];
      const candidates = after.elements.filter(item => item.metadata.span[0] >= end && item.metadata.span[1] <= end + delta);
      for (const node of nodes) {
        const index = candidates.findIndex(item => item.kind === node.dataset.pytexmdKind);
        if (index < 0) continue;
        const [element] = candidates.splice(index,1);
        register(node,element.kind,node.dataset.pytexmdInlineEditable === 'true');
        node.dataset.pytexmdIndex = element.index;
      }
    }
    captureStructure(after.markdown);
  };

  window.addEventListener('message', (event) => {
    if (event.origin !== location.origin || event.source !== parent) return;
    if (event.data?.type === 'pytexmd-appearance') {
      document.body.dataset.theme = event.data.theme === 'dark' ? 'dark' : 'light';
      const zoom = Math.max(.85, Math.min(1.3, Number(event.data.zoom) || 1));
      root.style.zoom = zoom;
      return;
    }
    if (event.data?.type === 'pytexmd-history') {
      restoreStructure(event.data.markdown);
      for (const element of event.data.elements || []) {
        const node = root.querySelector(`[data-pytexmd-kind="${element.kind}"][data-pytexmd-index="${Number(element.index)}"]:not([data-pytexmd-deleted="true"])`);
        const html = node ? snapshots.get(node)?.get(element.value) : undefined;
        if (html !== undefined) { node.innerHTML = html; node.dataset.pytexmdChanged = 'false'; }
      }
      return;
    }
    if (event.data?.type === 'pytexmd-structure') {
      updateStructure(event.data);
      return;
    }
    if (event.origin !== location.origin) return;
    if (event.data?.type === 'pytexmd-editing-busy') {
      root.querySelectorAll('[data-pytexmd-inline-editable]').forEach(node => {
        node.contentEditable = event.data.busy ? 'false' : 'true';
      });
      return;
    }
    if (event.data?.type === 'pytexmd-mark-saved') {
      root.querySelectorAll('[data-pytexmd-changed]').forEach((node) => {
        node.dataset.pytexmdChanged = 'false';
      });
      return;
    }
    if (event.data?.type === 'pytexmd-select-element') {
      const selector =
        `[data-pytexmd-kind="${event.data.kind}"]` +
        `[data-pytexmd-index="${event.data.index}"]:not([data-pytexmd-deleted="true"])`;
      const selected = root.matches(selector)
        ? root
        : root.querySelector(selector);
      if (selected) select(selected);
      return;
    }
    if (event.data?.type !== 'pytexmd-update') return;
    const node = root.querySelector(
      `[data-pytexmd-kind="${event.data.kind}"][data-pytexmd-index="${event.data.index}"]`,
    );
    if (!node) return;
    if (event.data.kind === 'admonition' || event.data.kind === 'list') {
      node.innerHTML = `<pre style="white-space:pre-wrap"></pre>`;
      node.querySelector('pre').textContent = event.data.value;
    } else {
      node.textContent = event.data.value;
    }
    select(node);
  });

  window.addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && ['z', 'y'].includes(event.key.toLowerCase())) {
      event.preventDefault();
      parent.postMessage({ type:'pytexmd-history-request', redo:event.key.toLowerCase() === 'y' || event.shiftKey, previewPath:location.pathname }, location.origin);
      return;
    }
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
      event.preventDefault();
      parent.postMessage(
        { type: 'pytexmd-save-request', previewPath: location.pathname },
        location.origin,
      );
    }
  });

  parent.postMessage(
    { type: 'pytexmd-ready', previewPath: location.pathname },
    location.origin,
  );
})();
