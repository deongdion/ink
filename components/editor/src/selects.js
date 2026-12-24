  // -------------------------------------------------------------------
  // 셀렉터 · 문구 · 타임아웃 — 네이버 UI 가 바뀌면 여기부터 본다
  // -------------------------------------------------------------------
  var SELECTORS = {
    frame: 'iframe[name="mainFrame"]',
    root: ['.se-main-container', '.se-canvas', "[class*='editor']"],
    title: '.se-documentTitle',
    inner: "[contenteditable='true']",
    edits: [
      ".se-documentTitle [contenteditable='true']",
      "[class*='documentTitle'] [contenteditable='true']",
      "[class*='documentTitle']",
      "[data-placeholder*='제목']"
    ],
    area: "[contenteditable='true']",
    publish: ["button.publish_btn__v_kS9", "[class*='publish_btn_area'] button"],
    exclude: 'publish_btn__',
    category: "button[aria-label='카테고리 목록 버튼']",
    menu: "[role='menu']",
    tags: [
      "input[placeholder*='태그 입력']",
      "input#tag-input",
      "input[placeholder*='태그']",
      "[class*='tag_area'] input[type='text']",
      "[class*='tag_textarea'] input[type='text']",
      "input[role='combobox'][aria-owns*='autocomplete']"
    ],
    box: "[class*='tag_textarea'], [class*='tag_area']",
    chip: "[class*='tag__'][aria-label], [id^='tag-item-']",
    layers: ["[class*='layer_publish']", "[class*='layer_popup']", "[class*='publish_btn_area']"],
    date: "input[class*='input_date']",
    picker: "[class*='date' i]",
    calendars: ".ui-datepicker, [class*='datepicker' i], [class*='calendar' i]",
    head: ".ui-datepicker-title, [class*='title' i], [class*='header' i], caption",
    cells: "td a, td button, [role='gridcell'] button, [role='gridcell']",
    nav: "a, button",
    popups: ".se-popup-container, [class*='popup' i]",
    alerts: ".se-popup-alert, .se-popup-container",
    notices: "[role='alert'], [role='alertdialog'], .se-popup-alert, [class*='alert' i], [class*='toast' i], [class*='error' i], [class*='warn' i], [class*='invalid' i]",
    buttons: "button",
    clicks: "button, a",
    labels: "label",
    selects: "select"
  };

  var TEXT = {
    cancel: '취소',
    resume: /이어서 작성|작성 중인 글/,
    failure: /업로드|실패|오류|일시적|파일 형식|지원하지 않|최대 .*개|초과/,
    confirm: /^(확인|닫기)$/,
    saves: ['저장', '임시저장'],
    label: /저장/,
    publish: '발행',
    reserve: '예약',
    toggle: ['태그 편집', '태그'],
    hint: /태그 편집/,
    sub: '하위 카테고리',
    next: /next|다음/i,
    prev: /prev|이전/i,
    blocked: /other|disabled|unselectable|prev-month|next-month/i
  };

  var VISIBILITY = { public: '전체공개', neighbor: '이웃공개', mutual: '서로이웃공개', private: '비공개' };

  var TIMEOUT = {
    upload: 90000,
    dialog: 15000,
    window: 6000,
    gap: 1200,
    tries: 3,
    pulls: 40,
    wipes: 40,
    turns: 20,
    cycles: 20,
    months: 24,
    tick: 150,
    tempo: 150,
    pause: 120
  };

  var defaults = {
    soon: 280,
    late: 1200,
    quick: 160,
    slow: 720,
    dwell: 4200,
    chunks: 5,
    keys: 5
  };

  function shown(el) {
    return Boolean(el) && el.offsetParent !== null;
  }
