(() => {
  'use strict';
  const $ = s => document.querySelector(s);
  const safe = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const yes = (ok, good = '正常', bad = '需處理') => `<span class="badge ${ok ? 'ok' : 'error'}">${ok ? good : bad}</span>`;
  const row = (k, v) => `<tr><th scope="row">${safe(k)}</th><td>${v}</td></tr>`;
  const table = rows => `<div class="table-scroll"><table class="data-table dev-table"><tbody>${rows.join('')}</tbody></table></div>`;

  async function load() {
    const target = $('#viewContent');
    target.innerHTML = '<div class="loading">正在檢查系統狀態…</div>';
    let r;
    try {
      r = await fetch('/api/dev/diagnostics', {credentials: 'same-origin'});
    } catch {
      target.innerHTML = '<section class="panel"><p class="muted">無法連線後端，請確認 FastAPI 已啟動。</p></section>';
      $('#devState').textContent = '後端未連線';
      return;
    }
    if (r.status === 401) {
      target.innerHTML = '<section class="panel"><h2>需要登入</h2><p>開發者診斷目前沿用管理員登入（尚未建立獨立開發者角色）。</p><a class="btn btn-primary" href="/admin">前往管理中心登入 →</a></section>';
      $('#devState').textContent = '尚未登入';
      return;
    }
    const d = await r.json();
    $('#devState').textContent = '已讀取 ' + (d.app.checked_at || '').replace('T', ' ').slice(0, 19) + ' UTC';
    const db = d.database, o = d.ollama, t = d.tests, j = d.json_export, s = d.sync;
    const tables = Object.entries(db.tables || {}).map(([k, v]) => `${safe(k)}：${Number(v)}`).join('、');
    const topics = Object.entries(d.knowledge.by_topic || {}).map(([k, v]) => `${safe(k)} ${Number(v)}`).join('、');
    const sync = Object.entries(s.by_status || {}).map(([k, v]) => `${safe(k)} ${Number(v)}`).join('、') || '尚無紀錄';
    target.innerHTML = `
      <div class="layout-cards">
        <div class="metric green"><small>系統版本</small><strong>v${safe(d.app.version)}</strong><em>Python ${safe(d.app.python)}</em></div>
        <div class="metric"><small>資料庫完整性</small><strong>${db.integrity === 'ok' ? 'OK' : '異常'}</strong><em>PRAGMA quick_check</em></div>
        <div class="metric"><small>本機模型（Ollama）</small><strong>${o.enabled ? (o.reachable && o.model_installed ? '啟用' : '無法使用') : '未啟用'}</strong><em>${safe(o.model)}</em></div>
        <div class="metric"><small>最近自動化測試</small><strong>${t.available ? `${Number(t.passed)}/${Number(t.total)}` : '—'}</strong><em>${t.available ? '通過／總數' : '尚未產生測試報告'}</em></div>
      </div>
      <div class="section-grid">
        <section class="panel"><h2>資料庫與索引</h2>${table([
          row('檔案', `${safe(db.file)}（${(Number(db.size_bytes) / 1024).toFixed(0)} KB）`),
          row('完整性檢查', yes(db.integrity === 'ok', 'ok', safe(db.integrity))),
          row('FTS5 索引筆數一致', yes(db.fts_consistent, '一致', '不一致')),
          row('孤立索引', Number(db.orphan_fts) ? `<span class="badge error">${Number(db.orphan_fts)}</span>` : '<span class="badge ok">0</span>'),
          row('含正文 / 僅標題', `${Number(db.documents_with_body)} / ${Number(db.documents_title_only)}`),
          row('資料表筆數', tables)])}</section>
        <section class="panel"><h2>JSON 匯出與知識資料</h2>${table([
          row('公開文件 JSON', j.exists ? (j.readable ? `${Number(j.items)} 筆 ${yes(j.matches_sqlite, '與 SQLite 一致', '與 SQLite 不一致')}` : '<span class="badge error">無法讀取</span>') : '<span class="badge pending">尚未匯出</span>'),
          row('JSON 更新時間', safe(j.modified_at || '—')),
          row('主題知識卡', `${Number(d.knowledge.cards)} 張（${topics}）`),
          row('轉系結構化規定', `${safe(d.knowledge.transfer_rules_year)} 學年度`),
          row('匿名統計', d.usage_stats.enabled ? `啟用（保留 ${Number(d.usage_stats.retention_days)} 天）` : '已停用（UNIBEAN_USAGE_STATS=0）')])}</section>
      </div>
      <div class="section-grid">
        <section class="panel"><h2>校網同步</h2>${table([
          row('已設定站點', Number(s.configured_sites)),
          row('已檢查站點', Number(s.checked_sites)),
          row('逐站狀態', sync),
          row('本次啟動後最後成功同步', safe(s.last_success || '本次啟動後尚未同步')),
          row('轉系 PDF 同步', safe(s.transfer_live_sync || '尚未執行 sync_transfer.ps1')),
          row('同步執行中', s.crawling ? '是' : '否')])}
          <p class="subtext">同步請由管理中心「校網來源管理」或維護腳本執行；開發者端不觸發爬蟲。</p></section>
        <section class="panel"><h2>本機模型與測試</h2>${table([
          row('UNIBEAN_USE_OLLAMA', o.enabled ? '1（啟用）' : '0（未啟用，問答走官方證據檢索）'),
          row('Ollama 服務', yes(o.reachable, '可連線', '無法連線')),
          row('模型已安裝', o.model_installed == null ? '—' : yes(o.model_installed, '已安裝', '未安裝')),
          row('測試結果', t.available ? `${Number(t.passed)} 通過、${Number(t.failed)} 失敗、${Number(t.skipped)} 略過（${Number(t.seconds).toFixed(1)} 秒）` : '尚無報告'),
          row('測試時間', safe(t.ran_at || '—')),
          row('重新測試指令', `<code>${safe(t.command || "powershell -NoProfile -ExecutionPolicy Bypass -File '.\\11_執行與維護工具\\run_tests.ps1'")}</code>`)])}</section>
      </div>
      <section class="panel spaced"><p class="subtext">${safe(d.notice)}</p></section>`;
  }

  $('#devReload').addEventListener('click', load);
  load();
})();
