  // -------------------------------------------------------------------
  // 사진 — 붙여넣기(paste)로 올리고 pstatic 주소가 될 때까지 기다린다
  // -------------------------------------------------------------------
  function paste(base64, mime, fileName) {
    var c = ctx();
    var fd = c.doc, fw = c.win;
    var bin = fw.atob(base64);
    var bytes = new fw.Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
    var blob = new fw.Blob([bytes], { type: mime });
    var editables = [].slice.call(fd.querySelectorAll(SELECTORS.area));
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

  function record(image, key) {
    return {
      src: key || '',
      asked: key || '',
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

  /** 한 장을 붙여넣고 결과를 기다린다 → {image} | {error} */
  async function send(item, name, timeout, before) {
    dismiss();
    var shot = paste(item.base64, item.mime || 'image/png', name);
    if (shot && shot.error) return { error: shot.error };
    var started = Date.now();
    while (Date.now() - started < timeout) {
      await sleep(300);
      var popup = dismiss();
      if (popup && popup.failed) return { error: popup.text || '업로드 거부' };
      var ready = models().filter(function (img) {
        return !before[img.id] && /^https?:\/\/[^/]*pstatic\.net\//.test(img.src || '');
      })[0];
      if (ready) return { image: ready };
    }
    return { error: '업로드가 끝나지 않았어요' };
  }

  /**
   * 사진 여러 장을 붙여넣고, 네이버가 올려 준 주소(pstatic)가 될 때까지 기다린다.
   * items: [{key, base64, mime, name}]  → uploads 기록 배열
   */
  async function upload(items, options) {
    var opts = options || {};
    var timeout = opts.timeout || 60000;
    var out = [];
    for (var i = 0; i < items.length; i += 1) {
      var item = items[i];
      var name = item.name || ('image-' + i + '.png');
      var before = {};
      models().forEach(function (img) { before[img.id] = true; });
      // 네이버가 업로드 열쇠를 가끔 한두 번 거절하거나 답하지 않는다. 늦게 온 앞의 것도 받아 준다.
      // 여기서 겹쳐 올라간 사진은 place() 가 문서를 통째로 갈아 끼우니 글에 남지 않는다.
      var got = null;
      // 한 번 거절되면 바로 다음 것은 요청도 나가지 않고 실패해서, 두 번 거절을 넘기려면 다섯 번이 든다.
      var until = Date.now() + timeout;
      for (var a = 0; a < 5 && !(got && got.image) && Date.now() < until; a += 1) {
        if (a) await sleep(opts.pause || 1500);
        got = await send(item, name, timeout / 3, before);
      }
      out.push(got.image ? record(got.image, item.key) : { src: item.key || '', error: got.error });
    }
    return out;
  }
