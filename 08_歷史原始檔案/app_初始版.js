
/*
  Uni-Bean 豆有所應 v1.0
  純前端使用者介面
  不連接 FastAPI、Ollama 或校務資料庫
*/

(() => {
  "use strict";

  // ========== 基礎工具 ==========

  const $ = selector => document.querySelector(selector);

  const $$ = selector => [
    ...document.querySelectorAll(selector)
  ];

  const svg = name => `
    <svg class="ico" aria-hidden="true">
      <use href="#i-${name}"/>
    </svg>
  `;

  function escapeHTML(value) {
    return String(value).replace(/[&<>"']/g, ch => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;"
    }[ch]));
  }

  // 使用新的儲存空間名稱，避免和舊版資料衝突。
  const key = name => "unibean_visual_v2_" + name;

  function read(name, fallback) {
    try {
      const text = localStorage.getItem(key(name));
      return text === null
        ? fallback
        : JSON.parse(text);
    } catch {
      return fallback;
    }
  }

  function write(name, value) {
    try {
      localStorage.setItem(
        key(name),
        JSON.stringify(value)
      );
    } catch {
      // 即使瀏覽器不允許本機儲存，也不中斷操作。
    }
  }

  // ========== 介面狀態 ==========

  const demoChats = [
    {
      id: "demo",
      title: "成績單申請（示意）",
      questions: [
        "我想申請成績單，該怎麼辦？"
      ]
    }
  ];

  const state = {
    page: "home",

    role: read("role", "student"),

    chats: read("chats", demoChats),

    active: read("active", "demo"),

    favorites: read("favorites", []),

    feedback: read("feedback", []),

    month: new Date(
      new Date().getFullYear(),
      new Date().getMonth(),
      1
    ),

    officeFilter: "all"
  };

  if (!Array.isArray(state.chats)) {
    state.chats = demoChats;
  }

  if (!Array.isArray(state.favorites)) {
    state.favorites = [];
  }

  if (!Array.isArray(state.feedback)) {
    state.feedback = [];
  }

  if (!state.chats.some(c => c.id === state.active)) {
    state.active = state.chats[0]?.id || null;
  }

  function save() {
    write("role", state.role);
    write("chats", state.chats);
    write("active", state.active);
    write("favorites", state.favorites);
    write("feedback", state.feedback);
  }

  // ========== 通知提示 ==========

  let toastTimer;

  function toast(message) {
    const box = $("#toast");

    box.textContent = message;
    box.classList.add("show");

    clearTimeout(toastTimer);

    toastTimer = setTimeout(() => {
      box.classList.remove("show");
    }, 2700);
  }

  // ========== 導覽與抽屜 ==========

  function closePanels() {
    $("#sidebar").classList.remove("open");
    $("#sidebarShade").hidden = true;

    $("#chatLayout").classList.remove(
      "history-open",
      "sources-open"
    );

    $("#sourceShade").hidden = true;
    $("#quickMenu").hidden = true;

    $("#quickButton").setAttribute(
      "aria-expanded",
      "false"
    );
  }

  function navigate(page) {
    if (!$("#page-" + page)) return;

    state.page = page;

    $$(".page").forEach(element => {
      element.classList.toggle(
        "active",
        element.id === "page-" + page
      );
    });

    $$("[data-page]").forEach(element => {
      element.classList.toggle(
        "active",
        element.dataset.page === page &&
        !element.dataset.history
      );
    });

    document.body.classList.toggle(
      "chat-active",
      page === "chat"
    );

    $("#quickWrap").classList.toggle(
      "chat-quick",
      page === "chat"
    );

    closePanels();

    if (page === "chat") {
      renderHistory();
      renderChat();
    }

    if (page === "space") renderFavorites();
    if (page === "feedback") renderFeedback();
    if (page === "offices") renderOffices();
    if (page === "map") renderMap();

    $("#main").scrollTop = 0;
  }

  // ========== 聊天紀錄 ==========

  function activeChat() {
    return state.chats.find(
      chat => chat.id === state.active
    );
  }

  function newChat() {
    const chat = {
      id:
        "chat_" +
        Date.now() +
        "_" +
        Math.random().toString(36).slice(2, 6),

      title: "新對話",
      questions: []
    };

    state.chats.unshift(chat);
    state.active = chat.id;

    save();
    navigate("chat");

    $("#chatInput").focus();
  }

  function ask(raw) {
    const question = String(raw || "").trim();

    if (!question) return;

    if (!activeChat()) newChat();

    const chat = activeChat();

    if (!chat.questions.length) {
      chat.title = question.slice(0, 24);
    }

    chat.questions.push(question);

    state.chats = [
      chat,
      ...state.chats.filter(c => c.id !== chat.id)
    ];

    save();
    navigate("chat");

    toast("目前顯示示範回答，尚未連線 AI");
  }

  // ========== 前端示範回答 ==========

  function demoAnswer(question) {

    if (/成績單|在學證明|證明文件|申請文件/.test(question)) {
      return {
        summary:
          "申請成績單前，建議先確認自己是在校生或畢業校友，再依學校公告的正式流程辦理。",

        steps: [
          "確認申請身分：在校生與畢業校友的方式可能不同。",
          "查看申請方式：確認文件、申請管道及所需費用。",
          "提交申請：備妥資料後，依最新公告完成辦理。"
        ],

        tip:
          "申請費用、領取方式及辦理時間，仍以學校最新公告為準。",

        next: [
          "申請費用是多少？",
          "畢業校友如何申請？"
        ]
      };
    }

    if (/畢業|學分|門檻/.test(question)) {
      return {
        summary:
          "畢業條件可能依入學年度、學制和系所而不同。這個展示版無法核對個人的已修學分。",

        steps: [
          "確認入學年度與系所。",
          "查閱對應版本的修業與畢業規定。",
          "需要個人剩餘學分時，使用學校授權的查詢管道。"
        ],

        tip:
          "此處不是畢業資格審核，不能認定你還差幾學分。",

        next: [
          "英文畢業門檻怎麼查？",
          "學分抵免怎麼申請？"
        ]
      };
    }

    if (/選課|課程|加退選/.test(question)) {
      return {
        summary:
          "選課與加退選流程可能隨學期調整，應查看當學期正式選課公告。",

        steps: [
          "確認當學期的選課時間。",
          "查閱課程限制與先修條件。",
          "依學校選課系統辦理並核對結果。"
        ],

        tip:
          "展示版沒有即時選課時段或教師課表。",

        next: [
          "加退選流程怎麼查？",
          "課程大綱在哪裡？"
        ]
      };
    }

    if (/獎|助學金|補助/.test(question)) {
      return {
        summary:
          "不同獎助學金各有資格、申請日期和文件要求，應以承辦單位公告為準。",

        steps: [
          "確認符合的獎助學金類別。",
          "查看資格、期限與應備文件。",
          "依官方公告提交申請並留意結果。"
        ],

        tip:
          "展示版無法判斷個人是否符合申請資格。",

        next: [
          "獎助學金文件有哪些？",
          "要找哪個承辦單位？"
        ]
      };
    }

    return {
      summary:
        "目前為 Uni-Bean 使用者端展示版，尚未連接校務文件或 AI，因此無法核實這個問題的答案。",

      steps: [
        "確認查詢項目及適用身分。",
        "正式系統會檢索校務規章與公告。",
        "若沒有可靠依據，應向學校承辦單位確認。"
      ],

      tip:
        "以下僅為介面示例，不是經過校方核實的答覆。",

      next: [
        "成績單怎麼申請？",
        "畢業學分要怎麼查？"
      ]
    };
  }

  // ========== 顯示聊天紀錄 ==========

  function renderHistory() {
    const keyword = $("#historySearch").value
      .trim()
      .toLowerCase();

    const chats = state.chats.filter(
      chat => chat.title
        .toLowerCase()
        .includes(keyword)
    );

    $("#historyList").innerHTML = `
      <div class="history-group">
        最近對話
      </div>

      ${
        chats.length
          ? chats.map(chat => `
            <button
              class="history-item
                ${chat.id === state.active ? "active" : ""}"
              data-chat-id="${escapeHTML(chat.id)}">

              ${svg("chat")}

              <span>
                ${escapeHTML(chat.title)}
              </span>
            </button>
          `).join("")
          : `<div class="empty">
               尚無符合的對話
             </div>`
      }
    `;
  }

  // ========== AI 聊天卡片 ==========

  function renderChat() {
    const chat = activeChat();
    const target = $("#chatFeed");

    // 新聊天首頁
    if (!chat?.questions?.length) {
      target.innerHTML = `
        <div class="chat-empty">

          <img src="images/logo-mascot.png"
               alt="Uni-Bean 吉祥物">

          <h2>今天想問什麼校務問題？</h2>

          <p>
            輸入問題，體驗 Uni-Bean
            的回答卡片與官方來源配置。
          </p>

          <div class="follow-chips">

            <button data-ask="成績單要怎麼申請？">
              成績單申請
            </button>

            <button data-ask="畢業學分怎麼查？">
              畢業與學分
            </button>

            <button data-ask="選課時間怎麼查？">
              選課資訊
            </button>
          </div>
        </div>
      `;

      return;
    }

    target.innerHTML = chat.questions.map(
      (question, index) => {

        const result = demoAnswer(question);
        const saved = state.favorites.includes(question);

        return `
          <div class="user-line">
            <p>${escapeHTML(question)}</p>
          </div>

          <article class="reply">

            <div class="reply-heading">

              <div class="assistant-identity">
                <span class="reply-avatar">
                  <img src="images/logo-mascot.png"
                       alt="">
                </span>
                Uni-Bean 豆豆
              </div>

              <span class="verify">
                ⓘ 示範・未核實
              </span>
            </div>

            <p class="reply-summary">
              ${escapeHTML(result.summary)}
            </p>

            <hr class="reply-hr">

            <h3 class="reply-subtitle">
              ${svg("grid")}
              辦理步驟
            </h3>

            <ol class="steps">
              ${
                result.steps.map(
                  (step, n) => `
                    <li>
                      <span class="step-dot">
                        ${n + 1}
                      </span>

                      <span>
                        ${escapeHTML(step)}
                      </span>
                    </li>
                  `
                ).join("")
              }
            </ol>

            <div class="reply-tip">
              <b>重點提醒：</b>
              ${escapeHTML(result.tip)}
            </div>

            <button class="source-preview"
                    data-open-sources>

              ${svg("book")}

              <span>
                <b>官方來源（示範面板）</b>
                <br>
                <small>
                  未連線正式文件・點擊預覽來源面板
                </small>
              </span>

              ${svg("chevron")}
            </button>

            <div class="reply-actions">

              <button data-favorite="${index}">
                ${svg("bookmark")}
                ${saved ? "已收藏" : "收藏"}
              </button>

              <button data-speak="${index}">
                ${svg("volume")}
                朗讀
              </button>

              <button data-copy="${index}">
                ${svg("copy")}
                複製
              </button>

              <button data-page="feedback">
                ${svg("feedback")}
                意見回饋
              </button>
            </div>

          </article>

          <div>
            <div class="follow-title">
              ✦ 你可能還想問
            </div>

            <div class="follow-chips">
              ${
                result.next.map(next => `
                  <button
                    data-ask="${escapeHTML(next)}">

                    ${escapeHTML(next)}
                  </button>
                `).join("")
              }
            </div>
          </div>
        `;
      }
    ).join("");

    target.scrollTop = target.scrollHeight;
  }

  // ========== 收藏 ==========

  function renderFavorites() {
    const box = $("#favoritesList");

    box.innerHTML = state.favorites.length
      ? state.favorites.map(
        (question, index) => `
          <div class="saved-item">

            <span>
              ${escapeHTML(question)}
            </span>

            <div>
              <button
                data-ask="${escapeHTML(question)}">
                提問
              </button>

              <button data-remove-favorite="${index}">
                移除
              </button>
            </div>
          </div>
        `
      ).join("")
      : `
        <div class="empty">
          目前還沒有收藏；
          可在回答卡片點選收藏。
        </div>
      `;
  }

  // ========== 行政資訊 ==========

  const offices = [
    {
      name: "教務相關單位",
      type: "admin",
      desc: "成績、學籍、選課與證明文件。",
      q: "成績單要向哪個單位申請？"
    },
    {
      name: "學生事務相關單位",
      type: "admin",
      desc: "學生生活、獎助學金與輔導服務。",
      q: "獎助學金的資訊要去哪裡查？"
    },
    {
      name: "總務相關單位",
      type: "admin",
      desc: "校園設備、環境與行政服務。",
      q: "校園設備有問題要找誰？"
    },
    {
      name: "資訊服務相關單位",
      type: "admin",
      desc: "校園資訊系統與帳號協助。",
      q: "學校資訊系統無法登入怎麼辦？"
    },
    {
      name: "圖書館",
      type: "admin",
      desc: "借閱規定、館藏與學術資料。",
      q: "圖書館借閱規定怎麼查？"
    },
    {
      name: "系所與學院",
      type: "academic",
      desc: "系所課程、教師與修業規定。",
      q: "系所畢業門檻要去哪裡查？"
    }
  ];

  function renderOffices() {
    const keyword = $("#officeSearch").value.toLowerCase();

    const found = offices.filter(office => {
      return (
        state.officeFilter === "all" ||
        state.officeFilter === office.type
      ) && (
        office.name + office.desc
      ).toLowerCase().includes(keyword);
    });

    $("#officeGrid").innerHTML = found.length
      ? found.map(office => `
          <article class="office-card">

            ${svg("building")}

            <strong>
              ${escapeHTML(office.name)}
            </strong>

            <p>
              ${escapeHTML(office.desc)}
            </p>

            <span class="tag green">
              資料尚未串接
            </span>

            <button
              data-ask="${escapeHTML(office.q)}">
              向豆豆提問
            </button>

          </article>
        `).join("")
      : `
        <div class="empty">
          目前沒有符合的分類
        </div>
      `;
  }

  // ========== 校園示意地圖 ==========

  function renderMap() {
    const keyword = $("#mapSearch").value.trim();

    const list = [
      "校園區域 A",
      "校園區域 B",
      "校園區域 C"
    ].filter(name => name.includes(keyword));

    $("#mapList").innerHTML = list.length
      ? list.map(name => `
          <button data-demo>
            📍 ${name}（示意）
          </button>
        `).join("")
      : `
        <div class="empty">
          沒有符合的示意地點
        </div>
      `;
  }

  // ========== 回饋 ==========

  function renderFeedback() {
    $("#feedbackList").innerHTML = state.feedback.length
      ? state.feedback.map(item => `
          <div class="feedback-record">
            <b>${escapeHTML(item.type)}</b>

            <p>
              ${escapeHTML(item.text)}
            </p>

            <small>
              ${escapeHTML(item.date)}
              ｜本機紀錄，未送交管理端
            </small>
          </div>
        `).join("")
      : `
        <div class="empty">
          還沒有本機回饋紀錄
        </div>
      `;
  }

  // ========== 行事曆 ==========

  function renderCalendar() {
    const year = state.month.getFullYear();
    const month = state.month.getMonth();

    const first = new Date(year, month, 1).getDay();
    const max = new Date(year, month + 1, 0).getDate();
    const today = new Date();

    $("#monthLabel").textContent =
      `${year} 年 ${month + 1} 月（示意）`;

    let html = [
      "日", "一", "二", "三", "四", "五", "六"
    ].map(day => `
      <span class="weekday">
        ${day}
      </span>
    `).join("");

    html += "<span></span>".repeat(first);

    for (let day = 1; day <= max; day++) {
      const isToday =
        today.getFullYear() === year &&
        today.getMonth() === month &&
        today.getDate() === day;

      html += `
        <button class="${isToday ? "today" : ""}"
                data-demo>
          ${day}
        </button>
      `;
    }

    $("#monthGrid").innerHTML = html;
  }

  // ========== 官方來源抽屜 ==========

  function showSources(open) {
    $("#chatLayout").classList.toggle(
      "sources-open",
      open
    );

    $("#sourceShade").hidden = !open;
  }

  // ========== 複製、朗讀 ==========

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      toast("已複製文字");
    } catch {
      const textarea = document.createElement("textarea");
      textarea.value = text;

      document.body.appendChild(textarea);
      textarea.select();

      const success = document.execCommand("copy");
      textarea.remove();

      toast(
        success
          ? "已複製文字"
          : "請手動複製內容"
      );
    }
  }

  function speak(text) {
    if (!window.speechSynthesis) {
      toast("瀏覽器不支援朗讀");
      return;
    }

    window.speechSynthesis.cancel();

    const utterance =
      new SpeechSynthesisUtterance(text);

    utterance.lang = "zh-TW";

    window.speechSynthesis.speak(utterance);

    toast("正在朗讀示範文字");
  }

  function changeRole(role) {
    state.role = role;

    $("#roleSelect").value = role;
    $("#spaceRole").value = role;

    save();

    toast("已更新身分偏好（不限跨身分提問）");
  }

  // ========== 動態按鈕事件 ==========

  document.addEventListener("click", event => {

    // 切換頁面
    const pageButton =
      event.target.closest("[data-page]");

    if (pageButton) {
      navigate(pageButton.dataset.page);

      if (
        pageButton.dataset.history === "1" &&
        innerWidth <= 820
      ) {
        $("#chatLayout").classList.add("history-open");
      }

      return;
    }

    // 快捷提問
    const askButton =
      event.target.closest("[data-ask]");

    if (askButton) {
      ask(askButton.dataset.ask);
      return;
    }

    // 開啟歷史紀錄
    const historyButton =
      event.target.closest("[data-chat-id]");

    if (historyButton) {
      state.active = historyButton.dataset.chatId;

      save();
      navigate("chat");

      return;
    }

    // 收藏與取消收藏
    const favoriteButton =
      event.target.closest("[data-favorite]");

    if (favoriteButton) {
      const index = Number(
        favoriteButton.dataset.favorite
      );

      const question =
        activeChat()?.questions[index];

      if (!question) return;

      if (state.favorites.includes(question)) {
        state.favorites = state.favorites.filter(
          item => item !== question
        );

        toast("已取消收藏");
      } else {
        state.favorites.unshift(question);
        toast("已儲存到本機收藏");
      }

      save();
      renderChat();
      renderFavorites();

      return;
    }

    // 移除收藏
    const removeButton =
      event.target.closest("[data-remove-favorite]");

    if (removeButton) {
      state.favorites.splice(
        Number(removeButton.dataset.removeFavorite),
        1
      );

      save();
      renderFavorites();

      toast("已移除收藏");
      return;
    }

    // 語音朗讀
    const speakButton =
      event.target.closest("[data-speak]");

    if (speakButton) {
      const question =
        activeChat()?.questions[
          Number(speakButton.dataset.speak)
        ];

      if (question) {
        speak(demoAnswer(question).summary);
      }

      return;
    }

    // 複製
    const copyButton =
      event.target.closest("[data-copy]");

    if (copyButton) {
      const question =
        activeChat()?.questions[
          Number(copyButton.dataset.copy)
        ];

      if (question) {
        const result = demoAnswer(question);

        const text = [
          question,
          result.summary,
          ...result.steps.map(
            (step, i) => `${i + 1}. ${step}`
          ),
          "示範資料，尚未核實"
        ].join("\n");

        copyText(text);
      }

      return;
    }

    // 開啟來源
    if (event.target.closest("[data-open-sources]")) {
      showSources(true);
      return;
    }

    // 行政資訊分類
    const filterButton =
      event.target.closest("[data-filter]");

    if (filterButton) {
      state.officeFilter = filterButton.dataset.filter;

      $$("[data-filter]").forEach(button => {
        button.classList.toggle(
          "active",
          button === filterButton
        );
      });

      renderOffices();
      return;
    }

    // 示範資料按鈕
    if (event.target.closest("[data-demo]")) {
      toast("此為示意內容，未串接校務資料");
    }
  });

  // ========== 表單與固定按鈕 ==========

  $("#heroForm").addEventListener("submit", event => {
    event.preventDefault();

    ask($("#heroInput").value);
    $("#heroInput").value = "";
  });

  $("#chatForm").addEventListener("submit", event => {
    event.preventDefault();

    ask($("#chatInput").value);
    $("#chatInput").value = "";
    $("#chatInput").style.height = "auto";
  });

  // Enter 送出；Shift + Enter 換行
  $("#chatInput").addEventListener("keydown", event => {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.isComposing
    ) {
      event.preventDefault();
      $("#chatForm").requestSubmit();
    }
  });

  // 多行輸入框自動調整高度
  $("#chatInput").addEventListener("input", () => {
    const textarea = $("#chatInput");

    textarea.style.height = "auto";
    textarea.style.height =
      Math.min(textarea.scrollHeight, 125) + "px";
  });

  // 新對話
  $("#newChat").addEventListener("click", newChat);

  // 搜尋歷史、行政單位與地點
  $("#historySearch").addEventListener(
    "input",
    renderHistory
  );

  $("#officeSearch").addEventListener(
    "input",
    renderOffices
  );

  $("#mapSearch").addEventListener(
    "input",
    renderMap
  );

  // 清除目前對話
  $("#clearChat").addEventListener("click", () => {
    const chat = activeChat();

    if (!chat) return;

    if (confirm("確定清除目前對話內容？")) {
      chat.questions = [];

      save();
      renderHistory();
      renderChat();

      toast("已清除目前對話");
    }
  });

  // 開啟與關閉來源欄
  $("#toggleSources").addEventListener("click", () => {
    showSources(
      !$("#chatLayout").classList.contains(
        "sources-open"
      )
    );
  });

  $("#closeSources").addEventListener("click", () => {
    showSources(false);
  });

  $("#sourceShade").addEventListener("click", () => {
    showSources(false);
  });

  // 手機聊天紀錄
  $("#historyToggle").addEventListener("click", () => {
    $("#chatLayout").classList.toggle("history-open");
  });

  // 手機側邊導覽
  $("#menuToggle").addEventListener("click", () => {
    $("#sidebar").classList.add("open");
    $("#sidebarShade").hidden = false;
  });

  $("#sidebarShade").addEventListener(
    "click",
    closePanels
  );

  // 通知
  $("#notify").addEventListener("click", () => {
    toast("通知尚未串接");
  });

  // 身分偏好
  $("#roleSelect").addEventListener("change", event => {
    changeRole(event.target.value);
  });

  $("#spaceRole").addEventListener("change", event => {
    changeRole(event.target.value);
  });

  // 切換月份
  $("#prevMonth").addEventListener("click", () => {
    state.month = new Date(
      state.month.getFullYear(),
      state.month.getMonth() - 1,
      1
    );

    renderCalendar();
  });

  $("#nextMonth").addEventListener("click", () => {
    state.month = new Date(
      state.month.getFullYear(),
      state.month.getMonth() + 1,
      1
    );

    renderCalendar();
  });

  // 豆豆快捷選單
  $("#quickButton").addEventListener("click", () => {
    const menu = $("#quickMenu");

    menu.hidden = !menu.hidden;

    $("#quickButton").setAttribute(
      "aria-expanded",
      String(!menu.hidden)
    );
  });

  $("#quickSearch").addEventListener("click", () => {
    navigate("home");
    $("#heroInput").focus();
  });

  // 本機回饋
  $("#feedbackForm").addEventListener("submit", event => {
    event.preventDefault();

    const text = $("#feedbackText").value.trim();

    if (!text) return;

    state.feedback.unshift({
      type: $("#feedbackType").value,
      text,
      date: new Date().toLocaleString("zh-TW")
    });

    save();

    $("#feedbackText").value = "";
    renderFeedback();

    toast("回饋僅儲存本機，尚未送交校方");
  });

  // Esc 關閉各面板
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      closePanels();
    }
  });

  // ========== 初始化 ==========

  $("#roleSelect").value = state.role;
  $("#spaceRole").value = state.role;

  renderCalendar();
  renderHistory();
  renderChat();
  renderFavorites();
  renderFeedback();
  renderOffices();
  renderMap();

})();
