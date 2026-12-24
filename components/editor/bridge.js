/**
 * components 브라우저 브릿지 — 네이버 글쓰기 화면 안에서만 도는 순수 JS.
 *
 * 사용자 PC·크롬 확장이 필요 없다. 피클의 browser_evaluate(또는 Playwright의
 * page.evaluate)로 이 파일을 한 번 실행해 두면 window.__NB 가 생기고, 그 뒤로는
 * __NB.* 함수만 부르면 된다. chrome.* API 는 하나도 쓰지 않는다.
 *
 * 편집기는 보통 iframe(name="mainFrame") 안에 살고 SmartEditor 는 그 프레임의
 * 자바스크립트다. 다만 postwrite 로 바로 열면 iframe 없이 최상위 창에 그대로
 * 뜨는 경우가 있어, 이 파일은 **페이지에서도, 프레임 안에서도** 스스로 문맥을
 * 찾는다(ctx). 같은 출처(blog.naver.com)라 contentDocument 로
 * 닿는다 — 닿지 않으면 stage "frame-cross" 로 알린다.
 *
 * 이 파일은 components/editor/src/*.js 를 components/editor/build.py 가 이어붙인
 * 산출물이다. 고칠 때는 src 쪽을 고치고 `python -m components.editor.build` 를 돌린다.
 */
(function () {
  'use strict';
  var VERSION = '0.4.0';

  // ===== selects.js =====
  // -------------------------------------------------------------------
  // 셀렉터 · 문구 · 타임아웃 — 네이버 UI 가 바뀌면 여기부터 본다
  // -------------------------------------------------------------------
  var SELECTORS = {
    mainFrame: 'iframe[name="mainFrame"]',
    editorRoot: ['.se-main-container', '.se-canvas', "[class*='editor']"],
    titleComp: '.se-documentTitle',
    titleTextInComp: "[contenteditable='true']",
    titleEditable: [
      ".se-documentTitle [contenteditable='true']",
      "[class*='documentTitle'] [contenteditable='true']",
      "[class*='documentTitle']",
      "[data-placeholder*='제목']"
    ],
    contentEditable: "[contenteditable='true']",
    publishButton: ["button.publish_btn__v_kS9", "[class*='publish_btn_area'] button"],
    confirmPublishButtonExcludeClass: 'publish_btn__',
    categoryButton: "button[aria-label='카테고리 목록 버튼']",
    menu: "[role='menu']",
    tagSelectors: [
      "input[placeholder*='태그 입력']",
      "input#tag-input",
      "input[placeholder*='태그']",
      "[class*='tag_area'] input[type='text']",
      "[class*='tag_textarea'] input[type='text']",
      "input[role='combobox'][aria-owns*='autocomplete']"
    ],
    tagBox: "[class*='tag_textarea'], [class*='tag_area']",
    tagChip: "[class*='tag__'][aria-label], [id^='tag-item-']",
    publishLayers: ["[class*='layer_publish']", "[class*='layer_popup']", "[class*='publish_btn_area']"],
    dateInput: "input[class*='input_date']",
    dateBox: "[class*='date' i]",
    calendars: ".ui-datepicker, [class*='datepicker' i], [class*='calendar' i]",
    calendarHead: ".ui-datepicker-title, [class*='title' i], [class*='header' i], caption",
    calendarCells: "td a, td button, [role='gridcell'] button, [role='gridcell']",
    calendarNav: "a, button",
    popupBoxes: ".se-popup-container, [class*='popup' i]",
    alertBoxes: ".se-popup-alert, .se-popup-container",
    noticeBoxes: "[role='alert'], [role='alertdialog'], .se-popup-alert, [class*='alert' i], [class*='toast' i], [class*='error' i], [class*='warn' i], [class*='invalid' i]",
    buttons: "button",
    buttonsAndLinks: "button, a",
    labels: "label",
    selects: "select"
  };

  var TEXT = {
    cancel: '취소',
    resumeDraft: /이어서 작성|작성 중인 글/,
    uploadFailure: /업로드|실패|오류|일시적|파일 형식|지원하지 않|최대 .*개|초과/,
    confirmWords: /^(확인|닫기)$/,
    saveWords: ['저장', '임시저장'],
    saveLabel: /저장/,
    publish: '발행',
    reserve: '예약',
    tagOpen: ['태그 편집', '태그'],
    tagOpenLabel: /태그 편집/,
    subCategory: '하위 카테고리',
    nextMonth: /next|다음/i,
    prevMonth: /prev|이전/i,
    blockedDayClass: /other|disabled|unselectable|prev-month|next-month/i
  };

  var VISIBILITY = { public: '전체공개', neighbor: '이웃공개', mutual: '서로이웃공개', private: '비공개' };

  var TIMEOUT = {
    uploadMs: 90000,
    dialogMs: 15000,
    tagPollMs: 6000,
    tagRetryEveryMs: 1200,
    tagRetries: 3,
    tagOpenTries: 40,
    tagResetTries: 40,
    calendarOpenTries: 20,
    calendarStepTries: 20,
    calendarMonthTries: 24,
    pollMs: 150,
    tagPollEveryMs: 150,
    calendarPollMs: 120
  };

  var STAGE_DEFAULTS = {
    startDelayMin: 280,
    startDelayMax: 1200,
    stepMin: 160,
    stepMax: 720,
    dwellMs: 4200,
    chunks: 5,
    typeChars: 5
  };

  function isVisible(el) {
    return Boolean(el) && el.offsetParent !== null;
  }

  // ===== core.js =====
  // -------------------------------------------------------------------
  // 문맥 · 편집기 · 준비 확인
  // -------------------------------------------------------------------
  function ctx() {
    var frame = document.querySelector(SELECTORS.mainFrame);
    if (frame && frame.contentDocument) {
      return { doc: frame.contentDocument, win: frame.contentWindow, framed: true };
    }
    return { doc: document, win: window, framed: false };
  }

  function se() {
    var c = ctx();
    var SE = null;
    try { SE = c.win.SmartEditor || window.SmartEditor; } catch (e) { return null; }
    if (!SE) return null;
    var name = Object.keys(SE._editors || {})[0];
    if (!name) return null;
    try { return SE.getEditor(name); } catch (e) { return null; }
  }

  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

  function probe() {
    var frame = document.querySelector(SELECTORS.mainFrame);
    if (!frame) {
      // postwrite 로 바로 열면 편집기가 iframe 없이 최상위 창에 바로 뜨는 경우가 있다.
      // 그때도 SmartEditor 는 window 에 있으므로 같은 자리에서 준비 상태를 답한다.
      var top = null;
      try { top = window.SmartEditor; } catch (e) { return { ready: false, stage: 'page-cross' }; }
      if (!top) return { ready: false, stage: 'page-' + document.readyState, framed: false };
      var topEditor = se();
      return {
        ready: Boolean(topEditor && topEditor._documentService),
        stage: topEditor ? 'editor' : 'se-loaded',
        framed: false
      };
    }
    var win = null;
    try { win = frame.contentWindow; } catch (e) { return { ready: false, stage: 'frame-cross', framed: true }; }
    if (!win || !win.SmartEditor) {
      var inner = '?';
      try { inner = frame.contentDocument ? frame.contentDocument.readyState : '?'; } catch (e) {}
      return { ready: false, stage: 'frame-' + inner, framed: true };
    }
    var ed = se();
    return { ready: Boolean(ed && ed._documentService), stage: ed ? 'editor' : 'se-loaded', framed: true };
  }

  function dismiss() {
    var c = ctx();
    var fd = c.doc;
    if (!fd) return { state: 'none' };
    var autosave = false;
    try {
      autosave = c.win.performance.getEntriesByType('resource')
        .some(function (e) { return /RabbitAutoSaveRead/.test(e.name) && e.responseEnd > 0; });
    } catch (e) {}
    var boxes = fd.querySelectorAll(SELECTORS.popupBoxes);
    for (var i = 0; i < boxes.length; i += 1) {
      var box = boxes[i];
      if (!isVisible(box)) continue;
      if (!TEXT.resumeDraft.test(box.textContent || '')) continue;
      var buttons = box.querySelectorAll(SELECTORS.buttons);
      for (var j = 0; j < buttons.length; j += 1) {
        if ((buttons[j].textContent || '').trim() === TEXT.cancel) {
          buttons[j].click();
          return { state: 'dismissed', autosave: autosave };
        }
      }
    }
    var alerts = fd.querySelectorAll(SELECTORS.alertBoxes);
    for (var k = 0; k < alerts.length; k += 1) {
      var alert = alerts[k];
      if (!isVisible(alert)) continue;
      var text = (alert.textContent || '').replace(/\s+/g, ' ').trim();
      if (!TEXT.uploadFailure.test(text)) continue;
      var confirm = alert.querySelector('.se-popup-button-confirm');
      if (!confirm) {
        var all = alert.querySelectorAll(SELECTORS.buttons);
        for (var m = 0; m < all.length; m += 1) {
          if (TEXT.confirmWords.test((all[m].textContent || '').trim())) { confirm = all[m]; break; }
        }
      }
      if (!confirm) confirm = alert.querySelector('.se-popup-close-button');
      if (confirm) {
        confirm.click();
        return { state: 'dismissed', uploadFailed: true, text: text.slice(0, 120), autosave: autosave };
      }
    }
    return { state: 'none', autosave: autosave };
  }

  function modelImages() {
    var ed = se();
    if (!ed || !ed._documentService) return [];
    var comps = ed._documentService.getDocumentData().document.components || [];
    return comps
      .filter(function (c) { return (c['@ctype'] || c.ctype) === 'image'; })
      .map(function (c) {
        return {
          id: c.id, src: c.src, path: c.path, domain: c.domain, fileName: c.fileName,
          width: c.width, height: c.height, originalWidth: c.originalWidth,
          originalHeight: c.originalHeight, fileSize: c.fileSize,
          represent: c.represent === true
        };
      });
  }

  function allComponents() {
    var ed = se();
    if (!ed || !ed._documentService) return [];
    return (ed._documentService.getDocumentData().document.components || []).map(function (c) {
      return { id: c.id, ctype: c['@ctype'] || c.ctype };
    });
  }

  function titleText() {
    var ed = se();
    if (!ed || !ed._documentService) return '';
    var title = (ed._documentService.getDocumentData().document.components || [])
      .filter(function (c) { return (c['@ctype'] || c.ctype) === 'documentTitle'; })[0];
    return ((title && title.title) || []).map(function (p) {
      return (p.nodes || []).map(function (n) { return n.value || ''; }).join('');
    }).join('');
  }

  // ===== images.js =====
  // -------------------------------------------------------------------
  // 사진 — 붙여넣기(paste)로 올리고 pstatic 주소가 될 때까지 기다린다
  // -------------------------------------------------------------------
  function pasteImage(base64, mime, fileName) {
    var c = ctx();
    var fd = c.doc, fw = c.win;
    var bin = fw.atob(base64);
    var bytes = new fw.Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
    var blob = new fw.Blob([bytes], { type: mime });
    var editables = [].slice.call(fd.querySelectorAll(SELECTORS.contentEditable));
    var target = editables[editables.length - 1];
    if (!target) return { error: '편집 영역을 못 찾았어요' };
    target.focus();
    var dt = new fw.DataTransfer();
    dt.items.add(new fw.File([blob], fileName, { type: mime }));
    target.dispatchEvent(new fw.ClipboardEvent('paste', {
      clipboardData: dt, bubbles: true, cancelable: true
    }));
    return { ok: true };
  }

  function toRecord(image, key) {
    return {
      src: key || '',
      src_requested: key || '',
      url: image.src,
      path: image.path || '',
      domain: image.domain || 'https://blogfiles.pstatic.net',
      fileName: image.fileName || '',
      width: Number(image.width || 0),
      height: Number(image.height || 0),
      originalWidth: Number(image.originalWidth || image.width || 0),
      originalHeight: Number(image.originalHeight || image.height || 0),
      fileSize: Number(image.fileSize || 0)
    };
  }

  /**
   * 사진 여러 장을 붙여넣고, 네이버가 올려 준 주소(pstatic)가 될 때까지 기다린다.
   * items: [{key, base64, mime, name}]  → uploads 기록 배열
   */
  async function uploadBatch(items, options) {
    var opts = options || {};
    var timeoutMs = opts.timeoutMs || 60000;
    var out = [];
    for (var i = 0; i < items.length; i += 1) {
      var item = items[i];
      var before = {};
      modelImages().forEach(function (img) { before[img.id] = true; });
      dismiss();
      var shot = pasteImage(item.base64, item.mime || 'image/png', item.name || ('image-' + i + '.png'));
      if (shot && shot.error) {
        out.push({ src: item.key || '', error: shot.error });
        continue;
      }
      var started = Date.now();
      var found = null;
      var sawTemporary = false;
      while (Date.now() - started < timeoutMs) {
        await sleep(300);
        var popup = dismiss();
        if (popup && popup.uploadFailed) {
          out.push({ src: item.key || '', error: popup.text || '업로드 거부' });
          found = null;
          break;
        }
        var fresh = modelImages().filter(function (img) { return !before[img.id]; });
        if (!sawTemporary && fresh.length) sawTemporary = true;
        var ready = fresh.filter(function (img) { return /^https?:\/\/[^/]*pstatic\.net\//.test(img.src || ''); })[0];
        if (ready) { found = ready; break; }
      }
      if (found) out.push(toRecord(found, item.key));
      else if (!out.length || !out[out.length - 1].error) {
        out.push({ src: item.key || '', error: '업로드가 끝나지 않았어요' });
      }
    }
    return out;
  }

  // ===== document.js =====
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

  // ===== dialog.js =====
  // -------------------------------------------------------------------
  // 발행 대화상자 — 단계 이름 → 처리 함수(state machine)
  // -------------------------------------------------------------------
  var DF = null;  // 지금 단계의 편집기 document
  var DW = null;  // 지금 단계의 편집기 window

  function dNorm(s) { return (s || '').replace(/\s+/g, ' ').trim(); }

  function dLoose(s) {
    return (s || '')
      .replace(/[\u200b-\u200d\ufeff]/g, '')
      .replace(/하위 ?카테고리|비공개/g, '')
      .replace(/\(\s*\d[\d,]*\s*\)\s*$/, '')
      .replace(/\s+/g, '')
      .toLowerCase();
  }

  function categoryButton() { return DF.querySelector(SELECTORS.categoryButton); }

  // 태그 입력칸 — 셀렉터 하나에만 기대면 편집기가 조금 바뀌어도 조용히 빗나간다.
  // (2026-12-10 실측: 편집기는 placeholder 가 '태그 입력 (최대 30개)'이고, 숨은 보조 입력
  //  fake-input 이 앞에 있어 aria-hidden 을 걸러야 진짜 칸을 잡는다)
  // placeholder·id·class 순으로 넓게 찾고, 숨은 보조 입력은 건너뛴다.
  function tagInput() {
    var found = [];
    for (var i = 0; i < SELECTORS.tagSelectors.length; i += 1) {
      var list = [].slice.call(DF.querySelectorAll(SELECTORS.tagSelectors[i]));
      for (var j = 0; j < list.length; j += 1) {
        var el = list[j];
        if (el.getAttribute('aria-hidden') === 'true') continue;
        if (el.readOnly || el.disabled) continue;
        if (found.indexOf(el) < 0) found.push(el);
      }
      if (found.length) break;
    }
    var shown = found.filter(isVisible);
    return shown[0] || found[0] || null;
  }

  function tagBox(input) {
    return (input && input.closest(SELECTORS.tagBox)) || DF;
  }

  function chipList() {
    var box = tagBox(tagInput());
    var out = [];
    [].slice.call(box.querySelectorAll(SELECTORS.tagChip)).forEach(function (el) {
      if (out.indexOf(el) < 0) out.push(el);
    });
    return out;
  }

  // 칩 이름 — 편집기는 태그의 띄어쓰기를 지우고 넣는다("가을 여행" → "가을여행").
  // 그래서 비교는 양쪽 다 공백·기호를 걷어낸 loose 로 한다.
  function chipKey(el) {
    var label = el.getAttribute('aria-label');
    if (!label && el.id && el.id.indexOf('tag-item-') === 0) label = el.id.slice('tag-item-'.length);
    return dLoose(label);
  }

  function chipCount(tag) {
    var want = dLoose(tag);
    return chipList().filter(function (el) { return chipKey(el) === want; }).length;
  }

  function setInput(input, value) {
    Object.getOwnPropertyDescriptor(DW.HTMLInputElement.prototype, 'value').set.call(input, value);
    input.dispatchEvent(new DW.Event('input', { bubbles: true }));
  }

  function pressKey(input, key, keyCode) {
    ['keydown', 'keypress', 'keyup'].forEach(function (type) {
      if (key === 'Backspace' && type === 'keypress') return;
      input.dispatchEvent(new DW.KeyboardEvent(type, {
        key: key, code: key, keyCode: keyCode, which: keyCode,
        charCode: type === 'keypress' ? keyCode : 0, bubbles: true, cancelable: true
      }));
    });
  }

  function visibleSelects() {
    return [].slice.call(DF.querySelectorAll(SELECTORS.selects)).filter(isVisible);
  }

  function dateInputEl() { return DF.querySelector(SELECTORS.dateInput); }

  function digits(s) { return String(s == null ? '' : s).replace(/\D/g, ''); }

  function calendarOf() {
    return [].slice.call(DF.querySelectorAll(SELECTORS.calendars))
      .filter(function (box) { return isVisible(box) && box.querySelector("td, [role='gridcell']"); })[0];
  }

  function shownMonth(calendar) {
    var head = calendar.querySelector(SELECTORS.calendarHead) || calendar;
    var m = dNorm(head.textContent).match(/(\d{4})\D{1,4}(\d{1,2})/);
    return m ? Number(m[1]) * 12 + Number(m[2]) : null;
  }

  function stepOpen(plan, arg) {
    var publish = DF.querySelector(SELECTORS.publishButton[0]) || DF.querySelector(SELECTORS.publishButton[1]);
    if (!publish) return { error: '발행 단추를 못 찾았어요' };
    publish.click();
    return { ok: true };
  }

  function stepDialogOpen(plan, arg) {
    return { done: isVisible(categoryButton()) };
  }

  function stepMenu(plan, arg) {
    var btn = categoryButton();
    if (!btn) return { error: '카테고리 단추가 없어요' };
    btn.click();
    return { ok: true };
  }

  function stepMenuOpen(plan, arg) {
    return { done: isVisible(DF.querySelector(SELECTORS.menu)) };
  }

  function stepPick(plan, arg) {
    var menu = DF.querySelector(SELECTORS.menu);
    if (!menu) return { error: '카테고리 목록이 닫혔어요 — 발행하지 않았어요' };
    var attrsOf = function (li) {
      var els = [li].concat([].slice.call(li.querySelectorAll('*')));
      var out = [];
      els.forEach(function (el) {
        [].slice.call(el.attributes).forEach(function (a) {
          if (a.name !== 'class' && a.name !== 'style') out.push(a.name + '=' + a.value);
        });
      });
      return out;
    };
    var parent = '';
    var rows = [].slice.call(menu.querySelectorAll('li')).map(function (li) {
      var raw = dNorm(li.textContent);
      var sub = raw.indexOf(TEXT.subCategory) >= 0;
      var name = raw.replace(new RegExp(TEXT.subCategory, 'g'), '').trim();
      if (!sub) parent = name;
      return { li: li, name: name, key: dLoose(name), parent: sub ? parent : '', attrs: attrsOf(li) };
    });
    var narrow = function (same, byKey) {
      if (same.length > 1 && plan.categoryParent) {
        return same.filter(function (row) {
          return byKey ? dLoose(row.parent) === dLoose(plan.categoryParent) : row.parent === plan.categoryParent;
        });
      }
      return same;
    };
    var no = String(plan.categoryNo || '');
    // 메뉴의 li 는 하위 카테고리를 품고 있어 상위 li 의 속성에도 하위 번호가 들어 있다.
    // 번호로 찾을 때는 다른 후보를 품지 않는 가장 안쪽 li 만 후보로 남긴다.
    var deepest = function (list) {
      return list.filter(function (row) {
        return !list.some(function (other) { return other !== row && row.li.contains(other.li); });
      });
    };
    var byNo = no ? deepest(rows.filter(function (row) {
      return row.attrs.some(function (a) {
        var value = a.slice(a.indexOf('=') + 1);
        return value === no || value.indexOf(no + '_') === 0 || value.indexOf(no + '-') === 0;
      });
    })) : [];
    var exact = narrow(rows.filter(function (row) { return row.name === plan.category; }), false);
    var looseHits = narrow(rows.filter(function (row) { return row.key === dLoose(plan.category); }), true);
    var how = byNo.length === 1 ? 'no' : exact.length === 1 ? 'exact' : 'loose';
    var hits = how === 'no' ? byNo : how === 'exact' ? exact : looseHits;
    if (hits.length !== 1) {
      var label = (plan.categoryParent ? plan.categoryParent + ' › ' : '') + plan.category;
      var describe = function (row) {
        return (row.parent ? row.parent + ' > ' : '') + row.name
          + '[' + row.attrs.filter(function (a) { return /^(value|data-value|data-category|id)=/.test(a); })
            .slice(0, 3).join(',') + ']';
      };
      return {
        categoryRows: rows.map(function (row) { return row.parent ? row.parent + ' › ' + row.name : row.name; }),
        categorySample: ((rows[0] && rows[0].attrs) || []).join(' ').slice(0, 300),
        error: hits.length === 0
          ? '카테고리 "' + label + '" 를 예약 창에서 못 찾았어요 — 발행하지 않았어요 (행 ' + rows.length + '개: ' + rows.slice(0, 8).map(describe).join(' | ') + ')'
          : '카테고리 "' + label + '" 가 ' + hits.length + '개라 어느 것인지 모르겠어요 — 발행하지 않았어요 (' + hits.map(describe).join(' | ') + ')'
      };
    }
    if (how === 'no' && hits[0].key !== dLoose(plan.category) && hits[0].key.indexOf(dLoose(plan.category)) < 0) {
      return {
        categoryRows: rows.map(function (row) { return row.name; }),
        error: '카테고리 번호 ' + no + ' 는 "' + hits[0].name + '" 인데 고른 이름은 "' + plan.category + '" 예요 — 발행하지 않았어요'
      };
    }
    var pick = hits[0].li;
    pick.setAttribute('data-nb-pick', '1');
    (pick.querySelector('label') || pick).click();
    return { ok: true, picked: how };
  }

  function stepPicked(plan, arg) {
    var radio = DF.querySelector('[data-nb-pick] input');
    var shown = dNorm(categoryButton() && categoryButton().textContent);
    var done = Boolean(radio && radio.checked) || shown === plan.category
      || shown.slice(-plan.category.length - 1) === ' ' + plan.category
      || dLoose(shown).slice(-dLoose(plan.category).length) === dLoose(plan.category);
    return { done: done, shown: shown };
  }

  function stepTagReady(plan, arg) {
    return { done: Boolean(tagInput()), chips: chipList().length };
  }

  // 태그 영역이 접혀 있을 수도 있다 — 발행 팝업 안의 '태그' 제목만 눌러 편다(편집기 본문은 건드리지 않는다).
  function stepTagOpen(plan, arg) {
    if (tagInput()) return { done: true };
    var pops = [];
    SELECTORS.publishLayers.forEach(function (selector) {
      pops = pops.concat([].slice.call(DF.querySelectorAll(selector)));
    });
    var cand = null;
    for (var p = 0; p < pops.length && !cand; p += 1) {
      var nodes = [].slice.call(pops[p].querySelectorAll("button, [role=\"button\"], strong, a, span"));
      for (var n = 0; n < nodes.length; n += 1) {
        if (!isVisible(nodes[n])) continue;
        var t = dNorm(nodes[n].textContent);
        var label = nodes[n].getAttribute('aria-label') || '';
        if (TEXT.tagOpen.indexOf(t) >= 0 || TEXT.tagOpenLabel.test(label)) { cand = nodes[n]; break; }
      }
    }
    if (!cand) return { done: false, clicked: null };
    (cand.closest('button, [role="button"]') || cand).click();
    return { done: false, clicked: dNorm(cand.textContent) };
  }

  function stepTagCount(plan, arg) {
    var countInput = tagInput();
    return { done: chipList().length === 0, chips: chipList().length,
             value: countInput ? countInput.value : null };
  }

  // 지금 달린 칩 전부 — 계획에 없는 칩(초안·이전 설정에서 따른 것)을 가려낸다.
  function stepTagList(plan, arg) {
    var planKeys = (plan.tags || []).map(function (t) {
      return dLoose(String(t).replace(/#/g, '').trim());
    });
    var all = chipList();
    var labelOf = function (el) { return el.getAttribute('aria-label') || String(el.id || '').replace('tag-item-', ''); };
    var have = all.map(chipKey);
    return {
      count: all.length,
      labels: all.map(labelOf),
      missing: (plan.tags || []).filter(function (t, i) { return have.indexOf(planKeys[i]) < 0; }),
      extra: all.filter(function (el) { return planKeys.indexOf(chipKey(el)) < 0; }).map(labelOf)
    };
  }

  // 초안·이전 설정에서 따라온 칩은 이 글의 태그가 아니다 — 계획한 태그만 남기려고 하나씩 지운다.
  // 지우는 방법은 Backspace(2026-12-10 실측). DOM 반영이 비동기라 한 번에 하나씩 부른다.
  function stepTagReset(plan, arg) {
    var input = tagInput();
    if (!input) return { error: '태그 입력칸이 없어요', noInput: true };
    if (!chipList().length) return { done: true, chips: 0 };
    input.focus();
    if (dNorm(input.value)) setInput(input, '');
    pressKey(input, 'Backspace', 8);
    return { ok: true, chips: chipList().length };
  }

  function stepTag(plan, arg) {
    var input = tagInput();
    if (!input) return { error: '태그 입력칸이 없어요 — 태그를 못 넣었어요', noInput: true };
    if (chipCount(arg) > 0) return { ok: true, already: true, before: chipCount(arg) };
    var before = chipCount(arg);
    input.focus();
    setInput(input, arg);
    pressKey(input, 'Enter', 13);
    return { ok: true, before: before, typed: input.value, chips: chipList().length };
  }

  // 확정이 안 됐을 때 한 번 더 — 자동완성이 첫 Enter 를 삼키거나 입력칸을 비워 버린다.
  function stepTagRetry(plan, arg) {
    var input = tagInput();
    if (!input) return { error: '태그 입력칸이 없어요', noInput: true };
    input.focus();
    if (!dNorm(input.value) && arg) setInput(input, arg);
    pressKey(input, 'Enter', 13);
    return { ok: true, value: input.value };
  }

  function stepTagCheck(plan, arg) {
    var field = tagInput();
    var chips = chipCount(arg.tag);
    var cleared = Boolean(field) && !dNorm(field.value);
    // 예전에는 입력칸이 비기만 해도 성공으로 쳤다(cleared) — 확정되지 않은 실패가 숨었다.
    // 이제 칩이 실제로 늘었을 때만 성공이다.
    return {
      done: chips > (arg.before || 0),
      chips: chips,
      cleared: cleared && chips === 0,
      value: field ? field.value : null
    };
  }

  function stepTagClear(plan, arg) {
    var f = tagInput();
    if (f && dNorm(f.value)) setInput(f, '');
    return { ok: true };
  }

  function stepReserve(plan, arg) {
    var labels = [].slice.call(DF.querySelectorAll(SELECTORS.labels));
    for (var i = 0; i < labels.length; i += 1) {
      if ((labels[i].textContent || '').trim() === TEXT.reserve) { labels[i].click(); return { ok: true }; }
    }
    return { error: '예약 단추를 못 찾았어요' };
  }

  function stepReserveCheck(plan, arg) {
    return { done: visibleSelects().length >= 2 && Boolean(dateInputEl()) };
  }

  function stepVisibility(plan, arg) {
    var want = VISIBILITY[plan.visibility] || plan.visibility;
    if (!want) return { ok: true, skipped: true };
    var labels = [].slice.call(DF.querySelectorAll(SELECTORS.labels));
    for (var v = 0; v < labels.length; v += 1) {
      if ((labels[v].textContent || '').replace(/\s+/g, '') === want) {
        labels[v].click();
        return { ok: true, picked: want };
      }
    }
    return { error: '공개 설정 "' + want + '" 을 못 찾았어요 — 발행하지 않았어요' };
  }

  function stepVisibilityCheck(plan, arg) {
    var want = VISIBILITY[plan.visibility] || plan.visibility;
    if (!want) return { done: true };
    var labels = [].slice.call(DF.querySelectorAll(SELECTORS.labels));
    for (var w = 0; w < labels.length; w += 1) {
      var text = (labels[w].textContent || '').replace(/\s+/g, '');
      var input = labels[w].querySelector('input');
      if (text === want) return { done: !input || input.checked, shown: text };
    }
    return { done: false, shown: '' };
  }

  function stepDateCheck(plan, arg) {
    var d = dateInputEl();
    if (!d) return { error: '예약 날짜 칸을 못 찾았어요' };
    return { done: digits(d.value) === digits(plan.date), value: d.value };
  }

  function stepCalendar(plan, arg) {
    var d = dateInputEl();
    if (!d) return { error: '예약 날짜 칸을 못 찾았어요' };
    if (arg === 0) d.click();
    else ((d.closest(SELECTORS.dateBox) || {}).querySelector
      ? d.closest(SELECTORS.dateBox).querySelector('button')
      : d.parentElement).click();
    return { ok: true };
  }

  function stepCalendarCheck(plan, arg) {
    var cal = calendarOf();
    return { done: Boolean(cal), month: cal ? shownMonth(cal) : null };
  }

  function stepMonth(plan, arg) {
    var cal = calendarOf();
    if (!cal) return { error: '예약 날짜 달력이 닫혔어요' };
    var now = shownMonth(cal);
    var arrow = [].slice.call(cal.querySelectorAll(SELECTORS.calendarNav)).filter(function (el) {
      var label = el.className + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.title || '') + ' ' + el.textContent;
      return now < arg ? TEXT.nextMonth.test(label) : TEXT.prevMonth.test(label);
    })[0];
    if (!arrow) return { error: '예약 날짜 달력의 달 넘김 단추를 못 찾았어요' };
    arrow.click();
    return { ok: true, from: now };
  }

  function stepDay(plan, arg) {
    var cal = calendarOf();
    if (!cal) return { error: '예약 날짜 달력이 닫혔어요' };
    var cells = [].slice.call(cal.querySelectorAll(SELECTORS.calendarCells));
    var cell = cells.filter(function (el) {
      var td = el.closest("td, [role='gridcell']") || el;
      var off = td.className + ' ' + el.className;
      return isVisible(el) && dNorm(el.textContent) === String(arg)
        && !TEXT.blockedDayClass.test(off)
        && td.getAttribute('aria-disabled') !== 'true';
    })[0];
    if (!cell) return { error: '예약 날짜 달력에서 ' + arg + '일을 누를 수 없어요 (막혀 있거나 지난 날일 수 있어요)' };
    cell.click();
    return { ok: true };
  }

  function stepTime(plan, arg) {
    var pair = visibleSelects();
    if (!pair[0] || !pair[1]) return { error: '예약 시각 칸을 못 찾았어요' };
    var setter = Object.getOwnPropertyDescriptor(DW.HTMLSelectElement.prototype, 'value').set;
    [[pair[0], plan.hour], [pair[1], plan.minute]].forEach(function (p) {
      setter.call(p[0], p[1]);
      p[0].dispatchEvent(new DW.Event('change', { bubbles: true }));
    });
    return { ok: true };
  }

  function stepTimeCheck(plan, arg) {
    var pair = visibleSelects();
    return {
      done: pair[0] && pair[1] && pair[0].value === plan.hour && pair[1].value === plan.minute,
      value: (pair[0] ? pair[0].value : '?') + ':' + (pair[1] ? pair[1].value : '?')
    };
  }

  function stepConfirm(plan, arg) {
    var input = dateInputEl();
    var pair = visibleSelects();
    if (plan.date && (!input || digits(input.value) !== digits(plan.date))) {
      return { error: '예약 날짜가 바뀌었어요 (칸: ' + (input ? input.value : '없음') + ') — 발행하지 않았어요' };
    }
    if (plan.date && (!pair[0] || pair[0].value !== plan.hour || pair[1].value !== plan.minute)) {
      return { error: '예약 시각이 바뀌었어요 — 발행하지 않았어요' };
    }
    var buttons = [].slice.call(DF.querySelectorAll(SELECTORS.buttons)).filter(function (b) {
      return isVisible(b) && (b.textContent || '').trim() === TEXT.publish
        && String(b.className).indexOf(SELECTORS.confirmPublishButtonExcludeClass) < 0;
    });
    var confirm = buttons[buttons.length - 1];
    if (!confirm) return { error: '발행 확인 단추를 못 찾았어요' };
    confirm.click();
    return { ok: true };
  }

  var DIALOG_STEPS = {
    'open': stepOpen,
    'dialog?': stepDialogOpen,
    'menu': stepMenu,
    'menu?': stepMenuOpen,
    'pick': stepPick,
    'picked?': stepPicked,
    'tagReady?': stepTagReady,
    'tagOpen': stepTagOpen,
    'tagCount?': stepTagCount,
    'tagList': stepTagList,
    'tagReset': stepTagReset,
    'tag': stepTag,
    'tagRetry': stepTagRetry,
    'tag?': stepTagCheck,
    'tagClear': stepTagClear,
    'reserve': stepReserve,
    'reserve?': stepReserveCheck,
    'visibility': stepVisibility,
    'visibility?': stepVisibilityCheck,
    'date?': stepDateCheck,
    'calendar': stepCalendar,
    'calendar?': stepCalendarCheck,
    'month': stepMonth,
    'day': stepDay,
    'time': stepTime,
    'time?': stepTimeCheck,
    'confirm': stepConfirm
  };

  function editorDialogStep(step, plan, arg) {
    var handler = DIALOG_STEPS[step];
    if (!handler) return { error: '알 수 없는 단계: ' + step };
    var c = ctx();
    var fd = c.doc, fw = c.win;
    if (!fd || !fw) return { error: '편집기 틀(mainFrame)이 없어요' };
    DF = fd;
    DW = fw;
    try {
      return handler(plan || {}, arg);
    } finally {
      DF = null;
      DW = null;
    }
  }

  function dialogOpen() {
    var c = ctx();
    var fd = c.doc;
    if (!fd) return { open: false };
    var btn = fd.querySelector(SELECTORS.categoryButton);
    var seen = [];
    var docs = [fd, document];
    docs.forEach(function (doc) {
      var boxes = doc.querySelectorAll(SELECTORS.noticeBoxes);
      for (var i = 0; i < boxes.length; i += 1) {
        if (boxes[i].offsetParent === null) continue;
        var text = (boxes[i].innerText || '').replace(/\s+/g, ' ').trim();
        if (text && text.length <= 300 && seen.indexOf(text) < 0) seen.push(text);
      }
    });
    return { open: Boolean(btn && btn.offsetParent !== null), notice: seen.join(' / ').slice(0, 400) };
  }

  function dialogSnapshot() {
    var c = ctx();
    var fd = c.doc;
    if (!fd) return { frame: false };
    return {
      frame: c.framed,
      publishBtn: Boolean(fd.querySelector(SELECTORS.publishButton[0]) || fd.querySelector(SELECTORS.publishButton[1])),
      dialog: isVisible(fd.querySelector(SELECTORS.categoryButton)),
      menu: isVisible(fd.querySelector(SELECTORS.menu)),
      tagInput: Boolean(fd.querySelector("input[placeholder*='태그 입력']")),
      dateInput: (fd.querySelector(SELECTORS.dateInput) || {}).value || null,
      calendar: [].slice.call(fd.querySelectorAll(SELECTORS.calendars)).some(isVisible)
    };
  }

  function saveDraft() {
    var c = ctx();
    var fd = c.doc;
    if (!fd) return { error: '편집기 틀(mainFrame)이 없어요' };
    var buttons = [].slice.call(fd.querySelectorAll(SELECTORS.buttonsAndLinks));
    var save = buttons.filter(function (b) {
      var text = (b.textContent || '').replace(/\s+/g, ' ').trim();
      var label = b.getAttribute('aria-label') || '';
      return isVisible(b) && (TEXT.saveWords.indexOf(text) >= 0 || TEXT.saveLabel.test(label));
    })[0];
    if (!save) return { error: '저장 단추를 못 찾았어요' };
    save.click();
    return { ok: true, label: (save.textContent || '').trim() };
  }

  /**
   * 발행 대화상자를 끝까지 몬다 — browser_evaluate 한 번으로 부를 수 있는 길.
   * 기다림은 페이지의 setTimeout 으로 한다(탭이 보이는 상태여야 한다).
   * plan: {category, categoryNo, categoryParent, tags[], visibility,
   *        date: "2026. 12. 07", hour: "09", minute: "00"}  (date 없으면 즉시 발행)
   */
  async function runDialog(plan, options) {
    var o = options || {};
    var timeout = o.timeoutMs || TIMEOUT.dialogMs;
    var steps = [];
    var tagsMissed = 0;
    var tagDetail = null;
    async function act(step, arg) {
      var r = await editorDialogStep(step, plan, arg == null ? null : arg);
      if (r && r.error) throw new Error(r.error);
      return r;
    }
    async function waitFor(step, arg, ms) {
      var started = Date.now();
      for (;;) {
        var r = await editorDialogStep(step, plan, arg == null ? null : arg);
        if (r && r.error) throw new Error(r.error);
        if (r && r.done) return r;
        if (Date.now() - started > (ms || timeout)) {
          throw new Error(step + ' 단계가 ' + Math.round((ms || timeout) / 1000) + '초 안에 끝나지 않았어요 — 발행하지 않았어요');
        }
        await sleep(TIMEOUT.pollMs);
      }
    }
    await act('open');
    await waitFor('dialog?');
    steps.push('open');
    if (plan.category) {
      await act('menu');
      await waitFor('menu?');
      var pick = await editorDialogStep('pick', plan, null);
      if (pick && pick.error) throw new Error(pick.error);
      await waitFor('picked?');
      steps.push('category');
    }
    if (plan.visibility) {
      await act('visibility');
      await waitFor('visibility?');
      steps.push('visibility');
    }
    if (plan.tags && plan.tags.length) {
      var clean = [];
      for (var q = 0; q < plan.tags.length; q += 1) {
        var name = String(plan.tags[q]).replace(/#/g, '').trim();
        if (name) clean.push(name);
      }
      // 남겨 둘 정보 — 어느 태그가 들어가고 어느 것이 빠졌는지 결과에 남긴다(12-10 "tagsMissed: 10" 재발 방지).
      tagDetail = { input: false, staleRemoved: 0, kept: [], added: [], missed: [] };
      var ready = null;
      // 팝업이 태그 칸을 늦게 그릴 수 있으니 뜰 때까지 기다린다 — 예전엔 즉시 못 찾으면 전부 건너뛰었다.
      for (var w = 0; w < TIMEOUT.tagOpenTries; w += 1) {
        ready = await editorDialogStep('tagReady?', plan, null);
        if (ready && ready.done) break;
        ready = null;
        // 3번에 한 번은 태그 영역을 펴 본다(접혀 있는 팝업 대비)
        if (w % 3 === 2) await editorDialogStep('tagOpen', plan, null);
        await sleep(200);
      }
      tagDetail.input = Boolean(ready);
      if (ready) {
        var pre = await editorDialogStep('tagList', plan, null);
        tagDetail.chipsBefore = pre ? pre.count : 0;
        if (pre && pre.count && pre.missing && !pre.missing.length && !(pre.extra && pre.extra.length)) {
          // 계획한 태그가 이미 전부 달려 있고 다른 칩도 없다 — 지울 필요 없이 그대로 둔다.
          tagDetail.staleRemoved = 0;
        } else {
          // 초안·이전 설정에서 따라온 칩은 이 글의 태그가 아니다 — 지우고 계획한 태그만 넣는다.
          // (칩이 이미 있으면 편집기가 같은 태그를 중복으로 받지 않아 전부 '실패'로 보인다)
          // 지우기는 1번에 1개씩, 3번 연속 줄지 않으면 그만둔다(지워지지 않는 칩이 있다).
          var lastCount = tagDetail.chipsBefore || 0;
          var stall = 0;
          for (var r = 0; r < TIMEOUT.tagResetTries && lastCount > 0 && stall < 3; r += 1) {
            var dropped = await editorDialogStep('tagReset', plan, null);
            if (!dropped || dropped.error) break;
            await sleep(140);
            var now = await editorDialogStep('tagCount?', plan, null);
            var count = now ? now.chips : 0;
            if (count >= lastCount) stall += 1; else stall = 0;
            lastCount = count;
          }
          tagDetail.staleRemoved = Math.max(0, (tagDetail.chipsBefore || 0) - lastCount);
          if (lastCount) tagDetail.staleLeft = lastCount;
        }
      } else {
        tagDetail.missed = clean.slice();
        tagsMissed = clean.length;
      }
      for (var i = 0; ready && i < clean.length; i += 1) {
        var tag = clean[i];
        var put = await editorDialogStep('tag', plan, tag);
        if (put && (put.noInput || put.error)) {
          tagDetail.missed = tagDetail.missed.concat(clean.slice(i));
          tagsMissed += clean.length - i;
          break;
        }
        if (put && put.already) { tagDetail.kept.push(tag); continue; }
        var before = put ? put.before : 0;
        var ok = false;
        var startedTag = Date.now();
        var retries = 0;
        while (Date.now() - startedTag < TIMEOUT.tagPollMs) {
          await sleep(TIMEOUT.tagPollEveryMs);
          var seen = await editorDialogStep('tag?', plan, { tag: tag, before: before });
          if (seen && seen.done) { ok = true; break; }
          // 자동완성이 Enter 를 삼킬 때가 있다 — 1.2초마다 한 번씩 더 눌러 본다.
          if (retries < TIMEOUT.tagRetries && Date.now() - startedTag > (retries + 1) * TIMEOUT.tagRetryEveryMs) {
            retries += 1;
            await editorDialogStep('tagRetry', plan, tag);
          }
        }
        if (ok) { tagDetail.added.push(tag); continue; }
        tagsMissed += 1;
        tagDetail.missed.push(tag);
        await editorDialogStep('tagClear', plan, null);
      }
      // 결과 확인 — 계획에 없는 칩이 남아 있으면 그대로 발행되므로 이름을 남긴다.
      var listed = await editorDialogStep('tagList', plan, null);
      if (listed) {
        tagDetail.chips = listed.count;
        tagDetail.extra = listed.extra;
      }
      steps.push('tags');
    }
    if (plan.date) {
      await act('reserve');
      await waitFor('reserve?');
      var parts = String(plan.date).split('.').map(function (p) { return Number(String(p).trim()); });
      var want = parts[0] * 12 + parts[1];
      var dateNow = await editorDialogStep('date?', plan, null);
      if (!dateNow.done) {
        var opened = false;
        var month = null;
        for (var a = 0; a < 2 && !opened; a += 1) {
          await editorDialogStep('calendar', plan, a);
          for (var t = 0; t < TIMEOUT.calendarOpenTries; t += 1) {
            await sleep(TIMEOUT.calendarPollMs);
            var cal = await editorDialogStep('calendar?', plan, null);
            if (cal && cal.done) { opened = true; month = cal.month; break; }
          }
        }
        if (!opened) throw new Error('예약 날짜 달력이 열리지 않았어요 — 발행하지 않았어요');
        for (var n = 0; n < TIMEOUT.calendarMonthTries && month !== null && month !== want; n += 1) {
          var from = month;
          await editorDialogStep('month', plan, want);
          for (var q = 0; q < TIMEOUT.calendarStepTries; q += 1) {
            await sleep(100);
            var cal2 = await editorDialogStep('calendar?', plan, null);
            if (cal2 && cal2.done && cal2.month !== from) { month = cal2.month; break; }
          }
        }
        if (month !== null && month !== want) throw new Error('예약 날짜 달력을 넘기지 못했어요 — 발행하지 않았어요');
        await act('day', parts[2]);
        await waitFor('date?');
      }
      await act('time');
      await waitFor('time?');
      steps.push('schedule');
    }
    if (o.dryRun) {
      // 발행 단추를 누르지 않고 단계만 돌린다 — 실물 확인용(2026-12-10 실측에서 씀).
      return { ok: true, dryRun: true, steps: steps, tagsMissed: tagsMissed, tagDetail: tagDetail };
    }
    await act('confirm');
    steps.push('confirm');
    return { ok: true, steps: steps, tagsMissed: tagsMissed, tagDetail: tagDetail };
  }

  // ===== api.js =====
  window.__NB = {
    version: VERSION,
    probe: probe,
    dismiss: dismiss,
    modelImages: modelImages,
    allComponents: allComponents,
    titleText: titleText,
    pasteImage: pasteImage,
    uploadBatch: uploadBatch,
    replaceDocument: replaceDocument,
    stage: stageDocument,
    newId: newId,
    dialogOpen: dialogOpen,
    dialogSnapshot: dialogSnapshot,
    dialogStep: editorDialogStep,
    runDialog: runDialog,
    saveDraft: saveDraft
  };
  return VERSION;
})();
