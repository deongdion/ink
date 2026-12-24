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
