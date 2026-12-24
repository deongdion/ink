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
