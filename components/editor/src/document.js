  // -------------------------------------------------------------------
  // id — 네이버 기본 형식(SE-<uuid4>)만 쓴다
  //
  // 예전에는 p-d10cp11 · n-d10cp12 처럼 문서마다 이어지는 번호를 만들었는데,
  // 그건 사람이 편집기에서 만드는 문서에는 없는 모양이라 흔적으로 남는다.
  // -------------------------------------------------------------------
  function uuidV4() {
    try {
      if (window.crypto && typeof window.crypto.randomUUID === 'function') {
        return window.crypto.randomUUID();
      }
    } catch (e) {}
    var bytes = new Uint8Array(16);
    try { window.crypto.getRandomValues(bytes); }
    catch (e) { for (var i = 0; i < 16; i += 1) bytes[i] = Math.floor(Math.random() * 256); }
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    var hex = [];
    for (var j = 0; j < 16; j += 1) hex.push((bytes[j] + 0x100).toString(16).slice(1));
    return hex.slice(0, 4).join('') + '-' + hex.slice(4, 6).join('') + '-' +
      hex.slice(6, 8).join('') + '-' + hex.slice(8, 10).join('') + '-' +
      hex.slice(10, 16).join('');
  }

  function newId() { return 'SE-' + uuidV4(); }

  function reId(value) {
    if (!value || typeof value !== 'object') return value;
    if (Object.prototype.hasOwnProperty.call(value, 'id')) value.id = newId();
    var keys = Object.keys(value);
    for (var i = 0; i < keys.length; i += 1) {
      if (value[keys[i]] && typeof value[keys[i]] === 'object') reId(value[keys[i]]);
    }
    return value;
  }

  function normalizeIds(components) {
    var out = [];
    for (var i = 0; i < components.length; i += 1) {
      out.push(reId(structuredClone(components[i])));
    }
    return out;
  }

  function isSeId(id) { return /^SE-[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$/.test(String(id || '')); }

  // -------------------------------------------------------------------
  // 사람처럼 편집하기 — 클릭·키 입력·스크롤·머무름을 섞어 문서를 얹는다
  // -------------------------------------------------------------------
  function editorRoot() {
    var c = ctx();
    var fd = c.doc;
    if (!fd) return null;
    for (var i = 0; i < SELECTORS.editorRoot.length; i += 1) {
      var found = fd.querySelector(SELECTORS.editorRoot[i]);
      if (found) return found;
    }
    return fd.body;
  }

  function fireMouse(el, fw, type, x, y) {
    if (!el || !el.dispatchEvent) return false;
    try {
      el.dispatchEvent(new fw.MouseEvent(type, {
        bubbles: true, cancelable: true, view: fw, button: 0, clientX: x, clientY: y
      }));
      return true;
    } catch (e) { return false; }
  }

  function allIdsAreSe(components) {
    var bad = 0;
    var walk = function (value) {
      if (!value || typeof value !== 'object') return;
      if (Object.prototype.hasOwnProperty.call(value, 'id') && !isSeId(value.id)) bad += 1;
      Object.keys(value).forEach(function (key) {
        if (value[key] && typeof value[key] === 'object') walk(value[key]);
      });
    };
    components.forEach(walk);
    return bad === 0;
  }

  /**
   * 문서 전체를 편집기에 얹는다 — 한 번에 갈아치우지 않고 사람처럼 나눠 넣는다.
   *
   *   대기 → 제목 클릭·포커스 → 앞 몇 글자 실제 키 입력 → 본문을 4~9덩이로
   *   점점 늘려가며 삽입(덩이 사이 마우스·스크롤·키 이벤트) → 제목 확정 → 머무름
   *
   * options: {startDelayMin, startDelayMax, stepMin, stepMax, chunks, dwellMs, typeChars}
   */
  /**
   * 제목 입력칸 — 최신 편집기(2026-12 실측)는 제목도 클래스 없는 contenteditable div 로 받는다.
   * 제목 컴포넌트 안에 입력칸이 있으면 그것을, 아니면 편집기에 하나뿐인 contenteditable 을 쓴다.
   */
  function findTitleEditable(fd) {
    try {
      var comp = fd.querySelector(SELECTORS.titleComp);
      if (comp) {
        var inner = comp.querySelector('[contenteditable]');
        if (inner) return inner;
      }
      var all = fd.querySelectorAll('[contenteditable]');
      if (all.length === 1) return all[0];
    } catch (e) {}
    return null;
  }

  async function stageDocument(components, titleTextValue, font, options) {
    var ed = se();
    if (!ed || !ed._documentService) return { error: '편집기를 못 찾았어요' };
    var ds = ed._documentService;
    var opts = options || {};
    var pick = function (value, fallback) { return value === undefined || value === null ? fallback : value; };
    var startMin = pick(opts.startDelayMin, STAGE_DEFAULTS.startDelayMin);
    var startMax = pick(opts.startDelayMax, STAGE_DEFAULTS.startDelayMax);
    var stepMin = pick(opts.stepMin, STAGE_DEFAULTS.stepMin);
    var stepMax = pick(opts.stepMax, STAGE_DEFAULTS.stepMax);
    var dwellMs = pick(opts.dwellMs, STAGE_DEFAULTS.dwellMs);
    var wantChunks = Math.max(2, Math.min(9, pick(opts.chunks, STAGE_DEFAULTS.chunks)));
    var typeChars = pick(opts.typeChars, STAGE_DEFAULTS.typeChars);
    var rnd = function (a, b) { return a + Math.random() * (b - a); };
    var started = Date.now();
    var stats = { chunks: 0, keys: 0, mouse: 0, scrolls: 0, clicks: 0, typed: 0 };
    var c = ctx();
    var fd = c.doc, fw = c.win;
    var isTitle = function (comp) { return (comp['@ctype'] || comp.ctype) === 'documentTitle'; };

    await sleep(Math.round(rnd(startMin, startMax)));

    // 1) 마우스가 편집 영역으로 들어와 제목을 찍고 포커스를 준다
    var root = editorRoot() || fd.body;
    var box = root && root.getBoundingClientRect ? root.getBoundingClientRect()
      : { left: 0, top: 0, width: 800, height: 600 };
    for (var m = 0; m < 4; m += 1) {
      var mx = box.left + rnd(24, Math.max(48, box.width - 24));
      var my = box.top + rnd(8, Math.max(16, Math.min(box.height, 320)));
      if (fireMouse(root, fw, 'mousemove', mx, my)) stats.mouse += 1;
      await sleep(Math.round(rnd(35, 130)));
    }
    var titleEl = null;
    for (var ts = 0; ts < SELECTORS.titleEditable.length && !titleEl; ts += 1) {
      titleEl = fd.querySelector(SELECTORS.titleEditable[ts]);
    }
    titleEl = titleEl || findTitleEditable(fd);
    if (titleEl) {
      var tb = titleEl.getBoundingClientRect ? titleEl.getBoundingClientRect()
        : { left: box.left + 40, top: box.top + 40, width: 400, height: 40 };
      var tx = tb.left + Math.max(4, tb.width / 2);
      var ty = tb.top + Math.max(4, tb.height / 2);
      fireMouse(titleEl, fw, 'mouseover', tx, ty);
      fireMouse(titleEl, fw, 'mousedown', tx, ty);
      fireMouse(titleEl, fw, 'mouseup', tx, ty);
      if (fireMouse(titleEl, fw, 'click', tx, ty)) stats.clicks += 1;
      try { titleEl.focus(); } catch (e) {}
      await sleep(Math.round(rnd(180, 560)));
      // 앞 몇 글자만 실제로 친다 — 나머지는 문서를 얹으면서 확정한다
      var full = String(titleTextValue || '');
      var take = Math.min(full.length, Math.round(typeChars));
      try {
        var selection = fw.getSelection();
        var range = fd.createRange();
        range.selectNodeContents(titleEl);
        selection.removeAllRanges();
        selection.addRange(range);
        fd.execCommand('delete', false, null);
      } catch (e) {}
      for (var t = 0; t < take; t += 1) {
        var ch = full.charAt(t);
        try {
          titleEl.dispatchEvent(new fw.KeyboardEvent('keydown', { key: ch, bubbles: true }));
          titleEl.dispatchEvent(new fw.KeyboardEvent('keypress', { key: ch, bubbles: true }));
        } catch (e) {}
        try { if (fd.execCommand('insertText', false, ch)) stats.typed += 1; } catch (e) {}
        try { titleEl.dispatchEvent(new fw.KeyboardEvent('keyup', { key: ch, bubbles: true })); } catch (e) {}
        stats.keys += 1;
        await sleep(Math.round(rnd(45, 170)));
      }
      await sleep(Math.round(rnd(220, 640)));
    }

    // 2) 블럭을 만든 뒤 4~9덩이로 나눠 차례로 얹는다
    var fresh = [];
    var skipped = 0;
    var normalized = normalizeIds(components || []);
    for (var i = 0; i < normalized.length; i += 1) {
      try { fresh.push(ds.convertComponent(normalized[i])); }
      catch (e) { skipped += 1; }
    }
    // 인용구 노드의 서체는 편집기가 변환하면서 털어 간다 — 변환 뒤에 다시 얹는다.
    if (font) {
      fresh.forEach(function (component) {
        if ((component['@ctype'] || component.ctype) !== 'quotation') return;
        [component.value, component.source].forEach(function (paragraphs) {
          (paragraphs || []).forEach(function (paragraph) {
            (paragraph.nodes || []).forEach(function (node) {
              node.style = Object.assign({}, node.style || {}, { fontFamily: font, '@ctype': 'nodeStyle' });
            });
          });
        });
      });
    }
    var total = fresh.length;
    var counts = [];
    var left = total;
    for (var k = 0; k < wantChunks && left > 0; k += 1) {
      var takeNow = (k === wantChunks - 1) ? left
        : Math.max(1, Math.min(left, Math.round(total / wantChunks * rnd(0.7, 1.4))));
      counts.push(takeNow);
      left -= takeNow;
    }
    var upto = 0;
    for (var ci = 0; ci < counts.length; ci += 1) {
      upto += counts[ci];
      try {
        ds.setComponentList(structuredClone(fresh.slice(0, upto)));
        stats.chunks += 1;
      } catch (e) {}
      await sleep(Math.round(rnd(stepMin, stepMax)));
      try { root.dispatchEvent(new fw.Event('scroll', { bubbles: true })); } catch (e) {}
      try { fw.scrollTo(0, Math.max(0, (fw.scrollY || 0) + rnd(60, 280))); } catch (e) {}
      stats.scrolls += 1;
      var sx = box.left + rnd(30, Math.max(60, box.width - 30));
      var sy = box.top + rnd(80, Math.max(120, Math.min(box.height, 640)));
      if (fireMouse(root, fw, 'mousemove', sx, sy)) stats.mouse += 1;
      if (Math.random() < 0.5) {
        try { root.dispatchEvent(new fw.KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true })); } catch (e) {}
        stats.keys += 1;
      }
    }

    // 3) 제목 확정 — 타이핑은 앞부분만 했으니 전체를 다시 맞춘다
    var after = (ds.getDocumentData().document.components || []).filter(isTitle)[0];
    var shown = ((after && after.title) || []).map(function (p) {
      return (p.nodes || []).map(function (n) { return n.value || ''; }).join('');
    }).join('');
    if (titleTextValue && shown !== titleTextValue) {
      try { ds.setDocumentTitle(titleTextValue); } catch (e) {}
    }

    // 4) 편집 화면을 훑어보는 시간 — 그리고 맨 위로
    await sleep(Math.round(rnd(dwellMs * 0.45, dwellMs)));
    try { fw.scrollTo(0, 0); } catch (e) {}

    var doc = ds.getDocumentData().document.components || [];
    var typeOf = function (comp) { return comp['@ctype'] || comp.ctype; };
    var count = function (name) { return doc.filter(function (comp) { return typeOf(comp) === name; }).length; };
    return {
      total: doc.length,
      skipped: skipped,
      title: ((doc.filter(isTitle)[0] || {}).title || []).map(function (p) {
        return (p.nodes || []).map(function (n) { return n.value || ''; }).join('');
      }).join(''),
      imgs: count('image'),
      tables: count('table'),
      quotes: count('quotation'),
      lines: count('horizontalLine'),
      ogl: count('oglink'),
      texts: count('text'),
      chars: JSON.stringify(doc).length,
      chunks: stats.chunks,
      keys: stats.keys,
      typed: stats.typed,
      mouse: stats.mouse,
      scrolls: stats.scrolls,
      msec: Date.now() - started,
      seIds: allIdsAreSe(doc)
    };
  }

  function replaceDocument(components, titleTextValue, font, options) {
    return stageDocument(components, titleTextValue, font, options);
  }
