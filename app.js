
/*
  Uni-Bean 豆有所應 v1.0
  保留原本介面與互動操作，增加官方網站 FastAPI 串接
  公開資訊檢索 + 來源標註，無證據時不使用示範答案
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
  const key = name => "unibean_official_v3_" + name;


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

  const demoChats = []; // 不再預載假的回答。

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

    officeFilter: "all",
    fontSize: read("fontSize", "normal"),
    reducedMotion: read("reducedMotion", false),
    offices: Array.isArray(window.UNIBEAN_DIRECTORY) ? window.UNIBEAN_DIRECTORY : [],
    notices: [],
    apiOnline: false,
    apiBase: (window.UNIBEAN_API_BASE || "").replace(/\/$/, "")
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
    write("fontSize", state.fontSize);
    write("reducedMotion", state.reducedMotion);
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

  // ========== 身分別推薦問題（右上角下拉切換） ==========

  const ROLE_GUIDE = {
    student: { label: "在校學生", hint: "選課、證明文件、轉系與休復學",
      questions: ["在校生如何申請成績單？", "選課時間怎麼查？", "我從資工系想轉入事資系，需要準備什麼文件？", "休學要怎麼辦理？"] },
    new: { label: "新生", hint: "註冊、宿舍、交通與認識大同",
      questions: ["新生註冊須知在哪裡？", "學生宿舍怎麼申請？", "怎麼到大同大學？", "大同大學有哪些特色？"] },
    alumni: { label: "畢業校友", hint: "校友成績單、證明文件與校友會",
      questions: ["畢業校友如何申請成績單？", "委託他人代辦證明文件需要什麼？", "大同校友會網站在哪裡？", "教務處官網在哪裡？"] },
    teacher: { label: "教職員", hint: "行政單位入口與教務資訊",
      questions: ["教務處官網在哪裡？", "人事室官網在哪裡？", "選課時間怎麼查？", "大同大學有哪些特色？"] },
    parent: { label: "家長", hint: "學雜費、獎助學金、住宿與休學",
      questions: ["學雜費怎麼繳？", "獎助學金怎麼申請？", "學生宿舍怎麼申請？", "休學要怎麼辦理？"] },
    visitor: { label: "訪客", hint: "交通方式、學校特色與系所網站",
      questions: ["怎麼到大同大學？", "大同大學有哪些特色？", "事資系官網在哪裡？", "大同大學有哪些學院系所？"] }
  };

  function renderRoleRecommend() {
    const guide = ROLE_GUIDE[state.role] || ROLE_GUIDE.visitor;
    $("#roleHint").textContent = `${guide.label}常用：${guide.hint}`;
    $("#roleRecommendList").innerHTML = guide.questions.map(q =>
      `<button type="button" data-ask="${escapeHTML(q)}">${escapeHTML(q)}</button>`).join("");
  }

  // 公告來源類別：顯示中文，不直接露出程式代碼。
  const SOURCE_LABELS = { academic: "學術單位", admin: "行政單位", campus: "校園資訊", student_service: "學生服務" };
  const sourceLabel = label => SOURCE_LABELS[label] || label || "校方";

  // 匿名事件：只送事件種類、身分與主題，不送輸入內容；失敗時不影響操作。
  function track(event, topic = "none") {
    if (!state.apiOnline) return;
    try {
      fetch(state.apiBase + "/api/usage/event", {
        method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ event, role: state.role, topic })
      }).catch(() => {});
    } catch { /* 統計失敗不影響使用 */ }
  }

  // ========== 官方網站 API ========== 

  async function api(path, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), options.timeout || 28000);
    try {
      const response = await fetch(state.apiBase + path, {
        ...options, timeout: undefined, signal: controller.signal,
        headers: { "Content-Type": "application/json", ...(options.headers || {}) }
      });
      if (!response.ok) throw new Error(`API HTTP ${response.status}`);
      return await response.json();
    } finally { clearTimeout(timeout); }
  }

  function displayStatus(online, documents = 0, mode = "官方檢索模式") {
    state.apiOnline = online;
    $("#liveBadge").textContent = online ? "已連線" : "暫時無法連線，問答功能受限";
    $("#liveBadge").classList.toggle("offline", !online);
    $("#liveBadge").hidden = online;
    $("#campusDataState").textContent = online ? `${documents} 筆公開資料` : "連線失敗";
    $("#campusAiState").textContent = mode;
    $("#chatMode").textContent = mode;
  }

  async function loadOfficialData(fresh = false) {
    try {
      const health = await api("/api/health", {timeout: 8000});
      displayStatus(true, health.documents || 0, "官方資料檢索");
      const [announcements, offices] = await Promise.all([
        api(`/api/official/announcements?limit=9${fresh ? "&fresh=true" : ""}`, {timeout: 130000}),
        api("/api/official/offices", {timeout: 12000})
      ]);
      state.notices = Array.isArray(announcements.items) ? announcements.items : [];
      state.offices = Array.isArray(offices.items) && offices.items.length
        ? offices.items : (window.UNIBEAN_DIRECTORY || []);
      const sync = announcements.sync || {};
      const count = sync.count ?? health.documents ?? 0;
      const hasErrors = Array.isArray(sync.errors) && sync.errors.length > 0;
      const statusText = sync.status === "updated"
        ? (hasErrors ? "部分校網取得成功" : "校網資料已更新")
        : sync.status === "cached"
          ? (hasErrors ? "快取資料・先前同步有錯誤" : "顯示快取資料")
          : sync.status === "updating" ? "其他同步作業執行中"
          : "校網同步失敗・顯示既有資料";
      $("#campusNoticeState").textContent = statusText;
      $("#campusDataState").textContent = `${count} 筆資料`;
      renderNotices(); renderNotifications(); renderOffices();
      if (fresh) toast(statusText);
    } catch (error) {
      displayStatus(false, 0, "後端未連線");
      $("#campusNoticeState").textContent = "資料暫不可用";
      renderNotices(); renderNotifications(); renderOffices();
      if (fresh) toast("更新失敗：請先啟動本機 FastAPI");
    }
  }

  function renderNotices() {
    const list = $("#officialNotices");
    if (!state.notices.length) {
      list.innerHTML = `<p class="subtle">尚未取得公告。請確認 FastAPI 已啟動與校方網站可連線。
        <a href="https://www.ttu.edu.tw/" target="_blank" rel="noopener noreferrer">直接查看大同大學官網</a></p>`;
      return;
    }
    list.innerHTML = state.notices.slice(0, 6).map(item => {
      if (!officialUrl(item.url)) return "";
      return `<a class="official-notice" href="${escapeHTML(item.url)}" target="_blank" rel="noopener noreferrer">
        <span class="tag green">${escapeHTML(sourceLabel(item.label))}</span>
        <span class="notice-name">${escapeHTML(item.title)}</span>
        <time>${escapeHTML(item.date || "日期未提供")}</time>
      </a>`;
    }).join("");
  }

  function renderNotifications() {
    const panel = $("#notificationItems");
    const items = state.notices.filter(n => officialUrl(n.url)).slice(0, 5);
    panel.innerHTML = items.length ? items.map(n => `
      <a class="notice-pop-item" href="${escapeHTML(n.url)}" target="_blank" rel="noopener noreferrer">
        <strong>${escapeHTML(n.title || "校方公告")}</strong>
        <small>${escapeHTML(n.date || "日期未提供")} · ${escapeHTML(sourceLabel(n.label) || "大同大學")}</small>
      </a>`).join("") : `<p class="notice-pop-empty">目前沒有可顯示的公告。可直接前往校方官方網站查看。</p>`;
  }

  function officialUrl(raw) {
    try {
      const url = new URL(raw);
      return url.protocol === "https:" &&
        (url.hostname === "ttu.edu.tw" || url.hostname.endsWith(".ttu.edu.tw") || url.hostname === "www.ttualumni.org.tw");
    } catch { return false; }
  }

  function currentAnswer(index) {
    return activeChat()?.answers?.[index] || {
      summary: "正在查詢大同大學公開網站，請稍候…",
      steps: [], next: [], sources: [], tip: "僅顯示可取得來源的公開資料。",
      status: "pending"
    };
  }

  function briefAnswerText(result) {
    return [result.summary, ...(result.keyPoints || []).map(point => `• ${point}`), result.notice || ""]
      .filter(Boolean).join("\n");
  }

  async function requestAnswer(chat, index, question) {
    try {
      const data = await api("/api/chat", {
        method: "POST", timeout: 90000,
        body: JSON.stringify({ question, role: state.role, lang: "zh-TW",
          context: chat.questions.slice(Math.max(0, index - 4), index)
            .map((previous, offset) => ({
              question: previous,
              topic: chat.answers?.[Math.max(0, index - 4) + offset]?.topic || ""
            })) })
      });
      const sources = (Array.isArray(data.sources) ? data.sources : []).filter(s => officialUrl(s.url));
      const result = {
        summary: String(data.summary || data.answer || "無可顯示的回答").slice(0, 2500),
        keyPoints: Array.isArray(data.key_points) ? data.key_points : [],
        details: String(data.details || ""),
        notice: String(data.notice || ""),
        presentationVersion: Number(data.presentation_version || 1),
        steps: Array.isArray(data.steps) ? data.steps.slice(0, 6) : [],
        next: Array.isArray(data.next) ? data.next.slice(0, 3) : [],
        tip: String(data.tip || "請以原始官方公告為準。"),
        status: String(data.status || "official_retrieval"),
        evidenceStatus: String(data.evidence_status || ""),
        topic: String(data.topic || "unknown"), sources
      };
      chat.answers ||= [];
      chat.answers[index] = result;
    } catch (error) {
      chat.answers ||= [];
      chat.answers[index] = {
        summary: "目前無法取得正式校務資料，請啟動 Uni-Bean FastAPI 後端並檢查校網連線。",
        steps: [], next: [], sources: [], status: "offline",
        tip: "未連線時不顯示示範或猜測的校務答案。"
      };
    }
    save();
    if (state.page === "chat" && state.active === chat.id) {
      renderChat(); renderSources(index);
    }
  }

  const answerRequests = new Set();
  async function retryAnswer(index) {
    const chat = activeChat();
    if (!chat || !chat.questions[index] || answerRequests.has(chat.id + ':' + index)) return;
    const key = chat.id + ':' + index;
    answerRequests.add(key);
    chat.answers ||= [];
    chat.answers[index] = null;
    renderChat();
    toast("正在重新查詢官方公開資料…");
    try { await requestAnswer(chat, index, chat.questions[index]); }
    finally { answerRequests.delete(key); }
  }

  // 文字大小三段：標準 16px、中 18px、大 20px
  const FONT_SIZES = { normal: "標準字體（16px）", medium: "中字體（18px）", large: "大字體（20px）" };

  function applyPreferences() {
    document.documentElement.dataset.fontSize = FONT_SIZES[state.fontSize] ? state.fontSize : "normal";
    document.documentElement.classList.toggle("reduced-motion", Boolean(state.reducedMotion));
  }

  function syncPreferences() {
    $("#prefRole").value = state.role;
    $("#prefFontSize").value = FONT_SIZES[state.fontSize] ? state.fontSize : "normal";
    $("#prefReducedMotion").checked = !!state.reducedMotion;
  }

  function renderSources(index = null) {
    const chat = activeChat();
    const idx = index === null ? ((chat?.questions?.length || 1) - 1) : index;
    const answer = chat?.answers?.[idx];
    const sources = (answer?.sources || []).filter(s => officialUrl(s.url));
    $("#sourceContent").innerHTML = sources.length
      ? sources.map((s, n) => `<div class="source-document">
          <h3>${svg("book")} ${n+1}. ${escapeHTML(s.title || "官方文件")}</h3>
          <p>單位：${escapeHTML(s.unit || "大同大學")}</p>
          <p>公告日期：${escapeHTML(s.date || "校網未提供")}</p>
          ${s.excerpt ? `<p>${escapeHTML(s.excerpt)}</p>` : ""}
          <a href="${escapeHTML(s.url)}" target="_blank" rel="noopener noreferrer">開啟官方原文 ↗</a>
        </div>`).join("") + `<p class="source-note">資訊可能更新，請以原始校方網站為準。</p>`
      : `<p class="source-note">此題目前沒有可引用的官方公開來源。請改用更明確的問題，或從「行政資訊」進入官方網站。</p>`;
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
    syncSourcesControl();
    $("#notificationPanel").hidden = true;
    $("#notify").setAttribute("aria-expanded", "false");

  }

  const PAGE_META = {
    home: ["首頁", "選擇身分，或直接輸入你的校務問題"],
    chat: ["AI 校務問答", "依官方公開資料回答，附引用來源"],
    offices: ["行政資訊", "行政處室、系所與學生服務入口"],
    map: ["校園導航", "規劃前往大同大學的交通路線"],
    space: ["我的空間", "收藏的回答與最近的對話"],
    history: ["聊天紀錄", "瀏覽、搜尋或繼續之前的對話"],
    preferences: ["偏好設定", "身分、字體大小與顯示方式"],
    feedback: ["我的回饋", "查看意見回饋的處理進度"],
    about: ["關於 Uni-Bean", "系統介紹與資料說明"]
  };

  function navigate(page) {
    if (!$("#page-" + page)) return;

    state.page = page;
    const meta = PAGE_META[page] || PAGE_META.home;
    $("#headerPageTitle").textContent = meta[0];
    $("#headerPageSub").textContent = meta[1];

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


    closePanels();

    if (page === "chat") {
      renderHistory();
      renderChat();
    }

    if (page === "space") { renderFavorites(); renderSpaceRecent(); }
    if (page === "history") renderHistoryPage();
    if (page === "preferences") syncPreferences();
    if (page === "feedback") { renderFeedback();
      state.feedback.slice(0, 12).forEach((item,index)=>{if(item.token) updateFeedback(index, true);});
    }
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
      questions: [],
      updatedAt: Date.now()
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
    if (!chat.questions.length) chat.title = question.slice(0, 24);
    chat.questions.push(question);
    chat.answers ||= [];
    chat.updatedAt = Date.now();
    const index = chat.questions.length - 1;
    state.chats = [chat, ...state.chats.filter(c => c.id !== chat.id)];
    save(); navigate("chat");
    requestAnswer(chat, index, question);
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

  // ========== 聊天紀錄頁 ==========

  function chatTime(ts) {
    if (!ts) return "較早的對話";
    const d = new Date(ts), now = new Date();
    const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    if (d.toDateString() === now.toDateString()) return `今天 ${hm}`;
    const y = new Date(now); y.setDate(now.getDate() - 1);
    if (d.toDateString() === y.toDateString()) return `昨天 ${hm}`;
    return `${d.getMonth() + 1}/${d.getDate()} ${hm}`;
  }

  function renderHistoryPage() {
    const box = $("#historyPageList");
    if (!box) return;
    const keyword = $("#historyPageSearch").value.trim().toLowerCase();
    const all = state.chats.filter(chat => chat.questions?.length);
    const chats = all.filter(chat =>
      [chat.title, ...chat.questions].join(" ").toLowerCase().includes(keyword));
    $("#historyClearAll").hidden = !all.length;
    if (!all.length) {
      box.innerHTML = `<div class="history-page-empty">
          <img src="images/logo-mascot-trim.png" alt="">
          <p>還沒有聊天紀錄。問過的問題會出現在這裡，方便之後回來查看。</p>
          <button type="button" class="history-page-new" data-history-new>開始提問</button>
        </div>`;
      return;
    }
    if (!chats.length) {
      box.innerHTML = `<div class="history-page-empty"><p>找不到包含「${escapeHTML(keyword)}」的對話。</p></div>`;
      return;
    }
    box.innerHTML = chats.map(chat => {
      const last = chat.questions[chat.questions.length - 1];
      const topic = [...(chat.answers || [])].reverse().find(a => a && a.topic_label)?.topic_label;
      return `<article class="history-card${chat.id === state.active ? " current" : ""}">
          <button type="button" class="history-card-main" data-chat-id="${escapeHTML(chat.id)}" aria-label="繼續對話：${escapeHTML(chat.title)}">
            <span class="history-card-title">${escapeHTML(chat.title)}</span>
            ${chat.questions.length > 1 ? `<span class="history-card-last">最後問：${escapeHTML(last)}</span>` : ""}
            <span class="history-card-meta">${escapeHTML(chatTime(chat.updatedAt))} · ${chat.questions.length} 則提問${topic ? ` · ${escapeHTML(topic)}` : ""}</span>
          </button>
          <button type="button" class="history-card-delete" data-delete-chat="${escapeHTML(chat.id)}" aria-label="刪除對話：${escapeHTML(chat.title)}" title="刪除這段對話">${svg("trash")}</button>
        </article>`;
    }).join("");
  }

  function renderSpaceRecent() {
    const box = $("#spaceRecent");
    if (!box) return;
    const recent = state.chats.filter(chat => chat.questions?.length).slice(0, 4);
    box.innerHTML = recent.length
      ? recent.map(chat => `<button type="button" class="space-recent-item" data-chat-id="${escapeHTML(chat.id)}">
          ${svg("chat")}<span>${escapeHTML(chat.title)}</span><small>${escapeHTML(chatTime(chat.updatedAt))}</small></button>`).join("")
      : `<div class="empty">還沒有對話；到「AI 校務問答」提問後會出現在這裡。</div>`;
  }

  function deleteChat(id) {
    const chat = state.chats.find(c => c.id === id);
    if (!chat || !confirm(`確定刪除「${chat.title}」這段對話？刪除後無法復原。`)) return;
    state.chats = state.chats.filter(c => c.id !== id);
    if (state.active === id) state.active = state.chats[0]?.id || null;
    save(); renderHistoryPage(); renderHistory();
    toast("已刪除這段對話");
  }

  // ========== AI 聊天卡片 ==========

  function renderChat() {
    const chat = activeChat();
    const target = $("#chatFeed");

    // 新聊天首頁
    if (!chat?.questions?.length) {
      target.innerHTML = `
        <div class="chat-empty">

          <img src="images/logo-mascot-trim.png"
               alt="Uni-Bean 吉祥物">

          <h2>今天想問什麼校務問題？</h2>

          <p>
            輸入校務問題，系統會查詢已有的官方公開資料，並標示引用與限制。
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
            <button data-ask="大同大學轉系要怎麼申請？">
              轉系申請 Demo
            </button>
            <button data-ask="獎助學金有哪些申請資訊？">獎助學金</button>
            <button data-ask="在學證明在哪裡申請？">學籍與證明</button>
          </div>
        </div>
      `;

      return;
    }

    target.innerHTML = chat.questions.map(
      (question, index) => {

        const result = currentAnswer(index);
        const saved = state.favorites.includes(question);
        const legacy = Number(result.presentationVersion || 1) < 2 && !["pending", "offline"].includes(result.status);
        const fullText = result.details || (legacy ? result.summary : "");

        return `
          <div class="user-line">
            <p>${escapeHTML(question)}</p>
          </div>

          <article class="reply">

            <div class="reply-heading">

              <div class="assistant-identity">
                <span class="reply-avatar">
                  <img src="images/logo-mascot-trim.png"
                       alt="">
                </span>
                Uni-Bean 豆豆
              </div>

              <span class="verify">
                ${result.evidenceStatus === "reviewed_snapshot_not_live" ? "官方文件摘要・非即時" : ({pending:"查詢中", official_retrieval:"已查到公開來源", official_guidance:"官方指引・非即時", official_directory:"官方單位入口", small_talk:"豆豆小提醒", ai_grounded:"AI 整理・附來源", no_evidence:"無足夠資料", restricted:"需校務授權", needs_clarification:"請補充條件", mismatch:"身分或年度不符", offline:"尚未連線"})[result.status] || "未核實"}
              </span>
            </div>

            <p class="reply-summary">
              ${legacy ? "這是先前版本的回答；點「重新查詢」可取得新版重點。" : escapeHTML(result.summary)}
            </p>

            ${result.keyPoints?.length ? `<ul class="reply-key-points">${result.keyPoints.map(point => `<li>${escapeHTML(point)}</li>`).join("")}</ul>` : ""}
            ${result.notice ? `<p class="reply-note">${svg("info")}<span>${escapeHTML(result.notice)}</span></p>` : ""}

            ${fullText || result.steps?.length || result.tip ? `<details class="reply-details">
            <summary class="reply-subtitle">
              ${svg("grid")}
              查看完整說明${result.steps?.length ? "與步驟" : ""}
            </summary>

            ${fullText ? `<p class="reply-full-text">${escapeHTML(fullText)}</p>` : ""}
            ${result.steps?.length ? `<ol class="steps">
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
            </ol>` : ""}
            ${result.tip ? `<p class="reply-note">${svg("info")}<span>${escapeHTML(result.tip)}</span></p>` : ""}
            </details>` : ""}


            <button class="source-preview"
                    data-open-sources="${index}" aria-controls="sourcePanel" aria-label="查看這則回答的官方引用來源">

              ${svg("book")}

              <span>
                <b>${result.sources?.length ? `官方來源（${result.sources.length}）` : "目前無可引用的官方來源"}</b>
              </span>

              ${svg("chevron")}
            </button>

            <div class="reply-actions">

              <button data-favorite="${index}">
                ${svg("bookmark")}
                ${saved ? "已收藏" : "收藏"}
              </button>

              <button data-speak="${index}" aria-pressed="${speakingIndex === index}">
                ${svg("volume")}
                ${speakingIndex === index ? "停止朗讀" : "朗讀"}
              </button>

              ${result.status !== "pending" ? `<button data-retry-answer="${index}">
                ${svg("clock")}
                重新查詢
              </button>` : ""}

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
                (result.next || []).map(next => `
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
    renderSources();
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

  // 離線、後端未啟動時也能查閱原始 50 筆官網入口。
  const offlineOffices = window.UNIBEAN_DIRECTORY || [];

  function renderOffices() {
    const keyword = $("#officeSearch").value.trim().toLowerCase();
    const offices = state.offices.length ? state.offices : offlineOffices;
    const found = offices.filter(office =>
      (state.officeFilter === "all" || state.officeFilter === office.type) &&
      (office.name + office.desc + (office.code || '') + (office.aliases || []).join(' ')).toLowerCase().includes(keyword));
    $("#officeGrid").innerHTML = found.length ? found.map(office => `
      <article class="office-card">
        ${svg("building")}
        <strong>${escapeHTML(office.name)}</strong>
        <p>${escapeHTML(office.desc)}</p>
        ${office.site_status === "ok" ? `<span class="tag green">已取得公告連結</span>` : ""}
        ${office.legacy ? `<small class="office-legacy">歷史系所：請確認適用入學年度</small>` : ""}
        <div class="office-actions">
          <button data-ask="${escapeHTML(office.q)}">向豆豆提問</button>
          ${officialUrl(office.url) ? `<a href="${escapeHTML(office.url)}" target="_blank" rel="noopener noreferrer">官方網站 ↗</a>` : ""}
        </div>
      </article>`).join("")
      : `<div class="empty">目前沒有符合的單位</div>`;
  }

  // ========== 導航：只前往大同大學，不搜尋校內建築物 ==========
  function renderMap() { updateMapRoute(); }

  // 出發地可手動輸入，目的地固定為大同大學。使用 Google Maps 官方 URL API。
  // 四種交通方式對應 Google Maps URLs 的 travelmode 參數。
  const TRAVEL_MODES = { walking: "步行", bicycling: "自行車", driving: "開車", transit: "大眾運輸" };
  let travelMode = "transit";

  function updateMapRoute() {
    const origin = $("#mapOrigin").value.trim();
    const params = new URLSearchParams({api: "1", destination: "大同大學 台北市中山區中山北路三段40號", travelmode: travelMode});
    if (origin) params.set("origin", origin);
    $("#mapNavigate").href = "https://www.google.com/maps/dir/?" + params.toString();
    if (origin) { $("#mapOriginHint").hidden = true; $("#mapOrigin").classList.remove("invalid"); }
  }

  function setTravelMode(mode) {
    if (!TRAVEL_MODES[mode]) return;
    travelMode = mode;
    $$("[data-travel-mode]").forEach(button => {
      const on = button.dataset.travelMode === mode;
      button.classList.toggle("active", on);
      button.setAttribute("aria-pressed", String(on));
    });
    updateMapRoute();
  }

  $("#mapOrigin").addEventListener("input", updateMapRoute);
  $("#mapOrigin").addEventListener("keydown", event => {
    if (event.key === "Enter") {
      event.preventDefault();
      updateMapRoute();
      $("#mapNavigate").click();
    }
  });
  // 未輸入出發地時不開啟 Google Maps，也不擅自使用預設地點或定位。
  $("#mapNavigate").addEventListener("click", event => {
    updateMapRoute();
    if (!$("#mapOrigin").value.trim()) {
      event.preventDefault();
      $("#mapOriginHint").hidden = false;
      $("#mapOrigin").classList.add("invalid");
      $("#mapOrigin").focus();
      toast("請先輸入出發地");
      return;
    }
    track("map_route", travelMode);
    toast(`以「${TRAVEL_MODES[travelMode]}」開啟 Google Maps`);
  });
  document.addEventListener("click", event => {
    const modeButton = event.target.closest("[data-travel-mode]");
    if (modeButton) { setTravelMode(modeButton.dataset.travelMode); toast(`交通方式：${TRAVEL_MODES[travelMode]}`); return; }
    const trigger = event.target.closest("[data-map-origin]");
    if (!trigger) return;
    $("#mapOrigin").value = trigger.dataset.mapOrigin;
    updateMapRoute();
  });
  updateMapRoute();

  // ========== 回饋 ==========

  const feedbackStatusName = {pending:"待處理", processing:"處理中", resolved:"已完成", offline:"僅保存在本機"};

  function renderFeedback() {
    $("#feedbackList").innerHTML = state.feedback.length
      ? state.feedback.map((item, index) => `
          <div class="feedback-record">
            <div class="feedback-record-top"><b>${escapeHTML(item.type)}</b>
              <span class="feedback-state ${escapeHTML(item.status || 'offline')}">${escapeHTML(feedbackStatusName[item.status] || "僅保存在本機")}</span></div>
            <p>${escapeHTML(item.text)}</p>
            ${item.reply ? `<div class="feedback-reply"><b>管理端處理說明</b><p>${escapeHTML(item.reply)}</p></div>` : ""}
            <small>${escapeHTML(item.date)}${item.id ? ` · 案件編號：${escapeHTML(item.id)}` : " · 本機紀錄（尚未送達後端）"}</small>
            ${item.token ? `<div><button type="button" class="feedback-check" data-refresh-feedback="${index}">↻ 更新處理狀態</button></div>` : `<div><button type="button" class="feedback-check" data-resend-feedback="${index}">重新送出這筆回饋</button></div>`}
          </div>
        `).join("")
      : `<div class="empty">還沒有回饋紀錄；提交後可在此查看狀態。</div>`;
  }

  async function updateFeedback(index, silent = false) {
    const item = state.feedback[index];
    if (!item?.token) return;
    try {
      const remote = await api('/api/feedback/track', {
        method:'POST', body:JSON.stringify({token:item.token}), timeout:8000
      });
      item.status = remote.status;
      item.reply = remote.admin_reply || "";
      item.id = remote.id;
      save();
      renderFeedback();
    } catch { if (!silent) toast("目前無法更新回饋狀態，請確認後端連線。"); }
  }

  async function resendFeedback(index) {
    const item = state.feedback[index];
    if (!item || item.token) return;
    try {
      const response = await api('/api/feedback', {
        method:'POST', body:JSON.stringify({type:item.type,text:item.text}),timeout:12000
      });
      item.id = response.id;
      item.token = response.tracking_token;
      item.status = response.status;
      save(); renderFeedback();
      toast("已重新提交到管理端");
    } catch { toast("重新提交失敗，內容仍保留在本機"); }
  }

  // ========== 行事曆 ==========

  function renderCalendar() {
    const year = state.month.getFullYear();
    const month = state.month.getMonth();

    const first = new Date(year, month, 1).getDay();
    const max = new Date(year, month + 1, 0).getDate();
    const today = new Date();
    const pad = n => String(n).padStart(2, "0");
    const iso = (y, m, d) => `${y}-${pad(m + 1)}-${pad(d)}`;
    const todayISO = iso(today.getFullYear(), today.getMonth(), today.getDate());

    $("#monthLabel").textContent = `${year} 年 ${month + 1} 月`;

    // 本月的校方日程（註冊課務組行事曆）。
    // 以「整個活動」的天數判斷長短：超過 7 天的期間（報名期、彈性教學週）只在開始日標點，避免整個月都是點。
    const monthStart = iso(year, month, 1);
    const monthEnd = iso(year, month, max);
    const items = (state.calendar || []).filter(e => e.end >= monthStart && e.start <= monthEnd);
    const spanDays = e => Math.round((new Date(e.end) - new Date(e.start)) / 86400000) + 1;
    const marked = {};
    items.forEach(e => {
      const long = spanDays(e) > 7;
      for (let d = 1; d <= max; d++) {
        const day = iso(year, month, d);
        if (day < e.start || day > e.end) continue;
        if (long && day !== e.start) continue;
        (marked[d] = marked[d] || []).push(e);
      }
    });
    if (state.calSelected && (state.calSelected < monthStart || state.calSelected > monthEnd)) state.calSelected = null;

    let html = ["日", "一", "二", "三", "四", "五", "六"]
      .map(day => `<span class="weekday" aria-hidden="true">${day}</span>`).join("");
    html += '<span aria-hidden="true"></span>'.repeat(first);
    for (let d = 1; d <= max; d++) {
      const day = iso(year, month, d);
      const list = marked[d] || [];
      const holiday = list.some(e => e.category === "holiday");
      const label = `${month + 1}月${d}日` + (list.length ? `，${list.length} 項日程：${list.map(e => e.title).join("、")}` : "");
      html += `<button type="button" class="calendar-day${day === todayISO ? " today" : ""}${list.length ? " has-event" : ""}${holiday ? " holiday" : ""}${day === state.calSelected ? " selected" : ""}" data-date="${day}" aria-pressed="${day === state.calSelected}" aria-label="${escapeHTML(label)}">${d}</button>`;
    }
    $("#monthGrid").innerHTML = html;

    const box = $("#calendarEvents");
    if (!box) return;
    if (state.calendarError) {
      box.innerHTML = `<span class="event-dot"></span>目前無法載入行事曆，僅顯示一般月曆；正式日程請點「官方行事曆」`;
      return;
    }
    if (!state.calendar) return;

    const week = "日一二三四五六";
    const md = s => `${Number(s.slice(5, 7))}/${Number(s.slice(8, 10))}`;
    const wd = s => week[new Date(`${s}T00:00:00`).getDay()];
    const when = e => e.start === e.end ? `${md(e.start)}（${wd(e.start)}）` : `${md(e.start)}–${md(e.end)}`;
    const row = e => `<li class="${e.category === "holiday" ? "holiday" : ""}"><button type="button" class="cal-when" data-date="${e.start}" title="在月曆上查看 ${escapeHTML(md(e.start))}">${escapeHTML(when(e))}</button><span class="cal-title" title="${escapeHTML(e.title)}">${escapeHTML(e.title)}</span></li>`;
    const source = `<p class="calendar-source">資料來源：${escapeHTML(state.calendarSource || "大同大學學年度行事曆")}（註冊課務組公告）</p>`;

    let heading, list, extra = "";
    if (state.calSelected) {
      const sel = state.calSelected;
      list = items.filter(e => e.start <= sel && e.end >= sel);
      heading = `<b>${md(sel)}（${wd(sel)}）的日程</b><button type="button" class="cal-reset" data-cal="reset">回到本月</button>`;
      if (!list.length) {
        box.innerHTML = `<div class="cal-head">${heading}</div><p class="cal-empty">這天沒有行事曆項目。</p>${source}`;
        return;
      }
    } else {
      const thisMonth = todayISO >= monthStart && todayISO <= monthEnd;
      if (!items.length) {
        box.innerHTML = `<div class="cal-head"><b>本月日程</b></div><p class="cal-empty">本月沒有行事曆項目（資料涵蓋 ${escapeHTML(state.calendarRange || "")}）。</p>${source}`;
        return;
      }
      list = thisMonth ? items.filter(e => e.end >= todayISO) : items;
      if (!list.length) list = items;
      heading = `<b>${thisMonth ? "接下來" : "本月日程"}</b><span class="cal-hint">點日期看當天安排</span>`;
      const limit = 4;
      if (list.length > limit) {
        extra = state.calExpanded
          ? `<button type="button" class="cal-more" data-cal="less">收合</button>`
          : `<button type="button" class="cal-more" data-cal="more">顯示全部 ${list.length} 項</button>`;
        if (!state.calExpanded) list = list.slice(0, limit);
      }
    }
    box.innerHTML = `<div class="cal-head">${heading}</div><ul class="calendar-events">${list.map(row).join("")}</ul>${extra}${source}`;
  }

  function selectCalendarDay(date) {
    if (!date) return;
    state.calSelected = state.calSelected === date ? null : date;
    const d = new Date(`${date}T00:00:00`);
    if (d.getFullYear() !== state.month.getFullYear() || d.getMonth() !== state.month.getMonth()) {
      state.month = new Date(d.getFullYear(), d.getMonth(), 1);
    }
    renderCalendar();
    const btn = document.querySelector(`#monthGrid [data-date="${date}"]`);
    if (btn) btn.focus();
  }

  $("#monthGrid").addEventListener("click", event => {
    const btn = event.target.closest(".calendar-day");
    if (btn) selectCalendarDay(btn.dataset.date);
  });

  // 方向鍵在日期間移動（左右一天、上下一週）
  $("#monthGrid").addEventListener("keydown", event => {
    const btn = event.target.closest(".calendar-day");
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key];
    if (!btn || !step) return;
    const days = Array.from(document.querySelectorAll("#monthGrid .calendar-day"));
    const next = days[days.indexOf(btn) + step];
    if (next) { event.preventDefault(); next.focus(); }
  });

  $("#calendarEvents").addEventListener("click", event => {
    const when = event.target.closest(".cal-when");
    if (when) { selectCalendarDay(when.dataset.date); return; }
    const action = event.target.closest("[data-cal]");
    if (!action) return;
    if (action.dataset.cal === "reset") state.calSelected = null;
    if (action.dataset.cal === "more") state.calExpanded = true;
    if (action.dataset.cal === "less") state.calExpanded = false;
    renderCalendar();
  });

  async function loadCalendar() {
    try {
      const data = await api("/api/official/calendar", { timeout: 12000 });
      state.calendar = Array.isArray(data.items) ? data.items : [];
      state.calendarSource = data.source && data.source.title;
      if (state.calendar.length) {
        const first = state.calendar[0].start, last = state.calendar[state.calendar.length - 1].end;
        state.calendarRange = `${first.slice(0, 7).replace("-", "/")}～${last.slice(0, 7).replace("-", "/")}`;
      }
      state.calendarError = false;
    } catch {
      state.calendar = [];
      state.calendarError = true;
    }
    renderCalendar();
  }

  // ========== 官方來源抽屜 ==========

  // 來源欄在大螢幕是三欄佈局的一部分，在平板/手機則是抽屜。
  // 過去桌面版只切換 sources-open，但 CSS 沒有收起桌面欄位，導致叉叉失效。
  function sourcesVisible() {
    const layout = $("#chatLayout");
    return window.matchMedia("(min-width: 1101px)").matches
      ? !layout.classList.contains("sources-hidden")
      : layout.classList.contains("sources-open");
  }

  function syncSourcesControl() {
    const visible = sourcesVisible();
    $("#toggleSources").setAttribute("aria-expanded", String(visible));
    $("#sourcePanel").inert = !visible;
    // 遮罩只用於小螢幕，桌面來源欄關閉時不可有透明遮罩擋住按鈕。
    $("#sourceShade").hidden = !(visible && window.matchMedia("(max-width: 820px)").matches);
  }

  function showSources(open) {
    const layout = $("#chatLayout");
    layout.classList.toggle("sources-open", Boolean(open));
    layout.classList.toggle("sources-hidden", !open);
    syncSourcesControl();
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

  let speakingIndex = null;

  function setSpeakButtons() {
    $$("[data-speak]").forEach(button => {
      const on = Number(button.dataset.speak) === speakingIndex;
      button.setAttribute("aria-pressed", String(on));
      button.innerHTML = `${svg("volume")} ${on ? "停止朗讀" : "朗讀"}`;
    });
  }

  // 朗讀：再次按下同一則可停止；換另一則會先停止前一則。
  function speak(text, index) {
    if (!window.speechSynthesis) {
      toast("瀏覽器不支援朗讀");
      return;
    }
    if (speakingIndex === index && window.speechSynthesis.speaking) {
      window.speechSynthesis.cancel();
      speakingIndex = null; setSpeakButtons();
      toast("已停止朗讀");
      return;
    }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "zh-TW";
    const voice = window.speechSynthesis.getVoices().find(v => /zh[-_]TW/i.test(v.lang));
    if (voice) utterance.voice = voice;
    utterance.onend = utterance.onerror = () => {
      if (speakingIndex === index) { speakingIndex = null; setSpeakButtons(); }
    };
    speakingIndex = index;
    window.speechSynthesis.speak(utterance);
    setSpeakButtons();
    track("read_aloud");
    toast("正在朗讀回答（再按一次可停止）");
  }

  // ========== 語音輸入（Web Speech API，zh-TW） ==========
  // 辨識結果只填入原輸入框，由使用者確認後自行送出，不自動傳送。
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognizer = null;

  function stopVoice() { if (recognizer) recognizer.stop(); }

  function startVoice(button) {
    if (recognizer) { stopVoice(); return; }
    if (!Recognition) { toast("此瀏覽器不支援語音輸入，請改用 Chrome 或 Edge"); return; }
    if (!window.isSecureContext) { toast("語音輸入需要 HTTPS 或 localhost 環境"); return; }
    if (navigator.onLine === false) { toast("語音辨識需要網路連線"); return; }
    const input = document.getElementById(button.dataset.micTarget);
    if (!input) return;
    const base = input.value.trim();
    let finalText = "";
    let failed = false;
    const r = new Recognition();
    r.lang = "zh-TW";
    r.interimResults = true;
    r.continuous = false;
    r.maxAlternatives = 1;
    recognizer = r;
    const reset = () => {
      button.classList.remove("listening");
      button.setAttribute("aria-pressed", "false");
      button.setAttribute("aria-label", "語音輸入（台灣華語）");
      recognizer = null;
    };
    r.onstart = () => {
      button.classList.add("listening");
      button.setAttribute("aria-pressed", "true");
      button.setAttribute("aria-label", "停止語音輸入");
      toast("請開始說話…（再按一次麥克風可停止）");
    };
    r.onresult = event => {
      let interim = "";
      finalText = "";
      for (const result of event.results) {
        if (result.isFinal) finalText += result[0].transcript;
        else interim += result[0].transcript;
      }
      input.value = (base ? base + " " : "") + (finalText || interim);
      input.dispatchEvent(new Event("input"));
    };
    r.onerror = event => {
      failed = true;
      const messages = {
        "not-allowed": "麥克風權限被拒絕，請在瀏覽器網址列允許使用麥克風",
        "service-not-allowed": "瀏覽器不允許語音辨識服務，請確認權限設定",
        "no-speech": "沒有偵測到語音，請再按一次麥克風重試",
        "audio-capture": "找不到可用的麥克風裝置",
        "network": "語音辨識需要網路連線，請確認網路後再試"
      };
      if (event.error !== "aborted") toast(messages[event.error] || "語音辨識失敗，請改用文字輸入");
    };
    r.onend = () => {
      reset();
      if (finalText.trim() && !failed) {
        input.value = (base ? base + " " : "") + finalText.trim();
        input.dispatchEvent(new Event("input"));
        input.focus();
        toast("已填入辨識結果，請確認後按下傳送");
        track("voice_input");
      } else if (!failed) {
        input.value = base;
        toast("沒有取得辨識結果，請再試一次");
      }
    };
    try { r.start(); } catch { reset(); toast("語音輸入啟動失敗，請稍後再試"); }
  }

  $$("[data-mic-target]").forEach(button => button.addEventListener("click", () => startVoice(button)));

  function changeRole(role) {
    state.role = role;

    $("#roleSelect").value = role;
    $("#prefRole").value = role;

    save();
    renderRoleRecommend();

    toast(`已切換為「${(ROLE_GUIDE[role] || ROLE_GUIDE.visitor).label}」：推薦問題已更新`);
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
      } else if (pageButton.dataset.history === "1" && window.matchMedia("(min-width: 1101px)").matches) {
        showSources(false);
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

    const deleteButton = event.target.closest("[data-delete-chat]");
    if (deleteButton) { deleteChat(deleteButton.dataset.deleteChat); return; }
    if (event.target.closest("[data-history-new]")) { newChat(); return; }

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
        track("favorite_saved", activeChat()?.answers?.[index]?.topic || "none");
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
        speak(briefAnswerText(currentAnswer(Number(speakButton.dataset.speak))), Number(speakButton.dataset.speak));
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
        const result = currentAnswer(Number(copyButton.dataset.copy));

        const text = [
          question,
          briefAnswerText(result),
          "校務資訊請以引用官方原文為準"
        ].join("\n");

        copyText(text);
      }

      return;
    }

    // 重新檢索目前回答（實際呼叫 FastAPI）
    const retryButton = event.target.closest("[data-retry-answer]");
    if (retryButton) {
      retryAnswer(Number(retryButton.dataset.retryAnswer));
      return;
    }

    // 開啟來源
    const sourcesButton = event.target.closest("[data-open-sources]");
    if (sourcesButton) {
      const index = Number(sourcesButton.dataset.openSources);
      renderSources(index);
      showSources(true);
      sourcesButton.setAttribute("aria-expanded", "true");
      // Desktop layout already shows the sources pane, so only changing
      // sources-open appeared to do nothing. Scroll + highlight the selected
      // answer's references and provide a visible action confirmation.
      const panel = $("#sourcePanel");
      panel.scrollTop = 0;
      panel.classList.remove("source-emphasis");
      void panel.offsetWidth;
      panel.classList.add("source-emphasis");
      const count = activeChat()?.answers?.[index]?.sources?.length || 0;
      toast(count ? `已在右側顯示 ${count} 筆官方來源，點選「開啟官方原文」即可查看` : "這題目前沒有可核對的官方來源");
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
      toast("請查閱相應官方網站");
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
  $("#historyPageNew").addEventListener("click", newChat);
  $("#historyPageSearch").addEventListener("input", renderHistoryPage);
  $("#historyClearAll").addEventListener("click", () => {
    if (!confirm("確定清除這個瀏覽器中的全部聊天紀錄？收藏與偏好設定不受影響。")) return;
    state.chats = []; state.active = null;
    save(); renderHistoryPage(); renderHistory();
    toast("已清除全部聊天紀錄");
  });

  // 搜尋歷史、行政單位與地點
  $("#historySearch").addEventListener(
    "input",
    renderHistory
  );

  let directoryTimer;
  let lastDirectoryKeyword = "";
  $("#officeSearch").addEventListener("input", () => {
    renderOffices();
    clearTimeout(directoryTimer);
    directoryTimer = setTimeout(() => {
      const keyword = $("#officeSearch").value.trim();
      if (keyword && keyword !== lastDirectoryKeyword) { lastDirectoryKeyword = keyword; track("directory_search"); }
    }, 1200);
  });

  // 「以上皆非，我想自行提問」：聚焦首頁真實輸入框，由使用者自行輸入與送出。
  $("#roleFreeAsk").addEventListener("click", () => {
    const input = $("#heroInput");
    input.scrollIntoView({ behavior: state.reducedMotion ? "auto" : "smooth", block: "center" });
    input.focus({ preventScroll: true });
    const form = $("#heroForm");
    form.classList.add("focus-ring");
    setTimeout(() => form.classList.remove("focus-ring"), 1800);
    toast("請在搜尋框輸入你的問題");
  });

  // 清除目前對話
  $("#clearChat").addEventListener("click", () => {
    const chat = activeChat();

    if (!chat) return;

    if (confirm("確定清除目前對話內容？")) {
      chat.questions = [];
      chat.answers = [];

      save();
      renderHistory();
      renderChat();

      toast("已清除目前對話");
    }
  });

  // 開啟與關閉來源欄
  $("#toggleSources").addEventListener("click", () => {
    if (!sourcesVisible()) renderSources();
    showSources(!sourcesVisible());
  });

  $("#closeSources").addEventListener("click", () => {
    showSources(false);
  });

  $("#sourceShade").addEventListener("click", () => {
    showSources(false);
  });

  // 尺寸改變時同步按鈕與可聚焦狀態（桌面三欄 ↔ 手機抽屜）。
  window.addEventListener("resize", syncSourcesControl);

  // 手機聊天紀錄
  $("#historyToggle").addEventListener("click", () => {
    if (window.matchMedia("(min-width: 1101px)").matches) { showSources(false); return; }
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

  // 通知面板：改用具體事件處理，原版沒有切換 hidden，因此點擊無反應。
  $("#notify").addEventListener("click", () => {
    const panel = $("#notificationPanel");
    const nextOpen = panel.hidden;
    if (nextOpen) renderNotifications();
    panel.hidden = !nextOpen;
    $("#notify").setAttribute("aria-expanded", String(nextOpen));
  });
  $("#closeNotifications")?.addEventListener("click", () => {
    $("#notificationPanel").hidden = true;
    $("#notify").setAttribute("aria-expanded", "false");
  });

  // 身分偏好
  $("#roleSelect").addEventListener("change", event => {
    changeRole(event.target.value);
  });

  $("#prefRole").addEventListener("change", event => changeRole(event.target.value));
  $("#prefFontSize").addEventListener("change", event => {
    state.fontSize = FONT_SIZES[event.target.value] ? event.target.value : "normal";
    save(); applyPreferences(); track("font_changed");
    toast(`已切換為${FONT_SIZES[state.fontSize]}`);
  });
  $("#prefReducedMotion").addEventListener("change", event => {
    state.reducedMotion = event.target.checked;
    save(); applyPreferences(); toast("動態顯示偏好已儲存");
  });
  $("#prefClearLocal").addEventListener("click", () => {
    if (!confirm("將清除此瀏覽器的聊天紀錄、收藏與偏好。已送交管理端的回饋不受影響。確定繼續？")) return;
    state.chats = []; state.active = null; state.favorites = [];
    state.role = "student"; state.fontSize = "normal"; state.reducedMotion = false;
    save(); applyPreferences(); syncPreferences();
    $("#roleSelect").value = "student";
    renderHistory(); renderFavorites(); toast("本機聊天、收藏與偏好已清除");
  });

  // 切換月份
  $("#prevMonth").addEventListener("click", () => {
    state.calSelected = null; state.calExpanded = false;
    state.month = new Date(
      state.month.getFullYear(),
      state.month.getMonth() - 1,
      1
    );

    renderCalendar();
  });

  $("#nextMonth").addEventListener("click", () => {
    state.calSelected = null; state.calExpanded = false;
    state.month = new Date(
      state.month.getFullYear(),
      state.month.getMonth() + 1,
      1
    );

    renderCalendar();
  });

  // 回饋提交後端；連線失敗時保留本機草稿，絕不假稱已送出。
  $("#feedbackForm").addEventListener("submit", async event => {
    event.preventDefault();
    const text = $("#feedbackText").value.trim();
    if (text.length < 5) { toast("請至少輸入 5 個字說明問題"); return; }
    const type = $("#feedbackType").value;
    const submit = $("#feedbackForm button[type=submit]");
    submit.disabled = true;
    const item = { type, text, date:new Date().toLocaleString('zh-TW'), status:'offline' };
    try {
      const response = await api('/api/feedback', {
        method:'POST', body:JSON.stringify({type,text}), timeout:12000
      });
      item.id = response.id;
      item.token = response.tracking_token;
      item.status = response.status;
      toast("已送達 Uni-Bean 管理端，可在此查看處理進度");
    } catch {
      toast("無法連線管理端，回饋暫存本機、尚未送出");
    } finally {
      submit.disabled = false;
      state.feedback.unshift(item);
      save();
      $("#feedbackText").value = "";
      renderFeedback();
    }
  });

  document.addEventListener('click', event => {
    const trigger=event.target.closest('[data-refresh-feedback]');
    if (trigger) updateFeedback(Number(trigger.dataset.refreshFeedback));
    const resend = event.target.closest('[data-resend-feedback]');
    if (resend) resendFeedback(Number(resend.dataset.resendFeedback));
  });

  // Esc 關閉各面板
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      closePanels();
    }
  });

  $("#refreshOfficial").addEventListener("click", () => loadOfficialData(true));

  // ========== 每次進入：必須先點選身分 ==========
  const onboard = $("#roleOnboard");
  let onboardRole = null;

  function pickOnboardRole(role) {
    onboardRole = ROLE_GUIDE[role] ? role : null;
    const cards = $$("[data-onboard-role]");
    cards.forEach(btn => {
      const on = btn.dataset.onboardRole === onboardRole;
      btn.setAttribute("aria-checked", String(on));
      btn.tabIndex = on ? 0 : -1;
    });
    if (!onboardRole && cards[0]) cards[0].tabIndex = 0; // 尚未選擇時，鍵盤從第一張卡開始
    const start = $("#roleOnboardStart");
    start.disabled = !onboardRole;
    start.textContent = onboardRole ? `以「${ROLE_GUIDE[onboardRole].label}」身分開始` : "請先點選上方的身分";
  }

  function openOnboard() {
    pickOnboardRole(null); // 不預先勾選，每次都由使用者自己點選
    onboard.hidden = false;
    document.body.classList.add("onboard-open");
    const panel = $(".role-onboard-panel"); // 焦點放在對話框本身，避免第一張卡看起來像已被選取
    if (panel) panel.focus({ preventScroll: true });
  }

  function closeOnboard() {
    if (onboard.hidden || !onboardRole) return; // 沒選身分不能關閉
    onboard.hidden = true;
    document.body.classList.remove("onboard-open");
    changeRole(onboardRole);
    const hero = $("#heroInput");
    if (hero && state.page === "home") hero.focus({ preventScroll: true });
  }

  $$("[data-onboard-role]").forEach(btn => {
    btn.addEventListener("click", () => pickOnboardRole(btn.dataset.onboardRole));
    btn.addEventListener("dblclick", () => { pickOnboardRole(btn.dataset.onboardRole); closeOnboard(); });
  });
  $("#roleOnboardStart").addEventListener("click", () => closeOnboard());
  onboard.addEventListener("keydown", event => {
    const cards = $$("[data-onboard-role]");
    const i = Math.max(0, cards.findIndex(btn => btn.dataset.onboardRole === onboardRole));
    const step = { ArrowRight: 1, ArrowDown: 3, ArrowLeft: -1, ArrowUp: -3 }[event.key];
    if (step && event.target.matches("[data-onboard-role]")) {
      event.preventDefault();
      const next = cards[(i + step + cards.length) % cards.length];
      pickOnboardRole(next.dataset.onboardRole); next.focus();
    } else if (event.key === "Escape") {
      event.preventDefault(); event.stopPropagation(); // 必須選擇身分，Esc 不能略過
    } else if (event.key === "Tab") {
      // 對話框內循環焦點
      const items = [cards.find(btn => btn.tabIndex === 0), $("#roleOnboardStart")].filter(el => el && !el.disabled);
      const j = items.indexOf(document.activeElement);
      event.preventDefault();
      items[(j + (event.shiftKey ? items.length - 1 : 1)) % items.length].focus();
    }
  });

  // ========== 初始化 ==========

  $("#roleSelect").value = state.role;
  // 前端放在 GitHub Pages 等其他網域時，管理端只能在後端電腦本機使用，不顯示入口。
  if (state.apiBase) $$(".about-admin-entry").forEach(el => { el.hidden = true; });

  renderRoleRecommend();
  applyPreferences();
  syncPreferences();
  syncSourcesControl();
  renderCalendar();
  renderHistory();
  renderChat();
  renderFavorites();
  renderFeedback();
  renderOffices();
  renderMap();
  renderNotices();
  loadOfficialData();
  loadCalendar();
  openOnboard(); // 每次進入頁面都先選擇身分

  // PWA：只快取前端外殼，API 一律走網路（見 sw.js）。
  if ("serviceWorker" in navigator && window.isSecureContext) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("sw.js").catch(() => {});
    });
  }

})();
