/**
 * Personal Intelligence Workbench PWA
 * 4-Section Home Dashboard + News (Finance/AI/Society x10) + Hourly Twitter Radar
 */

const ARCHIVE_STORAGE_KEY = 'wb_news_archive_v1';
const CATEGORY_META = {
  finance: { name: '财经', cls: 'tag-finance' },
  ai: { name: 'AI 前沿', cls: 'tag-ai' },
  society: { name: '社会动态', cls: 'tag-society' },
};

const state = {
  view: 'home',
  news: null,
  twitter: null,
  newsCat: 'finance',
  newsRegion: 'all',
  archiveFilter: 'all',
  archiveQuery: '',
  archivedNews: [],
  twGroup: 'all',
  twHandle: 'all',
  showOriginalDefault: localStorage.getItem('wb_show_orig') === '1',
  theme: localStorage.getItem('wb_theme') || 'dark',
  deferredInstallPrompt: null,
  editingSlot: null,
  editingNoteItem: null,
  selectedNoteTag: '',
  expandedOriginals: new Set(),
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function escapeHtml(str = '') {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatRelativeTime(isoStr, fallbackCst = '') {
  if (!isoStr) return fallbackCst || '--';
  const date = new Date(isoStr);
  if (Number.isNaN(date.getTime())) return fallbackCst || '--';
  const diffSec = Math.floor((Date.now() - date.getTime()) / 1000);
  if (diffSec < 60) return '刚刚';
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}分钟前`;
  const diffHour = Math.floor(diffMin / 60);
  if (diffHour < 24) return `${diffHour}小时前`;
  const diffDay = Math.floor(diffHour / 24);
  if (diffDay < 7) return `${diffDay}天前`;
  return fallbackCst || `${date.getMonth() + 1}-${date.getDate()}`;
}

function formatCount(n) {
  if (!n || n <= 0) return '';
  if (n >= 10000) return `${(n / 10000).toFixed(1)}w`;
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}

function showToast(msg) {
  const el = $('#toast');
  if (!el) return;
  el.textContent = msg;
  el.classList.remove('hidden');
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add('hidden'), 2400);
}

/* News Archive Persistence */
function formatNowCST() {
  const d = new Date();
  const yyyy = d.getFullYear();
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  const hh = String(d.getHours()).padStart(2, '0');
  const mi = String(d.getMinutes()).padStart(2, '0');
  return `${yyyy}-${mm}-${dd} ${hh}:${mi}`;
}

function loadArchivedNews() {
  try {
    const raw = localStorage.getItem(ARCHIVE_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    state.archivedNews = Array.isArray(parsed) ? parsed : [];
  } catch {
    state.archivedNews = [];
  }
}

function saveArchivedNews() {
  try {
    localStorage.setItem(ARCHIVE_STORAGE_KEY, JSON.stringify(state.archivedNews));
  } catch (err) {
    console.error('Failed to persist archive:', err);
    showToast('本地存储空间不足，请先导出备份');
  }
}

function findArchivedEntry(id, url = '') {
  return state.archivedNews.find(
    (entry) => (id && entry.id === id) || (url && entry.url === url)
  );
}

function findLiveNewsItem(catId, itemId) {
  if (catId && state.news?.categories?.[catId]?.items) {
    const found = state.news.categories[catId].items.find((i) => i.id === itemId);
    if (found) return { item: found, categoryId: catId };
  }
  for (const cid of ['finance', 'ai', 'society']) {
    const found = state.news?.categories?.[cid]?.items?.find((i) => i.id === itemId);
    if (found) return { item: found, categoryId: cid };
  }
  return null;
}

function upsertArchivedNews(item, categoryId, { tag, note } = {}) {
  const existing = findArchivedEntry(item.id, item.url);
  if (existing) {
    if (tag !== undefined) existing.tag = tag;
    if (note !== undefined) existing.note = note;
    existing.updatedAt = new Date().toISOString();
    saveArchivedNews();
    return { entry: existing, created: false };
  }

  const catMeta = CATEGORY_META[categoryId] || { name: '新闻', cls: 'tag-finance' };
  const nowIso = new Date().toISOString();
  const entry = {
    id: item.id || `arch_${Date.now()}`,
    categoryId: categoryId || 'finance',
    categoryName: catMeta.name,
    title: item.title || '',
    originalTitle: item.originalTitle || '',
    summary: item.summary || '',
    originalSummary: item.originalSummary || '',
    source: item.source || '',
    region: item.region || 'domestic',
    regionLabel: item.regionLabel || (item.region === 'domestic' ? '国内' : '国际'),
    url: item.url || '',
    publishedAt: item.publishedAt || nowIso,
    publishedAtCST: item.publishedAtCST || '',
    archivedAt: nowIso,
    archivedAtCST: formatNowCST(),
    tag: tag || '',
    note: note || '',
  };
  state.archivedNews.unshift(entry);
  saveArchivedNews();
  return { entry, created: true };
}

function removeArchivedNews(id, url = '') {
  const before = state.archivedNews.length;
  state.archivedNews = state.archivedNews.filter(
    (entry) => !(entry.id === id || (url && entry.url === url))
  );
  if (state.archivedNews.length !== before) {
    saveArchivedNews();
    return true;
  }
  return false;
}

function buildArchiveMarkdown(items) {
  const lines = [
    `# 新闻留档清单（共 ${items.length} 条）`,
    `> 导出时间：${formatNowCST()}`,
    '',
  ];
  for (const item of items) {
    const tagPart = item.tag ? `【${item.tag}】` : '';
    const catPart = item.categoryName || '新闻';
    lines.push(`## ${tagPart}${item.title}`);
    lines.push(
      `- 分类：${catPart} · ${item.regionLabel || ''} · 来源：${item.source || '未知'} · 留档于：${item.archivedAtCST || '--'}`
    );
    if (item.summary) lines.push(`- 摘要：${item.summary}`);
    if (item.note) lines.push(`- 个人备注：${item.note}`);
    if (item.originalTitle) lines.push(`- 英文原标题：${item.originalTitle}`);
    if (item.url) lines.push(`- 原文链接：${item.url}`);
    lines.push('');
  }
  return lines.join('\n');
}

function downloadTextFile(filename, content, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function getFilteredArchiveItems() {
  let items = [...state.archivedNews];
  const filter = state.archiveFilter || 'all';
  if (filter.startsWith('tag:')) {
    const targetTag = filter.slice(4);
    items = items.filter((i) => i.tag === targetTag);
  } else if (filter.startsWith('cat:')) {
    const targetCat = filter.slice(4);
    items = items.filter((i) => i.categoryId === targetCat);
  }
  const q = (state.archiveQuery || '').trim().toLowerCase();
  if (q) {
    items = items.filter((i) =>
      [i.title, i.originalTitle, i.summary, i.source, i.tag, i.note, i.categoryName]
        .filter(Boolean)
        .some((field) => String(field).toLowerCase().includes(q))
    );
  }
  return items;
}

/* Theme */
function applyTheme(theme) {
  state.theme = theme === 'light' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', state.theme);
  localStorage.setItem('wb_theme', state.theme);
  const meta = $('#theme-color-meta');
  if (meta) meta.setAttribute('content', state.theme === 'dark' ? '#080c14' : '#f3f6fb');
  $('#icon-sun')?.classList.toggle('hidden', state.theme !== 'dark');
  $('#icon-moon')?.classList.toggle('hidden', state.theme === 'dark');
  const toggle = $('#toggle-dark-mode');
  if (toggle) toggle.checked = state.theme === 'dark';
}

/* Clock & Greeting */
function updateClock() {
  const now = new Date();
  const h = now.getHours();
  const greeting = h < 12 ? '上午好' : h < 18 ? '下午好' : '晚上好';
  const clockEl = $('#home-clock');
  if (clockEl) {
    const month = now.getMonth() + 1;
    const day = now.getDate();
    const weekDays = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
    const hh = String(h).padStart(2, '0');
    const mm = String(now.getMinutes()).padStart(2, '0');
    clockEl.textContent = `${month}月${day}日 ${weekDays[now.getDay()]} ${hh}:${mm}`;
  }
  if (state.view === 'home') {
    $('#header-title').textContent = `${greeting} · 个人工作台`;
  }
}

/* Navigation */
function navigate(viewName) {
  if (!['home', 'news', 'twitter', 'settings'].includes(viewName)) viewName = 'home';
  state.view = viewName;

  $$('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${viewName}`));
  $$('.nav-item').forEach((btn) => btn.classList.toggle('active', btn.dataset.nav === viewName));

  const titles = {
    home: '个人工作台',
    news: '新闻资讯',
    twitter: '推特雷达',
    settings: '设置与状态',
  };
  $('#header-title').textContent = titles[viewName];
  updateClock();
  updateHeaderSubtitle();

  window.scrollTo({ top: 0, behavior: 'instant' });
  if (location.hash !== `#${viewName}`) {
    history.replaceState(null, '', `#${viewName}`);
  }
}

function updateHeaderSubtitle() {
  const el = $('#header-subtitle');
  if (!el) return;
  if (state.view === 'news' && state.news) {
    el.textContent = `${state.news.edition || '早午报'} · 更新于 ${state.news.updatedAtCST || '--'}`;
  } else if (state.view === 'twitter' && state.twitter) {
    el.textContent = `每小时同步 · 更新于 ${state.twitter.updatedAtCST || '--'}`;
  } else if (state.view === 'settings') {
    el.textContent = 'PWA 安装指引 · 自动更新监控';
  } else {
    const nTime = state.news ? formatRelativeTime(state.news.updatedAt, state.news.updatedAtCST) : '--';
    const tTime = state.twitter ? formatRelativeTime(state.twitter.updatedAt, state.twitter.updatedAtCST) : '--';
    el.textContent = `新闻 ${nTime} · 推特 ${tTime}`;
  }
}

/* Data Loading */
async function loadData(forceFresh = false) {
  const refreshBtn = $('#btn-refresh');
  refreshBtn?.classList.add('spinning');
  const bust = forceFresh ? `?t=${Date.now()}` : `?t=${Math.floor(Date.now() / 60000)}`;

  try {
    const [newsRes, twRes] = await Promise.all([
      fetch(`./data/news.json${bust}`, { cache: forceFresh ? 'no-store' : 'default' }),
      fetch(`./data/twitter.json${bust}`, { cache: forceFresh ? 'no-store' : 'default' }),
    ]);

    if (newsRes.ok) state.news = await newsRes.json();
    if (twRes.ok) state.twitter = await twRes.json();

    renderAll();
    if (forceFresh) showToast('已刷新到最新数据');
  } catch (err) {
    console.error('Data load error:', err);
    if (forceFresh) showToast('网络异常，展示离线缓存');
  } finally {
    refreshBtn?.classList.remove('spinning');
  }
}

/* Renderers */
function renderAll() {
  updateHeaderSubtitle();
  renderHome();
  renderNews();
  renderTwitter();
  renderSettings();
}

function renderHome() {
  // News Tile
  if (state.news) {
    $('#home-news-badge').textContent = state.news.edition || '早午报';
    const archCount = state.archivedNews.length;
    $('#home-news-meta').textContent = archCount > 0
      ? `${state.news.totalCount || 30} 条 · 留档 ${archCount}`
      : `${state.news.totalCount || 30} 条 · ${formatRelativeTime(state.news.updatedAt)}`;
  }

  // Twitter Tile
  if (state.twitter) {
    const accCount = (state.twitter.accounts || []).length;
    $('#home-twitter-badge').textContent = `${state.twitter.totalCount || 0} 条`;
    $('#home-twitter-meta').textContent = `${accCount} 位关注 · ${formatRelativeTime(state.twitter.updatedAt)}`;
  }

  // Reserved Slots custom notes from localStorage
  for (const slotId of ['3', '4']) {
    const saved = loadSlotNote(slotId);
    $(`#slot-${slotId}-title`).textContent = saved.title || (slotId === '3' ? '板块三' : '板块四');
    $(`#slot-${slotId}-desc`).textContent = saved.desc || '暂空 · 随时可扩展';
  }

  // Home News Preview (1 distinct top headline from each category)
  const newsPreviewEl = $('#home-news-preview');
  if (state.news && state.news.categories) {
    const seenPreviewTitles = new Set();
    const picks = [
      { cat: 'finance', label: '财经', cls: 'tag-finance' },
      { cat: 'ai', label: 'AI', cls: 'tag-ai' },
      { cat: 'society', label: '社会', cls: 'tag-society' },
    ]
      .map((c) => {
        const list = state.news.categories[c.cat]?.items || [];
        const item = list.find((it) => !seenPreviewTitles.has(it.title)) || list[0];
        if (item) seenPreviewTitles.add(item.title);
        return item ? { ...c, item } : null;
      })
      .filter(Boolean);

    if (picks.length) {
      newsPreviewEl.innerHTML = picks
        .map(
          ({ label, cls, item }) => `
        <a class="briefing-item" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">
          <div class="briefing-item-top">
            <span class="mini-tag ${cls}">${label}</span>
            <span>${escapeHtml(item.source)}</span>
            <span>·</span>
            <span>${formatRelativeTime(item.publishedAt, item.publishedAtCST)}</span>
          </div>
          <div class="briefing-item-title">${escapeHtml(item.title)}</div>
        </a>`
        )
        .join('');
    } else {
      newsPreviewEl.innerHTML = `<div class="empty-state">暂无新闻数据，点击右上角刷新</div>`;
    }
  }

  // Home Twitter Preview (latest 3 tweets prioritizing Trump / Musk / AI)
  const twPreviewEl = $('#home-twitter-preview');
  if (state.twitter && Array.isArray(state.twitter.tweets)) {
    const tweets = state.twitter.tweets;
    const picks = [];
    for (const grp of ['trump', 'musk', 'ai']) {
      const found = tweets.find((t) => t.group === grp && !picks.includes(t));
      if (found) picks.push(found);
    }
    for (const t of tweets) {
      if (picks.length >= 3) break;
      if (!picks.includes(t)) picks.push(t);
    }

    if (picks.length) {
      twPreviewEl.innerHTML = picks
        .map(
          (tw) => `
        <a class="briefing-item" href="${escapeHtml(tw.url)}" target="_blank" rel="noopener noreferrer">
          <div class="briefing-item-top">
            <strong style="color:var(--text)">${escapeHtml(tw.name)}</strong>
            <span>@${escapeHtml(tw.handle)}</span>
            <span>·</span>
            <span>${formatRelativeTime(tw.publishedAt, tw.publishedAtCST)}</span>
          </div>
          <div class="briefing-item-title">${escapeHtml(tw.text)}</div>
        </a>`
        )
        .join('');
    } else {
      twPreviewEl.innerHTML = `<div class="empty-state">暂无推特动态，等待整点同步</div>`;
    }
  }
}

function renderNews() {
  const listEl = $('#news-list');
  const isArchiveView = state.newsCat === 'archive';

  // Update all 4 tab counters
  for (const cid of ['finance', 'ai', 'society']) {
    const countEl = $(`#count-${cid}`);
    if (countEl) countEl.textContent = state.news?.categories?.[cid]?.count ?? 0;
  }
  const archiveCountEl = $('#count-archive');
  if (archiveCountEl) archiveCountEl.textContent = state.archivedNews.length;

  // Toggle toolbar between live news and archive view
  $('#news-region-bar')?.classList.toggle('hidden', isArchiveView);
  $('#news-archive-bar')?.classList.toggle('hidden', !isArchiveView);

  if (isArchiveView) {
    renderArchivedNewsList(listEl);
    return;
  }

  if (!state.news || !state.news.categories) {
    listEl.innerHTML = `<div class="empty-state">正在加载新闻数据...</div>`;
    return;
  }

  $('#news-sync-stamp').textContent = `${state.news.edition || ''} · ${state.news.updatedAtCST || '--'}`;

  const catData = state.news.categories[state.newsCat];
  let items = catData?.items || [];
  if (state.newsRegion !== 'all') {
    items = items.filter((i) => i.region === state.newsRegion);
  }

  if (!items.length) {
    listEl.innerHTML = `<div class="empty-state">该筛选条件下暂无新闻</div>`;
    return;
  }

  listEl.innerHTML = items
    .map((item) => {
      const hasOrig = Boolean(item.originalTitle);
      const isExpanded = state.showOriginalDefault || state.expandedOriginals.has(`news_${item.id}`);
      const regionCls = item.region === 'domestic' ? 'tag-domestic' : 'tag-international';
      const rankStr = String(item.rank).padStart(2, '0');
      const archived = findArchivedEntry(item.id, item.url);
      const isSaved = Boolean(archived);
      return `
      <article class="news-card ${isSaved ? 'is-archived' : ''}">
        <div class="news-card-meta">
          <div class="news-meta-left">
            <span class="rank-num">${rankStr}</span>
            <span class="mini-tag ${regionCls}">${escapeHtml(item.regionLabel)}</span>
            ${archived?.tag ? `<span class="mini-tag tag-marker">★ ${escapeHtml(archived.tag)}</span>` : ''}
            <span class="source-name">${escapeHtml(item.source)}</span>
          </div>
          <span class="pub-time">${formatRelativeTime(item.publishedAt, item.publishedAtCST)}</span>
        </div>
        <a class="news-title-link" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">
          ${escapeHtml(item.title)}
        </a>
        ${item.summary ? `<p class="news-summary">${escapeHtml(item.summary)}</p>` : ''}
        ${
          archived?.note
            ? `<div class="archive-note-box"><strong>备注:</strong>${escapeHtml(archived.note)}</div>`
            : ''
        }
        ${
          hasOrig
            ? `<div class="orig-box ${isExpanded ? '' : 'hidden'}" id="orig-news_${escapeHtml(item.id)}">
                <div><strong>EN:</strong> ${escapeHtml(item.originalTitle)}</div>
                ${item.originalSummary ? `<div style="margin-top:4px">${escapeHtml(item.originalSummary)}</div>` : ''}
              </div>`
            : ''
        }
        <div class="card-footer-actions">
          <div class="card-action-group">
            <button class="bookmark-btn ${isSaved ? 'saved' : ''}" data-archive-toggle="${escapeHtml(item.id)}" data-archive-cat="${escapeHtml(state.newsCat)}" type="button">
              ${isSaved ? '★ 已留档' : '☆ 标记留档'}
            </button>
            <button class="note-chip-btn" data-archive-note="${escapeHtml(item.id)}" data-archive-cat="${escapeHtml(state.newsCat)}" type="button">
              ${archived?.note || archived?.tag ? '改标记' : '+ 备注'}
            </button>
            ${
              hasOrig
                ? `<button class="text-action-btn ${isExpanded ? 'active' : ''}" data-toggle-orig="news_${escapeHtml(item.id)}" type="button">
                    ${isExpanded ? '收起英文原文' : '查看英文原文'}
                  </button>`
                : ''
            }
          </div>
          <a class="open-link" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">阅读原文 ↗</a>
        </div>
      </article>`;
    })
    .join('');
}

function renderArchivedNewsList(listEl) {
  const total = state.archivedNews.length;
  const items = getFilteredArchiveItems();
  const stampEl = $('#archive-count-stamp');
  if (stampEl) {
    stampEl.textContent = total
      ? `共留档 ${total} 条 · 当前显示 ${items.length} 条`
      : '本地永久留档 · 每日更新不丢失';
  }

  if (!total) {
    listEl.innerHTML = `
      <div class="empty-state">
        暂无留档新闻。<br/>
        在「财经 / AI / 社会」任一新闻卡片底部点击 <strong>☆ 标记留档</strong> 或 <strong>+ 备注</strong>，即可永久保存，不受每日更新覆盖。
      </div>`;
    return;
  }

  if (!items.length) {
    listEl.innerHTML = `<div class="empty-state">没有匹配当前筛选或关键词的留档新闻</div>`;
    return;
  }

  listEl.innerHTML = items
    .map((item) => {
      const hasOrig = Boolean(item.originalTitle);
      const origKey = `arch_${item.id}`;
      const isExpanded = state.showOriginalDefault || state.expandedOriginals.has(origKey);
      const regionCls = item.region === 'domestic' ? 'tag-domestic' : 'tag-international';
      const catCls = CATEGORY_META[item.categoryId]?.cls || 'tag-finance';
      return `
      <article class="news-card is-archived">
        <div class="news-card-meta">
          <div class="news-meta-left">
            <span class="mini-tag ${catCls}">${escapeHtml(item.categoryName || '新闻')}</span>
            <span class="mini-tag ${regionCls}">${escapeHtml(item.regionLabel || '')}</span>
            ${item.tag ? `<span class="mini-tag tag-marker">★ ${escapeHtml(item.tag)}</span>` : ''}
            <span class="source-name">${escapeHtml(item.source)}</span>
          </div>
          <span class="pub-time">留档 ${escapeHtml((item.archivedAtCST || '').slice(5))}</span>
        </div>
        <a class="news-title-link" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">
          ${escapeHtml(item.title)}
        </a>
        ${item.summary ? `<p class="news-summary">${escapeHtml(item.summary)}</p>` : ''}
        ${
          item.note
            ? `<div class="archive-note-box"><strong>备注:</strong>${escapeHtml(item.note)}</div>`
            : ''
        }
        ${
          hasOrig
            ? `<div class="orig-box ${isExpanded ? '' : 'hidden'}" id="orig-${escapeHtml(origKey)}">
                <div><strong>EN:</strong> ${escapeHtml(item.originalTitle)}</div>
                ${item.originalSummary ? `<div style="margin-top:4px">${escapeHtml(item.originalSummary)}</div>` : ''}
              </div>`
            : ''
        }
        <div class="card-footer-actions">
          <div class="card-action-group">
            <button class="note-chip-btn" data-archive-note="${escapeHtml(item.id)}" data-archive-cat="${escapeHtml(item.categoryId || 'finance')}" type="button">
              ✎ 编辑标记
            </button>
            <button class="text-action-btn" data-archive-remove="${escapeHtml(item.id)}" type="button">
              移出留档
            </button>
            ${
              hasOrig
                ? `<button class="text-action-btn ${isExpanded ? 'active' : ''}" data-toggle-orig="${escapeHtml(origKey)}" type="button">
                    ${isExpanded ? '收起英文原文' : '查看英文原文'}
                  </button>`
                : ''
            }
          </div>
          <a class="open-link" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">阅读原文 ↗</a>
        </div>
      </article>`;
    })
    .join('');
}

function renderTwitter() {
  const listEl = $('#twitter-list');
  const stripEl = $('#twitter-account-strip');

  if (!state.twitter) {
    listEl.innerHTML = `<div class="empty-state">正在加载推特动态...</div>`;
    return;
  }

  $('#twitter-sync-stamp').textContent = `更新于 ${state.twitter.updatedAtCST || '--'}`;
  const direct = state.twitter.directTweetCount || 0;
  const digest = state.twitter.digestCount || 0;
  $('#twitter-source-badge').textContent =
    direct > 0 && digest === 0
      ? `直连推文 ${direct} 条`
      : direct > 0
      ? `直连 ${direct} · 追踪 ${digest}`
      : `免凭证动态追踪 ${digest} 条`;

  // Render Account Filter Strip
  const accounts = (state.twitter.accounts || []).filter(
    (a) => state.twGroup === 'all' || a.group === state.twGroup
  );
  stripEl.innerHTML =
    `<button class="account-chip ${state.twHandle === 'all' ? 'active' : ''}" data-tw-handle="all" type="button">全部账号 (${accounts.length})</button>` +
    accounts
      .map((acc) => {
        const initials = (acc.name || acc.handle).slice(0, 1).toUpperCase();
        const active = state.twHandle.toLowerCase() === acc.handle.toLowerCase() ? 'active' : '';
        return `
        <button class="account-chip ${active}" data-tw-handle="${escapeHtml(acc.handle)}" type="button">
          <span class="chip-avatar" style="background:${escapeHtml(acc.accent || '#6366f1')}">${escapeHtml(initials)}</span>
          <span>${escapeHtml(acc.name)}</span>
        </button>`;
      })
      .join('');

  // Filter Tweets
  let tweets = state.twitter.tweets || [];
  if (state.twGroup !== 'all') {
    tweets = tweets.filter((t) => t.group === state.twGroup);
  }
  if (state.twHandle !== 'all') {
    tweets = tweets.filter((t) => t.handle.toLowerCase() === state.twHandle.toLowerCase());
  }

  if (!tweets.length) {
    listEl.innerHTML = `<div class="empty-state">该筛选条件下暂无推文，等待下一次整点更新</div>`;
    return;
  }

  listEl.innerHTML = tweets
    .map((tw) => {
      const initials = (tw.name || tw.handle).slice(0, 1).toUpperCase();
      const hasOrig = Boolean(tw.originalText);
      const key = `tw_${tw.id}`;
      const isExpanded = state.showOriginalDefault || state.expandedOriginals.has(key);
      const isDigest = tw.sourceType !== 'tweet';
      const metricsHtml = [
        tw.likes ? `❤ ${formatCount(tw.likes)}` : '',
        tw.retweets ? `↻ ${formatCount(tw.retweets)}` : '',
        tw.replies ? `💬 ${formatCount(tw.replies)}` : '',
      ]
        .filter(Boolean)
        .join(' · ');

      const mediaHtml =
        Array.isArray(tw.media) && tw.media.length
          ? `<div class="tweet-media">${tw.media
              .map((src) => `<img src="${escapeHtml(src)}" alt="推文配图" loading="lazy" />`)
              .join('')}</div>`
          : '';

      return `
      <article class="tweet-card">
        <div class="tweet-header">
          <div class="tweet-author">
            <div class="tweet-avatar" style="background:${escapeHtml(tw.accent || '#6366f1')}">${escapeHtml(initials)}</div>
            <div class="tweet-author-info">
              <div class="tweet-name-row">
                <span class="tweet-name">${escapeHtml(tw.name)}</span>
                ${isDigest ? `<span class="mini-tag tag-digest">动态追踪</span>` : ''}
              </div>
              <div class="tweet-handle">@${escapeHtml(tw.handle)} · ${escapeHtml(tw.groupLabel)}</div>
            </div>
          </div>
          <span class="pub-time">${formatRelativeTime(tw.publishedAt, tw.publishedAtCST)}</span>
        </div>
        <p class="tweet-body">${escapeHtml(tw.text)}</p>
        ${mediaHtml}
        ${
          hasOrig
            ? `<div class="orig-box ${isExpanded ? '' : 'hidden'}" id="orig-${escapeHtml(key)}">${escapeHtml(tw.originalText)}</div>`
            : ''
        }
        <div class="card-footer-actions">
          <div class="tweet-metrics">
            ${
              hasOrig
                ? `<button class="text-action-btn ${isExpanded ? 'active' : ''}" data-toggle-orig="${escapeHtml(key)}" type="button">
                    ${isExpanded ? '收起原文' : '英文原文'}
                  </button>`
                : ''
            }
            ${metricsHtml ? `<span>${metricsHtml}</span>` : ''}
          </div>
          <a class="open-link" href="${escapeHtml(tw.url)}" target="_blank" rel="noopener noreferrer">
            ${isDigest ? '查看详情 ↗' : '在 X 查看 ↗'}
          </a>
        </div>
      </article>`;
    })
    .join('');
}

function renderSettings() {
  const box = $('#status-details');
  if (!box) return;
  const newsTime = state.news?.updatedAtCST || '未同步';
  const twTime = state.twitter?.updatedAtCST || '未同步';
  const trMode = state.news?.translationMode || state.twitter?.translationMode || 'google_free';
  const trLabel = trMode.startsWith('llm:') ? `大模型 (${trMode.slice(4)})` : '免费自动翻译';
  const twAuth = state.twitter?.meta?.hasCookieAuth
    ? '已配置 X Cookie'
    : state.twitter?.meta?.hasRsshub
    ? '已配置 RSSHub'
    : '免配置公开源 + 自动兜底';

  box.innerHTML = `
    <div class="status-row"><span>新闻更新周期</span><strong>每日 08:00 / 16:00（北京时间）</strong></div>
    <div class="status-row"><span>新闻最近同步</span><strong>${escapeHtml(newsTime)} (${state.news?.totalCount || 0} 条)</strong></div>
    <div class="status-row"><span>已留档新闻</span><strong>${state.archivedNews.length} 条（本地永久留存）</strong></div>
    <div class="status-row"><span>推特更新周期</span><strong>每小时整点自动更新</strong></div>
    <div class="status-row"><span>推特最近同步</span><strong>${escapeHtml(twTime)} (${state.twitter?.totalCount || 0} 条)</strong></div>
    <div class="status-row"><span>推特抓取通道</span><strong>${escapeHtml(twAuth)}</strong></div>
    <div class="status-row"><span>中文翻译引擎</span><strong>${escapeHtml(trLabel)}</strong></div>
  `;
}

/* Reserved Slots 3 & 4 local planning note */
function loadSlotNote(slotId) {
  try {
    return JSON.parse(localStorage.getItem(`wb_slot_${slotId}`) || '{}');
  } catch {
    return {};
  }
}

function openSlotModal(slotId) {
  state.editingSlot = slotId;
  const saved = loadSlotNote(slotId);
  $('#slot-modal-title').textContent = `预留板块 0${slotId}`;
  $('#slot-input-title').value = saved.title || '';
  $('#slot-input-desc').value = saved.desc || '';
  $('#slot-modal').classList.remove('hidden');
}

function closeSlotModal() {
  $('#slot-modal').classList.add('hidden');
  state.editingSlot = null;
}

/* News Archive Tag & Note Modal */
function syncNoteTagChips() {
  $$('[data-note-tag]').forEach((btn) => {
    btn.classList.toggle('selected', btn.dataset.noteTag === state.selectedNoteTag);
  });
}

function openNoteModal(itemId, catId) {
  const existing = findArchivedEntry(itemId);
  const live = findLiveNewsItem(catId, itemId);
  const item = existing || live?.item;
  if (!item) return;

  state.editingNoteItem = {
    item,
    categoryId: existing?.categoryId || live?.categoryId || catId || 'finance',
    wasArchived: Boolean(existing),
  };
  state.selectedNoteTag = existing?.tag || '';

  $('#note-modal-headline').textContent = item.title || '';
  $('#note-input-text').value = existing?.note || '';
  $('#note-btn-remove')?.classList.toggle('hidden', !existing);
  syncNoteTagChips();
  $('#note-modal').classList.remove('hidden');
}

function closeNoteModal() {
  $('#note-modal').classList.add('hidden');
  state.editingNoteItem = null;
  state.selectedNoteTag = '';
}

/* PWA Installation */
function isStandalone() {
  return (
    window.matchMedia('(display-mode: standalone)').matches ||
    window.navigator.standalone === true
  );
}

function setupPWA() {
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('./sw.js').catch(() => {});
  }

  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    state.deferredInstallPrompt = e;
    $('#btn-install-top')?.classList.remove('hidden');
    $('#btn-install-settings')?.classList.remove('hidden');
    if (!isStandalone() && localStorage.getItem('wb_hide_install_banner') !== '1') {
      $('#install-banner')?.classList.remove('hidden');
      $('#btn-banner-install').textContent = '一键安装';
    }
  });

  // Show gentle install guide banner on Android mobile browser even before prompt fires
  if (!isStandalone() && localStorage.getItem('wb_hide_install_banner') !== '1') {
    $('#install-banner')?.classList.remove('hidden');
  }

  window.addEventListener('appinstalled', () => {
    state.deferredInstallPrompt = null;
    $('#btn-install-top')?.classList.add('hidden');
    $('#btn-install-settings')?.classList.add('hidden');
    $('#install-banner')?.classList.add('hidden');
    showToast('工作台已安装到桌面！');
  });
}

async function triggerInstall() {
  if (state.deferredInstallPrompt) {
    state.deferredInstallPrompt.prompt();
    const { outcome } = await state.deferredInstallPrompt.userChoice;
    if (outcome === 'accepted') {
      state.deferredInstallPrompt = null;
    }
    return;
  }
  navigate('settings');
  showToast('请按下方 3 步将工作台添加到桌面');
}

/* Pull-to-refresh touch gesture */
function setupPullToRefresh() {
  let startY = 0;
  let pulling = false;
  const indicator = $('#ptr-indicator');
  const textEl = indicator?.querySelector('.ptr-text');

  window.addEventListener(
    'touchstart',
    (e) => {
      if (window.scrollY <= 2 && e.touches.length === 1) {
        startY = e.touches[0].clientY;
        pulling = true;
      }
    },
    { passive: true }
  );

  window.addEventListener(
    'touchmove',
    (e) => {
      if (!pulling) return;
      const dy = e.touches[0].clientY - startY;
      if (dy > 42 && window.scrollY <= 2) {
        indicator?.classList.add('visible');
        if (textEl) textEl.textContent = dy > 85 ? '松开立即刷新' : '下拉刷新数据';
      }
    },
    { passive: true }
  );

  window.addEventListener('touchend', async (e) => {
    if (!pulling) return;
    pulling = false;
    const endY = e.changedTouches?.[0]?.clientY || startY;
    const dy = endY - startY;
    if (dy > 85 && window.scrollY <= 2) {
      indicator?.classList.add('loading');
      if (textEl) textEl.textContent = '正在刷新...';
      await loadData(true);
    }
    setTimeout(() => {
      indicator?.classList.remove('visible', 'loading');
    }, 220);
  });
}

/* Event Bindings */
function bindEvents() {
  // Navigation triggers
  document.addEventListener('click', (e) => {
    const navTarget = e.target.closest('[data-nav]');
    if (navTarget) {
      navigate(navTarget.dataset.nav);
      return;
    }

    const slotTile = e.target.closest('[data-slot]');
    if (slotTile) {
      openSlotModal(slotTile.dataset.slot);
      return;
    }

    const newsCatBtn = e.target.closest('[data-news-cat]');
    if (newsCatBtn) {
      state.newsCat = newsCatBtn.dataset.newsCat;
      $$('[data-news-cat]').forEach((b) => b.classList.toggle('active', b === newsCatBtn));
      renderNews();
      return;
    }

    const newsRegionBtn = e.target.closest('[data-news-region]');
    if (newsRegionBtn) {
      state.newsRegion = newsRegionBtn.dataset.newsRegion;
      $$('[data-news-region]').forEach((b) => b.classList.toggle('active', b === newsRegionBtn));
      renderNews();
      return;
    }

    const twGroupBtn = e.target.closest('[data-tw-group]');
    if (twGroupBtn) {
      state.twGroup = twGroupBtn.dataset.twGroup;
      state.twHandle = 'all';
      $$('[data-tw-group]').forEach((b) => b.classList.toggle('active', b === twGroupBtn));
      renderTwitter();
      return;
    }

    const twHandleBtn = e.target.closest('[data-tw-handle]');
    if (twHandleBtn) {
      state.twHandle = twHandleBtn.dataset.twHandle;
      renderTwitter();
      return;
    }

    const origBtn = e.target.closest('[data-toggle-orig]');
    if (origBtn) {
      const key = origBtn.dataset.toggleOrig;
      const box = document.getElementById(`orig-${key}`);
      if (!box) return;
      const nowHidden = box.classList.toggle('hidden');
      if (nowHidden) state.expandedOriginals.delete(key);
      else state.expandedOriginals.add(key);
      origBtn.classList.toggle('active', !nowHidden);
      origBtn.textContent = key.startsWith('news_') || key.startsWith('arch_')
        ? nowHidden
          ? '查看英文原文'
          : '收起英文原文'
        : nowHidden
        ? '英文原文'
        : '收起原文';
      return;
    }

    const archiveToggleBtn = e.target.closest('[data-archive-toggle]');
    if (archiveToggleBtn) {
      const itemId = archiveToggleBtn.dataset.archiveToggle;
      const catId = archiveToggleBtn.dataset.archiveCat;
      const existing = findArchivedEntry(itemId);
      if (existing) {
        removeArchivedNews(existing.id, existing.url);
        showToast('已移出留档');
      } else {
        const live = findLiveNewsItem(catId, itemId);
        if (live) {
          upsertArchivedNews(live.item, live.categoryId);
          showToast('已标记并永久留档');
        }
      }
      renderHome();
      renderNews();
      renderSettings();
      return;
    }

    const archiveNoteBtn = e.target.closest('[data-archive-note]');
    if (archiveNoteBtn) {
      openNoteModal(archiveNoteBtn.dataset.archiveNote, archiveNoteBtn.dataset.archiveCat);
      return;
    }

    const archiveRemoveBtn = e.target.closest('[data-archive-remove]');
    if (archiveRemoveBtn) {
      const id = archiveRemoveBtn.dataset.archiveRemove;
      if (removeArchivedNews(id)) {
        showToast('已移出留档');
        renderHome();
        renderNews();
        renderSettings();
      }
      return;
    }

    const archiveFilterBtn = e.target.closest('[data-archive-filter]');
    if (archiveFilterBtn) {
      state.archiveFilter = archiveFilterBtn.dataset.archiveFilter;
      $$('[data-archive-filter]').forEach((b) => b.classList.toggle('active', b === archiveFilterBtn));
      renderNews();
      return;
    }

    const noteTagBtn = e.target.closest('[data-note-tag]');
    if (noteTagBtn) {
      const tag = noteTagBtn.dataset.noteTag;
      state.selectedNoteTag = state.selectedNoteTag === tag ? '' : tag;
      syncNoteTagChips();
      return;
    }

    const ideaChip = e.target.closest('[data-idea]');
    if (ideaChip) {
      $('#slot-input-title').value = ideaChip.dataset.idea;
      return;
    }
  });

  // Top bar buttons
  $('#btn-refresh')?.addEventListener('click', () => loadData(true));
  $('#btn-theme')?.addEventListener('click', () =>
    applyTheme(state.theme === 'dark' ? 'light' : 'dark')
  );
  $('#btn-install-top')?.addEventListener('click', triggerInstall);
  $('#btn-install-settings')?.addEventListener('click', triggerInstall);
  $('#btn-banner-install')?.addEventListener('click', triggerInstall);
  $('#btn-banner-close')?.addEventListener('click', () => {
    $('#install-banner')?.classList.add('hidden');
    localStorage.setItem('wb_hide_install_banner', '1');
  });

  // Settings toggles
  const showOrigToggle = $('#toggle-show-orig');
  if (showOrigToggle) {
    showOrigToggle.checked = state.showOriginalDefault;
    showOrigToggle.addEventListener('change', () => {
      state.showOriginalDefault = showOrigToggle.checked;
      localStorage.setItem('wb_show_orig', state.showOriginalDefault ? '1' : '0');
      renderNews();
      renderTwitter();
    });
  }

  $('#toggle-dark-mode')?.addEventListener('change', (e) => {
    applyTheme(e.target.checked ? 'dark' : 'light');
  });

  $('#btn-force-sync')?.addEventListener('click', async () => {
    if ('caches' in window) {
      const keys = await caches.keys();
      await Promise.all(keys.map((k) => caches.delete(k)));
    }
    await loadData(true);
  });

  // Slot modal
  $('#slot-modal-close')?.addEventListener('click', closeSlotModal);
  $('#slot-modal')?.addEventListener('click', (e) => {
    if (e.target.id === 'slot-modal') closeSlotModal();
  });
  $('#slot-btn-save')?.addEventListener('click', () => {
    if (!state.editingSlot) return;
    const title = $('#slot-input-title').value.trim();
    const desc = $('#slot-input-desc').value.trim();
    localStorage.setItem(`wb_slot_${state.editingSlot}`, JSON.stringify({ title, desc }));
    renderHome();
    closeSlotModal();
    showToast('已保存板块规划');
  });
  $('#slot-btn-reset')?.addEventListener('click', () => {
    if (!state.editingSlot) return;
    localStorage.removeItem(`wb_slot_${state.editingSlot}`);
    renderHome();
    closeSlotModal();
    showToast('已恢复默认空位');
  });

  // News archive note modal
  $('#note-modal-close')?.addEventListener('click', closeNoteModal);
  $('#note-modal')?.addEventListener('click', (e) => {
    if (e.target.id === 'note-modal') closeNoteModal();
  });
  $('#note-btn-save')?.addEventListener('click', () => {
    if (!state.editingNoteItem) return;
    const { item, categoryId } = state.editingNoteItem;
    const note = ($('#note-input-text')?.value || '').trim();
    const { created } = upsertArchivedNews(item, categoryId, {
      tag: state.selectedNoteTag,
      note,
    });
    closeNoteModal();
    renderHome();
    renderNews();
    renderSettings();
    showToast(created ? '已标记并留档' : '已更新标记与备注');
  });
  $('#note-btn-remove')?.addEventListener('click', () => {
    if (!state.editingNoteItem) return;
    const { item } = state.editingNoteItem;
    removeArchivedNews(item.id, item.url);
    closeNoteModal();
    renderHome();
    renderNews();
    renderSettings();
    showToast('已移出留档');
  });

  // Archive search & export/import
  $('#archive-search')?.addEventListener('input', (e) => {
    state.archiveQuery = e.target.value || '';
    renderNews();
  });
  $('#btn-archive-export-md')?.addEventListener('click', () => {
    const items = getFilteredArchiveItems();
    if (!items.length) return showToast('当前没有可导出的留档');
    const md = buildArchiveMarkdown(items);
    const stamp = formatNowCST().slice(0, 10);
    downloadTextFile(`news-archive-${stamp}.md`, md, 'text/markdown;charset=utf-8');
    showToast(`已导出 ${items.length} 条为 Markdown`);
  });
  $('#btn-archive-copy-md')?.addEventListener('click', async () => {
    const items = getFilteredArchiveItems();
    if (!items.length) return showToast('当前没有可复制的留档');
    const md = buildArchiveMarkdown(items);
    try {
      await navigator.clipboard.writeText(md);
      showToast(`已复制 ${items.length} 条 Markdown 留档`);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = md;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
      showToast(`已复制 ${items.length} 条 Markdown 留档`);
    }
  });
  $('#btn-archive-export-json')?.addEventListener('click', () => {
    if (!state.archivedNews.length) return showToast('暂无留档可备份');
    const stamp = formatNowCST().slice(0, 10);
    const payload = JSON.stringify(
      { version: 1, exportedAt: new Date().toISOString(), items: state.archivedNews },
      null,
      2
    );
    downloadTextFile(`news-archive-backup-${stamp}.json`, payload, 'application/json;charset=utf-8');
    showToast(`已备份 ${state.archivedNews.length} 条 JSON 留档`);
  });
  $('#btn-archive-import-json')?.addEventListener('click', () => {
    $('#archive-import-input')?.click();
  });
  $('#archive-import-input')?.addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      const list = Array.isArray(parsed) ? parsed : parsed?.items;
      if (!Array.isArray(list)) throw new Error('invalid');
      let imported = 0;
      for (const entry of list.reverse()) {
        if (!entry || !entry.title) continue;
        if (findArchivedEntry(entry.id, entry.url)) continue;
        state.archivedNews.unshift({
          ...entry,
          id: entry.id || `imp_${Date.now()}_${imported}`,
          archivedAt: entry.archivedAt || new Date().toISOString(),
          archivedAtCST: entry.archivedAtCST || formatNowCST(),
        });
        imported += 1;
      }
      saveArchivedNews();
      renderHome();
      renderNews();
      renderSettings();
      showToast(imported ? `成功导入 ${imported} 条留档` : '无新增条目（均已存在）');
    } catch {
      showToast('导入失败：JSON 格式无效');
    }
  });

  window.addEventListener('hashchange', () => {
    const target = location.hash.replace('#', '');
    if (target && target !== state.view) navigate(target);
  });
}

/* Boot */
function init() {
  loadArchivedNews();
  applyTheme(state.theme);
  bindEvents();
  setupPWA();
  setupPullToRefresh();
  updateClock();
  setInterval(updateClock, 30000);

  const initialView = location.hash.replace('#', '') || 'home';
  navigate(initialView);
  loadData(false);
}

init();
