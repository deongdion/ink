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
