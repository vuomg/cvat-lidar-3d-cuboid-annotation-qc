/* Giao dien cuboid-qc trong trang CVAT (Shadow DOM, khong dung innerHTML cho du lieu dong).
 * Logic thuan nam trong lib.js (co test bang Node). */
(function () {
  'use strict';
  const L = self.QcLib;
  if (!L || window.__cuboidQcLoaded) return;
  window.__cuboidQcLoaded = true;

  const SEV_COLOR = { ERROR: '#ef5350', WARNING: '#ffb74d', INFO: '#8b93a1' };
  const state = { job: null, open: sessionStorage.getItem('cuboidQcOpen') === '1', busy: false, last: null,
                  lastApply: false, showRules: false, rules: null, rulesErr: '', rulesMsg: '', rulesBusy: false, draft: null, confirmReset: false, pendingPreset: '', filter: { severity: '', issue: '' }, msg: '', err: '', policy: 'conservative' };
  const NL = String.fromCharCode(10);
  let host = null;
  let els = {};

  // Chu thich ngan cho tung loai co (hien khi re chuot vao nhan loc va ten loi)
  const ISSUE_HELP = {
    LOW_LIDAR_PTS: 'Box chứa quá ít điểm LiDAR so với vật cùng loại ở khoảng cách đó: box lệch, thừa hoặc vật không tồn tại.',
    BAD_SIZE: 'Kích thước ngoài khoảng của class (bảng 4.3 trong guideline).',
    OVERLAP: 'Hai box chồng lên nhau nhiều bất thường.',
    HEADING_REVERSED: 'Hướng box ngược với hướng xe đang chạy (cần ego pose).',
    BOX_OFFSET: 'Tâm box lệch khỏi đám điểm LiDAR.',
    TRACK_SIZE_DRIFT: 'Kích thước đổi giữa các keyframe của cùng một track (guideline: giữ nguyên ±5%).',
    YAW_JUMP: 'Hướng (yaw) nhảy đột ngột giữa hai keyframe.',
    IMPLAUSIBLE_MOTION: 'Vận tốc suy ra từ các keyframe vô lý với loại vật này.',
    LONG_OCCLUSION: 'Bị che quá 6 keyframe mà vẫn giữ cùng ID: nên kết thúc track và tạo track mới.',
    OUT_OF_SCOPE: 'Box nằm ngoài phạm vi gán nhãn của class (50/40/30 m); lẽ ra phải đặt Outside.',
  };
  const helpOf = (i) => ISSUE_HELP[i] || i;

  /** Loi ket noi / token: tra ve huong dan co nut mo Tuy chon. */
  function fixHint(err) {
    if (/Token không hợp lệ/i.test(err)) return 'Token sai hoặc chưa dán. Chạy scripts/copy_token.ps1 rồi dán vào Tùy chọn.';
    if (/Không kết nối được server/i.test(err)) return 'Server QC chưa chạy: mở terminal ở thư mục repo, chạy "docker compose up -d", rồi bấm Chạy QC lại.';
    return '';
  }

  /** Nhay toi loi truoc / sau trong danh sach dang hien (theo thu tu hien thi). */
  function step(dir) {
    const r = state.last && state.last.result;
    if (!r) return;
    const flat = L.groupByFrame(L.filterItems(r.items, state.filter), state.uiIds).flatMap((g) => g.items);
    if (!flat.length) return;
    const at = flat.findIndex((it) => it.token === state.active);
    go(flat[at < 0 ? (dir > 0 ? 0 : flat.length - 1) : (at + dir + flat.length) % flat.length]);
  }

  // ---------------------------------------------------------------- ket noi
  const STALE = 'Extension vừa được nạp lại hoặc cập nhật. Hãy tải lại trang (F5) rồi thử lại.';
  function friendly(e) {
    return /context invalidated|receiving end does not exist/i.test(e && e.message) ? new Error(STALE) : e;
  }

  function sendBg(msg) {
    return new Promise((resolve, reject) => {
      try {
        chrome.runtime.sendMessage(msg, (r) => {
          const e = chrome.runtime.lastError;
          if (e) reject(friendly(new Error(e.message))); else resolve(r);
        });
      } catch (e) { reject(friendly(e)); }
    });
  }

  /** Goi server QC: qua service worker; neu khong co chrome.runtime (che do thu nghiem) thi goi truc tiep. */
  const server = {
    async call(method, path, o) {
      const opts = o || {};
      if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.sendMessage) {
        const r = await sendBg({ type: 'qc-call', method, path, json: opts.json || null,
                                 bytesB64: opts.bytes ? L.bytesToBase64(opts.bytes) : null });
        if (!r) throw new Error('Extension không phản hồi (tải lại trang?)');
        if (r.networkError) throw new Error(r.networkError);
        return { status: r.status, json: r.json };
      }
      const dev = window.__QC_DEV;
      if (!dev) throw new Error('Không có chrome.runtime và không có window.__QC_DEV');
      const headers = { 'X-QC-Token': dev.token, 'X-QC-Client': 'cuboid-qc-extension' };
      let body;
      if (opts.bytes) body = opts.bytes;
      else if (opts.json) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(opts.json); }
      const r = await fetch(dev.url + path, { method, headers, body });
      let json = null;
      try { json = await r.json(); } catch (e) { /* khong phai JSON */ }
      return { status: r.status, json };
    },
  };

  function makeCvat(origin) {
    const accept = { Accept: 'application/vnd.cvat+json' };
    const fail = (r, what) => new Error(`${what}: HTTP ${r.status}`);
    return {
      async getJson(path) {
        const r = await fetch(origin + path, { credentials: 'same-origin', headers: accept });
        if (!r.ok) throw fail(r, 'GET ' + path);
        return r.json();
      },
      async getBytes(path) {
        const r = await fetch(origin + path, { credentials: 'same-origin' });
        if (!r.ok) throw fail(r, 'GET ' + path);
        return new Uint8Array(await r.arrayBuffer());
      },
      async patchJson(path, body) {
        const r = await fetch(origin + path, {
          method: 'PATCH', credentials: 'same-origin',
          headers: { ...accept, 'Content-Type': 'application/json', 'X-CSRFToken': L.csrfFromCookie(document.cookie) },
          body: JSON.stringify(body),
        });
        if (!r.ok) {
          let detail = '';
          try { detail = (await r.text()).slice(0, 200); } catch (e) { /* bo qua */ }
          throw new Error(`PATCH ${path}: HTTP ${r.status} ${detail}`);
        }
      },
    };
  }

  // ---------------------------------------------------------------- DOM
  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k === 'class') el.className = v;
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else if (v !== false && v !== null && v !== undefined) el.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat(Infinity)) if (kid !== null && kid !== undefined && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    return el;
  }

  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; font-family: system-ui, "Segoe UI", Roboto, sans-serif; }
    .panel { --bg:#171a21; --bg2:#1e222b; --bg3:#272c38; --line:#2c3240; --tx:#e8eaf0; --mut:#8e97a8;
             --err:#ff6b6b; --warn:#ffb454; --ok:#4cc38a; --acc:#5aa9ff; }
    .fab { position: fixed; left: 64px; bottom: 16px; width: 44px; height: 44px; border-radius: 14px; border: 0;
           background: linear-gradient(135deg,#2fa36b,#1f7a52); color: #fff; font-weight: 800; font-size: 13px; letter-spacing: .5px;
           cursor: pointer; z-index: 2147483000; box-shadow: 0 4px 14px rgba(0,0,0,.45); transition: transform .12s; }
    .fab:hover { transform: translateY(-1px) scale(1.04); }
    .fab .n { position: absolute; top: -6px; right: -6px; background: #ff6b6b; border-radius: 10px; font-size: 10.5px;
              padding: 1px 6px; font-weight: 700; box-shadow: 0 1px 4px rgba(0,0,0,.4); }
    .panel { position: fixed; left: 16px; bottom: 70px; width: 420px; max-height: 78vh; display: flex; flex-direction: column;
             background: var(--bg); color: var(--tx); border: 1px solid var(--line); border-radius: 12px; z-index: 2147483000;
             box-shadow: 0 12px 36px rgba(0,0,0,.55); font-size: 13px; overflow: hidden; }
    .hd { display: flex; align-items: center; gap: 8px; padding: 11px 12px 11px 14px; background: var(--bg2); border-bottom: 1px solid var(--line); }
    .hd .ttl { font-weight: 700; font-size: 14px; }
    .hd .job { background: var(--bg3); color: var(--mut); border-radius: 10px; padding: 1px 9px; font-size: 11.5px; }
    .hd .x { margin-left: auto; width: 26px; height: 26px; border-radius: 6px; background: none; border: 0; color: var(--mut); font-size: 17px; cursor: pointer; }
    .hd .x:hover { background: var(--bg3); color: var(--tx); }
    .acts { display: flex; gap: 8px; padding: 12px 14px 10px; }
    button.b { font-size: 13px; border-radius: 8px; padding: 8px 12px; cursor: pointer; border: 1px solid var(--line);
               background: var(--bg3); color: var(--tx); transition: border-color .12s, background .12s; }
    button.b:hover:not([disabled]) { border-color: var(--acc); }
    button.b[disabled] { opacity: .45; cursor: default; }
    button.b.primary { flex: 1; background: var(--ok); border-color: var(--ok); color: #06210f; font-weight: 700; }
    button.b.primary:hover:not([disabled]) { background: #62d69d; border-color: #62d69d; }
    button.b.ghost { background: transparent; }
    button.b.sm { padding: 4px 9px; font-size: 12px; border-radius: 6px; }
    .spin { display: inline-block; width: 12px; height: 12px; margin-right: 7px; vertical-align: -2px; border-radius: 50%;
            border: 2px solid rgba(255,255,255,.25); border-top-color: var(--acc); animation: sp .8s linear infinite; }
    @keyframes sp { to { transform: rotate(360deg); } }
    .status { padding: 0 14px 8px; color: var(--mut); font-size: 12px; line-height: 1.45; }
    .status.err { color: var(--err); white-space: pre-wrap; }
    .hint { margin: 0 14px 10px; padding: 8px 10px; background: #33290f; border: 1px solid #5b4716; color: #ffd27a;
            border-radius: 8px; font-size: 12px; display: flex; gap: 8px; align-items: center; }
    .hint span { flex: 1; }
    .warnbox { margin: 0 14px 8px; padding: 6px 10px; background: #33290f; color: #ffd27a; border-radius: 8px; font-size: 12px; }
    .cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; padding: 2px 14px 10px; }
    .card { background: var(--bg2); border: 1px solid var(--line); border-radius: 10px; padding: 7px 10px; cursor: pointer; text-align: left; color: var(--tx); }
    .card .v { font-size: 20px; font-weight: 800; line-height: 1.15; }
    .card .k { font-size: 11px; color: var(--mut); }
    .card.e .v { color: var(--err); } .card.w .v { color: var(--warn); }
    .card.on { border-color: var(--acc); background: var(--bg3); }
    .chips { padding: 0 14px 8px; display: flex; gap: 6px; flex-wrap: wrap; }
    .chip { background: var(--bg2); border: 1px solid var(--line); border-radius: 12px; padding: 2px 9px; font-size: 11.5px; cursor: pointer; color: var(--mut); }
    .chip b { color: var(--tx); margin-left: 3px; }
    .chip.on { border-color: var(--acc); color: var(--tx); background: var(--bg3); }
    .bar { display: flex; align-items: center; gap: 6px; padding: 6px 14px; border-top: 1px solid var(--line); background: var(--bg2); }
    .bar .cnt { margin-left: auto; color: var(--mut); font-size: 12px; }
    .list { overflow: auto; flex: 1; min-height: 70px; scrollbar-width: thin; scrollbar-color: #3a4152 transparent; }
    .fh { position: sticky; top: 0; z-index: 1; display: flex; align-items: center; gap: 8px; padding: 5px 14px; cursor: pointer;
          background: var(--bg); border-bottom: 1px solid var(--line); font-size: 11.5px; font-weight: 700; color: var(--mut);
          text-transform: uppercase; letter-spacing: .4px; }
    .fh:hover { color: var(--tx); } .fh .c { margin-left: auto; font-weight: 400; text-transform: none; letter-spacing: 0; }
    .it { display: flex; gap: 10px; margin: 6px 10px; padding: 8px 10px; border-radius: 10px; background: var(--bg2);
          border: 1px solid var(--line); border-left: 4px solid var(--mut); cursor: pointer; }
    .it:hover { background: #222733; } .it.act { border-color: var(--acc); background: #232b3b; }
    .it.ERROR { border-left-color: var(--err); } .it.WARNING { border-left-color: var(--warn); }
    .grow { flex: 1; min-width: 0; }
    .cid { align-self: flex-start; flex: none; min-width: 38px; text-align: center; border-radius: 6px; padding: 2px 6px;
           font-size: 12px; font-weight: 700; background: #2b3955; color: #cfe4ff; }
    .cid.na { background: var(--bg3); color: var(--mut); font-weight: 400; }
    .t { font-weight: 650; font-size: 13px; } .m { color: var(--mut); font-size: 11.5px; margin-top: 1px; }
    .note { color: #b4bbc9; font-size: 12px; margin-top: 3px; word-break: break-word; }
    .fix { margin-top: 5px; color: var(--ok); font-size: 12px; }
    .auto { background: #1b3b2b; border-radius: 8px; padding: 0 6px; margin-left: 5px; font-size: 11px; }
    .empty { padding: 26px 20px; color: var(--mut); text-align: center; line-height: 1.6; }
    .empty .big { font-size: 26px; display: block; margin-bottom: 4px; }
    .foot { padding: 10px 14px; border-top: 1px solid var(--line); background: var(--bg2); display: flex; gap: 10px; align-items: center; }
    .foot .tx { flex: 1; font-size: 12px; color: var(--mut); line-height: 1.35; }
    .foot .tx b { color: var(--tx); }
    .rules { overflow: auto; flex: 1; padding: 4px 14px 12px; scrollbar-width: thin; scrollbar-color: #3a4152 transparent; }
    .presetbox { margin: 8px 0 4px; } .presetbox select { width: 100%; margin: 4px 0; background: var(--bg2); color: var(--tx); border: 1px solid var(--line); border-radius: 8px; padding: 6px 8px; font-size: 12.5px; }
    .presetbox .d { color: #b4bbc9; font-size: 12px; }
    .ridrow { display: flex; align-items: center; gap: 8px; padding: 8px 0 2px; font-size: 12.5px; }
    .ridrow b { font-family: ui-monospace, Consolas, monospace; color: var(--acc); }
    .rule .n.tg { display: flex; align-items: center; gap: 7px; cursor: pointer; }
    .rule input[type=checkbox] { accent-color: #4cc38a; width: 15px; height: 15px; margin: 0; }
    .flds { margin-top: 6px; display: flex; flex-direction: column; gap: 5px; }
    .fld { display: grid; grid-template-columns: 1fr 86px; gap: 2px 8px; align-items: center; font-size: 12px; color: #b4bbc9; }
    .fld:has(input[type=checkbox]) { display: flex; gap: 7px; }
    .fld input[type=number] { background: var(--bg); color: var(--tx); border: 1px solid var(--line); border-radius: 6px; padding: 3px 6px; font-size: 12px; width: 86px; }
    .fld input[type=number]:focus { outline: none; border-color: var(--acc); }
    .fld input[disabled] { opacity: .5; }
    .fld i { grid-column: 1 / -1; font-style: normal; font-size: 11px; color: var(--mut); }
    .fld.chg span:first-child { color: var(--warn); }
    .acts2 { display: flex; gap: 8px; margin-top: 12px; flex-wrap: wrap; position: sticky; bottom: -12px; padding: 8px 0 10px; background: var(--bg); border-top: 1px solid var(--line); }
    .rules h4 { margin: 12px 0 5px; font-size: 11.5px; color: var(--mut); text-transform: uppercase; letter-spacing: .4px; }
    .kv { display: grid; grid-template-columns: 120px 1fr; gap: 3px 8px; font-size: 12px; }
    .kv span:nth-child(odd) { color: var(--mut); }
    .rule { background: var(--bg2); border: 1px solid var(--line); border-radius: 8px; padding: 6px 10px; margin-bottom: 6px; }
    .rule.off { opacity: .55; }
    .rule .n { font-weight: 650; font-size: 12.5px; } .rule .n i { font-style: normal; font-weight: 400; color: var(--mut); font-size: 11px; margin-left: 6px; }
    .rule .m { overflow-wrap: anywhere; }
    .rule .d { color: #b4bbc9; font-size: 12px; margin-top: 2px; }
    .tag { display: inline-block; border-radius: 8px; padding: 0 7px; font-size: 11px; margin-left: 6px; background: #1b3b2b; color: var(--ok); }
    .tag.off { background: #3a3320; color: var(--warn); }
    details { font-size: 12px; } details summary { cursor: pointer; color: var(--acc); }
    table.sz { border-collapse: collapse; margin-top: 6px; width: 100%; font-size: 11.5px; }
    table.sz td, table.sz th { padding: 2px 6px; border-bottom: 1px solid var(--line); text-align: left; }
    table.sz th { color: var(--mut); font-weight: 600; }
    button.b.write { background: var(--acc); border-color: var(--acc); color: #04172e; font-weight: 700; }
  `;

  // Ten de doc cua tung loai co
  const ISSUE_NAME = {
    LOW_LIDAR_PTS: 'Ít điểm LiDAR', BAD_SIZE: 'Kích thước bất thường', OVERLAP: 'Hai box chồng nhau',
    HEADING_REVERSED: 'Hướng bị ngược', BOX_OFFSET: 'Box lệch khỏi điểm', TRACK_SIZE_DRIFT: 'Kích thước đổi trong track',
    YAW_JUMP: 'Hướng nhảy đột ngột', IMPLAUSIBLE_MOTION: 'Chuyển động vô lý', LONG_OCCLUSION: 'Che quá lâu',
    OUT_OF_SCOPE: 'Ngoài phạm vi gán nhãn',
  };
  const nameOf = (i) => ISSUE_NAME[i] || i;

  /** replaceChildren nhung bo qua null / false (tranh chu "null" lot vao giao dien). */
  function put(el, ...nodes) {
    el.replaceChildren(...nodes.flat().filter((n) => n !== null && n !== undefined && n !== false));
  }

  // ---------------------------------------------------------------- luu ket qua qua cac lan tai lai trang
  const storeKey = () => `cuboidQc:last:${state.job.origin}:${state.job.jobId}`;

  function saveLast() {
    try {
      const r = state.last.result;     // khong luu `plan` (co the rat lon); ghi can chay lai QC de co ke hoach
      sessionStorage.setItem(storeKey(), JSON.stringify({ ts: Date.now(), apply: state.lastApply,
        result: { summary: r.summary, items: r.items, warnings: r.warnings, can_write: r.can_write, stats: r.stats,
                  rules_id: r.rules_id, rules_modified: r.rules_modified, preset: r.preset } }));
    } catch (e) { /* day bo nho: bo qua, chi mat tinh nang khoi phuc */ }
  }

  function restoreLast() {
    try {
      const raw = sessionStorage.getItem(storeKey());
      if (!raw) return;
      const o = JSON.parse(raw);
      state.last = { result: { ...o.result, plan: null }, restoredAt: o.ts };
      state.lastApply = !!o.apply;
    } catch (e) { /* du lieu hong: bo qua */ }
  }

  function build() {
    host = h('div', { id: 'cuboid-qc-root' });
    for (const ev of ['keydown', 'keyup', 'keypress']) host.addEventListener(ev, (e) => e.stopPropagation());   // khong kich hoat phim tat CVAT
    const root = host.attachShadow({ mode: 'open' });
    els.fab = h('button', { class: 'fab', title: 'Cuboid QC', onclick: toggle }, 'QC');
    els.panel = h('div', { class: 'panel' });
    root.append(h('style', {}, CSS), els.fab, els.panel);
    document.documentElement.append(host);
  }

  function issueCounts() {
    const r = state.last && state.last.result;
    return r ? r.summary.by_issue : {};
  }

  function toggleRules() {
    state.showRules = !state.showRules;
    if (state.showRules && !state.rules) loadRules();
    render();
  }

  async function loadRules() {
    state.rulesErr = '';
    try {
      const r = await server.call('GET', '/rules');
      if (r.status !== 200) throw new Error(r.json && r.json.error ? r.json.error : 'HTTP ' + r.status);
      state.rules = r.json;
      initDraft();
    } catch (e) { state.rulesErr = e.message; }
    render();
  }

  const fmt = (v) => (v !== null && typeof v === 'object' ? JSON.stringify(v).replace(/"/g, '') : String(v));

  const presetName = (id) => {
    const p = state.rules && (state.rules.presets || []).find((x) => x.id === id);
    return p ? p.name : (id || 'Tùy chỉnh');
  };

  /** Ban nhap cua form luat: tach khoi state.rules cho den khi bam Luu. */
  function initDraft() {
    const R = state.rules;
    state.draft = R ? { values: { ...R.values }, disabled: [...R.disabled] } : null;
    state.rulesMsg = ''; state.rulesErr = ''; state.confirmReset = false; state.pendingPreset = '';
  }

  function draftDirty() {
    const R = state.rules, d = state.draft;
    if (!R || !d) return false;
    return JSON.stringify(R.values) !== JSON.stringify(d.values) ||
      JSON.stringify([...R.disabled].sort()) !== JSON.stringify([...d.disabled].sort());
  }

  async function saveRules(body) {
    state.rulesBusy = true; state.rulesErr = ''; state.rulesMsg = '';
    render();
    try {
      const r = await server.call('PUT', '/rules', { json: body });
      if (r.status !== 200) throw new Error(r.json && r.json.error ? r.json.error : 'HTTP ' + r.status);
      state.rules = r.json;
      initDraft();
      state.rulesMsg = body.preset ? `Đã chuyển sang bộ luật "${presetName(body.preset)}". Bấm "Chạy lại QC" để áp dụng.` :
        body.reset ? 'Đã khôi phục luật mặc định.' : 'Đã lưu luật. Bấm "Chạy lại QC" để áp dụng cho job.';
    } catch (e) { state.rulesErr = e.message; }
    state.rulesBusy = false;
    render();
  }

  function rulesView() {
    const R = state.rules;
    if (!R && state.rulesErr) {
      const hint = fixHint(state.rulesErr);
      return h('div', { class: 'rules' }, h('div', { class: 'status err', style: 'padding:8px 0' }, state.rulesErr),
        hint ? h('div', { class: 'hint', style: 'margin:0' }, h('span', {}, hint),
          h('button', { class: 'b sm', onclick: () => sendBg({ type: 'qc-open-options' }).catch(() => {}) }, 'Mở Tùy chọn')) : null);
    }
    if (!R) return h('div', { class: 'rules' }, h('div', { class: 'empty' }, h('span', { class: 'spin' }), 'Đang tải luật...'));
    if (!state.draft) initDraft();
    const D = state.draft;
    const dirty = draftDirty();
    const meta = R.profile_meta || {};
    const sizes = Object.entries(R.size_ranges || {});
    const isOff = (id) => D.disabled.includes(id);
    const toggle = (id, on) => {
      D.disabled = on ? D.disabled.filter((x) => x !== id) : [...D.disabled, id];
      render();
    };
    const setVal = (k, v) => { D.values[k] = v; render(); };

    const field = (k) => {
      const sp = R.editable[k];
      const cur = D.values[k];
      const changed = cur !== sp.default;
      if (sp.type === 'bool') {
        return h('label', { class: 'fld' + (changed ? ' chg' : '') },
          h('input', { type: 'checkbox', checked: !!cur, disabled: state.rulesBusy, onchange: (e) => setVal(k, e.target.checked) }),
          h('span', {}, sp.label));
      }
      return h('label', { class: 'fld' + (changed ? ' chg' : '') },
        h('span', {}, sp.label),
        h('input', { type: 'number', value: String(cur), step: sp.type === 'int' ? '1' : 'any', min: String(sp.min), max: String(sp.max),
                     disabled: state.rulesBusy || isOff(sp.check),
                     onchange: (e) => { const n = Number(e.target.value); setVal(k, Number.isFinite(n) && e.target.value !== '' ? n : sp.default); } }),
        h('i', {}, `${sp.min}–${sp.max}` + (changed ? ` · mặc định ${sp.default}` : '')));
    };

    const presets = R.presets || [];
    const cur = presets.find((p) => p.id === R.preset);
    const pickPreset = (id) => {
      if (id === R.preset) return;
      if (R.modified || dirty) { state.pendingPreset = id; render(); } else saveRules({ preset: id });
    };
    const presetBox = presets.length ? h('div', { class: 'presetbox' },
      h('div', { class: 'm' }, 'Bộ luật'),
      h('select', { disabled: state.rulesBusy, onchange: (e) => pickPreset(e.target.value) },
        R.preset ? null : h('option', { value: '', selected: true }, 'Tùy chỉnh (khởi động bằng --profile/--config)'),
        presets.map((p) => h('option', { value: p.id, selected: p.id === R.preset }, p.name))),
      cur ? h('div', { class: 'd' }, cur.desc) : null,
      state.pendingPreset ? h('div', { class: 'hint', style: 'margin:6px 0 0' },
        h('span', {}, `Chuyển sang "${presetName(state.pendingPreset)}" sẽ bỏ các chỉnh sửa luật hiện tại.`),
        h('button', { class: 'b sm', onclick: () => saveRules({ preset: state.pendingPreset }) }, 'Chuyển'),
        h('button', { class: 'b sm ghost', onclick: () => { state.pendingPreset = ''; render(); } }, 'Hủy')) : null) : null;

    return h('div', { class: 'rules' },
      presetBox,
      h('div', { class: 'ridrow' },
        h('span', {}, 'Mã luật ', h('b', {}, R.rules_id + (R.modified ? '*' : ''))),
        R.modified ? h('span', { class: 'tag off' }, 'đã chỉnh so với mặc định') : h('span', { class: 'tag' }, 'mặc định')),
      state.rulesErr ? h('div', { class: 'status err', style: 'padding:6px 0' }, state.rulesErr) : null,
      state.rulesMsg ? h('div', { class: 'status', style: 'padding:6px 0;color:var(--ok)' }, state.rulesMsg) : null,

      h('h4', {}, `Các kiểm tra (${R.checks.filter((c) => !isOff(c.id)).length}/${R.checks.length})`),
      R.checks.map((c) => {
        const off = isOff(c.id);
        const fields = Object.keys(R.editable).filter((k) => R.editable[k].check === c.id);
        return h('div', { class: 'rule' + (off || !c.enabled ? ' off' : '') },
          h('label', { class: 'n tg' },
            h('input', { type: 'checkbox', checked: !off, disabled: state.rulesBusy, onchange: (e) => toggle(c.id, e.target.checked) }),
            c.name, h('i', {}, c.id),
            !c.enabled ? h('span', { class: 'tag off' }, 'chưa chạy: cần ego pose') : null),
          h('div', { class: 'd' }, c.rule),
          fields.length ? h('div', { class: 'flds' }, fields.map(field)) : null);
      }),

      h('div', { class: 'acts2' },
        h('button', { class: 'b write', disabled: !dirty || state.rulesBusy,
                      onclick: () => saveRules({ values: D.values, disabled: D.disabled }) }, dirty ? 'Lưu luật' : 'Chưa có thay đổi'),
        dirty ? h('button', { class: 'b ghost', disabled: state.rulesBusy, onclick: () => { initDraft(); render(); } }, 'Hoàn tác') : null,
        R.modified ? (state.confirmReset ?
          h('button', { class: 'b warn', disabled: state.rulesBusy, onclick: () => saveRules({ reset: true }) }, 'Chắc chắn khôi phục?') :
          h('button', { class: 'b ghost', disabled: state.rulesBusy, onclick: () => { state.confirmReset = true; render(); } }, 'Khôi phục mặc định')) : null),
      h('div', { class: 'm', style: 'margin-top:6px' }, 'Luật lưu trên server và dùng chung cho mọi người. Mỗi lần chạy QC ghi kèm mã luật vào ghi chú cờ.'),

      h('h4', {}, 'Cấu hình cố định (sửa bằng file)'),
      h('div', { class: 'kv' },
        h('span', {}, 'Profile'), h('span', {}, R.profile || '-'),
        h('span', {}, 'Ngưỡng (config)'), h('span', {}, R.config || '-'),
        h('span', {}, 'Bảng guideline'), h('span', {}, `${R.guideline_file} (#${R.guideline_hash})`),
        h('span', {}, 'Nguồn kích thước'), h('span', {}, R.size_source === 'guideline' ? 'Bảng guideline 4.3 ± sai số' : 'Thống kê từ dữ liệu'),
        h('span', {}, 'Ego pose'), h('span', {}, R.has_ego_pose ? 'Có' : 'Không (tắt kiểm tra hướng theo vận tốc)'),
        meta.source ? [h('span', {}, 'Số điểm LiDAR kỳ vọng lấy từ'), h('span', {}, `${meta.n_boxes || '?'} box, ${meta.source}`)] : null),
      sizes.length ? h('details', {}, h('summary', {}, `Khoảng kích thước từng class (${sizes.length})`),
        h('table', { class: 'sz' }, h('tr', {}, h('th', {}, 'Class'), h('th', {}, 'w (m)'), h('th', {}, 'l (m)'), h('th', {}, 'h (m)')),
          sizes.map(([c, d]) => h('tr', {}, h('td', {}, c.replace(/^(vehicle|human|movable_object)\./, '')),
            (d || []).map((x) => h('td', {}, x[0].toFixed(2) + ' – ' + x[1].toFixed(2))))))) : null);
  }

  function render() {
    if (!host) return;
    host.style.display = state.job ? '' : 'none';
    const r = state.last && state.last.result;
    put(els.fab, 'QC', r && r.summary.flagged ? h('span', { class: 'n' }, r.summary.flagged) : null);
    els.panel.style.display = state.open ? '' : 'none';
    if (!state.open) return;

    // ket qua khoi phuc sau khi tai lai trang khong con ke hoach (plan): khi bam Ghi se tu chay lai QC de tinh
    const canWrite = !!(r && r.can_write && (!r.plan || L.planSteps(r.plan).length)) && !state.busy;
    const items = r ? L.filterItems(r.items, state.filter) : [];
    const issues = Object.keys(issueCounts());
    const bySev = r ? r.summary.by_severity || {} : {};

    const header = h('div', { class: 'hd' }, h('span', { class: 'ttl' }, 'Cuboid QC'),
      state.job ? h('span', { class: 'job' }, `job ${state.job.jobId}`) : null,
      h('button', { class: 'b sm ghost', style: 'margin-left:auto', onclick: toggleRules,
                    title: 'Xem các luật và ngưỡng server đang áp dụng' }, state.showRules ? '← Kết quả' : 'Luật đang áp dụng'),
      h('button', { class: 'x', style: 'margin-left:0', onclick: toggle, title: 'Đóng' }, '×'));
    if (state.showRules) { put(els.panel, header, rulesView()); return; }

    const acts = h('div', { class: 'acts' },
      h('button', { class: 'b primary', disabled: state.busy, onclick: () => run(false) },
        state.busy ? h('span', { class: 'spin' }) : null, state.busy ? 'Đang chạy...' : (r ? 'Chạy lại QC' : 'Chạy QC')),
      h('button', { class: 'b ghost', disabled: state.busy, onclick: () => run(true),
                    title: state.policy === 'all' ? 'Chính sách "all": áp dụng mọi gợi ý (có thể làm hỏng nhãn đúng)' :
                      'Xem trước các sửa an toàn (lật hướng khi ERROR, sửa kích thước theo track). Chưa ghi gì vào job.' },
        'Xem trước tự sửa'));

    const status = [];
    if (state.busy && state.msg) status.push(h('div', { class: 'status' }, state.msg));
    else if (state.msg) status.push(h('div', { class: 'status' }, state.msg));
    if (state.err) {
      status.push(h('div', { class: 'status err' }, state.err));
      const hint = fixHint(state.err);
      if (hint) status.push(h('div', { class: 'hint' }, h('span', {}, hint),
        h('button', { class: 'b sm', onclick: () => sendBg({ type: 'qc-open-options' }).catch(() => {}) }, 'Mở Tùy chọn')));
    }
    if (r && r.rules_id) {
      const stale = state.rules && state.rules.rules_id !== r.rules_id;
      status.push(h('div', { class: 'status' + (stale ? '' : '') },
        'Chạy với bộ luật ', h('b', {}, presetName(r.preset)), ' · mã ',
        h('b', { style: 'font-family:ui-monospace,Consolas,monospace;color:var(--acc)' }, r.rules_id + (r.rules_modified ? '*' : '')),
        r.rules_modified ? ' (đã chỉnh)' : ' (mặc định)'));
      if (stale) status.push(h('div', { class: 'warnbox' }, 'Luật đã đổi sau lần chạy này. Bấm "Chạy lại QC" để cập nhật kết quả.'));
    }
    if (r) {
      if (state.last.restoredAt) {
        const mins = Math.max(0, Math.round((Date.now() - state.last.restoredAt) / 60000));
        status.push(h('div', { class: 'status' }, `Kết quả lưu từ ${mins} phút trước. Bấm "Chạy lại QC" để cập nhật.`));
      }
      for (const w of r.warnings) status.push(h('div', { class: 'warnbox' }, w));
    }

    const setSev = (s) => { state.filter.severity = state.filter.severity === s ? '' : s; render(); };
    const card = (cls, v, k, sev) => h('button', { class: 'card ' + cls + (state.filter.severity === sev && sev ? ' on' : ''),
                                                    onclick: () => (sev ? setSev(sev) : (state.filter.severity = '', render())) },
      h('div', { class: 'v' }, v), h('div', { class: 'k' }, k));
    const cards = r ? h('div', { class: 'cards' },
      card('e', bySev.ERROR || 0, 'Lỗi', 'ERROR'), card('w', bySev.WARNING || 0, 'Cảnh báo', 'WARNING'),
      card('', r.summary.cuboids, 'Cuboid đã kiểm', '')) : null;

    const chips = r && issues.length ? h('div', { class: 'chips' }, issues.map((i) => h('span', {
      class: 'chip' + (state.filter.issue === i ? ' on' : ''), title: helpOf(i),
      onclick: () => { state.filter.issue = state.filter.issue === i ? '' : i; render(); },
    }, nameOf(i), h('b', {}, issueCounts()[i])))) : null;

    const bar = r && r.items.length ? h('div', { class: 'bar' },
      h('button', { class: 'b sm', title: 'Lỗi trước', onclick: () => step(-1) }, '◀ Trước'),
      h('button', { class: 'b sm', title: 'Lỗi sau', onclick: () => step(1) }, 'Sau ▶'),
      h('span', { class: 'cnt' }, `${items.length} / ${r.items.length} mục`)) : null;

    ensureUiIds();
    const itemRow = (it) => {
      const cid = L.uiIdOf(state.uiIds, it);
      return h('div', { class: 'it ' + it.severity + (state.active === it.token ? ' act' : ''), onclick: () => go(it),
                        title: 'Bấm: nhảy tới frame và chọn đối tượng này trong danh sách bên phải của CVAT' },
        h('span', { class: 'cid' + (cid === null ? ' na' : ''),
                    title: cid === null ? 'Chưa xác định được ID trong CVAT' :
                      `ID đối tượng hiển thị ở danh sách bên phải của CVAT (track ${it.track_id !== null && it.track_id !== undefined ? it.track_id : '-'})` },
          cid === null ? '?' : '#' + cid),
        h('div', { class: 'grow' },
          h('div', { class: 't', title: it.issues.map((i) => i + ': ' + helpOf(i)).join(NL) }, it.issues.map(nameOf).join(' · ')),
          h('div', { class: 'm' }, `${it.label} · ${it.severity === 'ERROR' ? 'Lỗi' : 'Cảnh báo'}` + (it.pos ? ` · cách xe ${it.dist} m` : '')),
          h('div', { class: 'note' }, it.notes[0] || ''),
          it.fix ? h('div', { class: 'fix' }, '→ ' + it.fix.text, it.fix.auto ? h('span', { class: 'auto' }, 'tự sửa') : null) : null));
    };
    const groups = r ? L.groupByFrame(items, state.uiIds) : [];
    const list = h('div', { class: 'list' },
      !r ? h('div', { class: 'empty' }, h('span', { class: 'big' }, '🔍'),
        'Bấm ', h('b', {}, 'Chạy QC'), ' để kiểm tra job này.', h('br'), 'Chỉ đọc: chưa ghi gì vào CVAT.') :
      !items.length ? h('div', { class: 'empty' }, h('span', { class: 'big' }, r.items.length ? '🔎' : '✅'),
        r.items.length ? 'Không có mục nào khớp bộ lọc.' : 'Không phát hiện lỗi nào.') :
      groups.map((g) => [
        h('div', { class: 'fh', title: 'Nhảy tới frame này', onclick: () => jumpToFrame(g.frame) },
          `Frame ${g.frame}`, h('span', { class: 'c' }, `${g.items.length} mục`)),
        ...g.items.map(itemRow)]));

    const foot = r ? h('div', { class: 'foot' },
      h('div', { class: 'tx' }, state.lastApply ?
        h('span', {}, h('b', {}, `Sẽ sửa ${r.stats.applied} box`), ` · giữ ${r.stats.skipped} gợi ý cho người quyết định`) :
        h('span', {}, h('b', {}, `${r.summary.flagged} cờ`), ` + ${r.stats.suggestions} cuboid gợi ý sẽ ghi vào job`)),
      h('button', { class: 'b write', disabled: !canWrite, onclick: write },
        state.lastApply ? 'Ghi thay đổi' : 'Ghi vào job')) : null;

    put(els.panel, header, acts, ...status, cards, chips, bar, list, foot);
  }

  // ---------------------------------------------------------------- hanh dong
  function setMsg(msg, err) {
    state.msg = msg || '';
    state.err = err || '';
    render();
  }

  async function run(apply) {
    if (state.busy || !state.job) return;
    state.busy = true;
    state.lastApply = apply;
    setMsg('Bắt đầu...');
    try {
      const out = await L.runQc({ cvat: makeCvat(state.job.origin), server }, {
        jobId: state.job.jobId, origin: state.job.origin, apply, policy: state.policy, onProgress: (m) => setMsg(m) });
      state.last = out;
      state.uiIds = L.uiIdMap(out.annotations);      // ID hien trong danh sach doi tuong cua CVAT (tinh tu cung annotation)
      state.busy = false;
      saveLast();
      setMsg(out.uploaded ? `Đã nạp ${out.uploaded} frame point cloud lần đầu.` : '');
    } catch (e) {
      state.busy = false;
      setMsg('', e.message);
    }
  }

  async function write() {
    if (!state.last || state.busy) return;
    if (!state.last.result.plan) {                 // ket qua khoi phuc: chua co ke hoach ghi -> tinh lai
      await run(state.lastApply);
      if (state.err || !state.last || !state.last.result.plan) return;
    }
    const r = state.last.result;
    const lines = [
      state.lastApply ? `Sẽ GHI THAY ĐỔI TỰ SỬA vào job ${state.job.jobId}: sửa ${r.stats.applied} box.` :
        `Sẽ ghi vào job ${state.job.jobId}: ${r.summary.flagged} cờ (thuộc tính qc_issue / qc_note) và ${r.stats.suggestions} cuboid gợi ý QC_SUGGESTION.`,
      '', 'Hãy LƯU mọi thay đổi chưa lưu trong CVAT trước (Ctrl+S). Trang sẽ tải lại sau khi ghi.',
    ];
    if (state.lastApply && state.policy === 'all') lines.push('', 'CẢNH BÁO: chính sách "all" có thể làm hỏng nhãn đúng.');
    if (!window.confirm(lines.join('\n'))) return;
    state.busy = true;
    try {
      await L.applyPlan(makeCvat(state.job.origin), state.job.jobId, r.plan, (m) => setMsg(m));
      state.busy = false;
      setMsg('Đã ghi vào CVAT. Đang tải lại trang...');
      setTimeout(() => location.reload(), 700);
    } catch (e) {
      state.busy = false;
      setMsg('', e.message);
    }
  }

  /** Dat o 'frame' cua CVAT (antd InputNumber) ve frame n va nhan Enter. Tra ve false neu khong tim thay o do. */
  function jumpToFrame(n) {
    const input = document.querySelector('.cvat-player-frame-selector input');
    if (!input) return false;
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    input.focus();
    setter.call(input, String(n));
    input.dispatchEvent(new Event('input', { bubbles: true }));
    const ev = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true };
    input.dispatchEvent(new KeyboardEvent('keydown', ev));
    input.dispatchEvent(new KeyboardEvent('keyup', ev));
    input.blur();
    return true;
  }

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const currentFrame = () => {
    const input = document.querySelector('.cvat-player-frame-selector input');
    return input ? Number(input.value) : null;
  };

  /**
   * Chon doi tuong co ID `cid` trong danh sach ben phai cua CVAT: cuon danh sach (la danh sach ao, chi dung phan dang hien)
   * den khi muc xuat hien, roi mo phong re chuot len muc do (CVAT kich hoat doi tuong khi re chuot).
   * Danh sach xep tang dan theo ID nen tim nhi phan theo vi tri cuon; neu nguoi dung doi cach xep thi quet tuan tu.
   */
  async function activateInSidebar(cid) {
    const box = document.querySelector('.cvat-virtual-list-viewport');
    if (!box) return false;
    const idsNow = () => [...box.querySelectorAll('.cvat-objects-sidebar-state-item')].map((e) => Number(e.id.split('-').pop()));
    const find = () => document.getElementById('cvat-objects-sidebar-state-item-' + cid);
    let el = find();
    let lo = 0;
    let hi = Math.max(0, box.scrollHeight - box.clientHeight);
    for (let i = 0; i < 14 && !el; i++) {                    // tim nhi phan
      box.scrollTop = Math.floor((lo + hi) / 2);
      await sleep(130);
      el = find();
      if (el) break;
      const ids = idsNow();
      if (!ids.length) continue;
      if (Math.min(...ids) > cid) hi = Math.floor((lo + hi) / 2); else lo = Math.floor((lo + hi) / 2);
    }
    for (let y = 0; !el && y <= box.scrollHeight; y += Math.max(60, box.clientHeight * 0.8)) {   // du phong: quet tuan tu
      box.scrollTop = y;
      await sleep(130);
      el = find();
    }
    if (!el) return false;
    el.scrollIntoView({ block: 'center' });
    await sleep(150);
    const r = el.getBoundingClientRect();
    const opts = { bubbles: true, cancelable: true, view: window, clientX: r.left + r.width / 2, clientY: r.top + 20 };
    for (const t of ['pointerover', 'mouseover', 'mouseenter', 'pointermove', 'mousemove']) el.dispatchEvent(new MouseEvent(t, opts));
    return true;
  }

  /** Bam vao loi: nhay toi frame ngay trong trang (giu ket qua QC) roi chon dung doi tuong trong danh sach cua CVAT. */
  async function go(item) {
    state.active = item.token;
    render();
    if (currentFrame() !== item.frame) {
      if (!jumpToFrame(item.frame)) return openObject(item);
      for (let i = 0; i < 12 && currentFrame() !== item.frame; i++) await sleep(100);
      if (currentFrame() !== item.frame) return openObject(item);
      await sleep(700);                                      // doi CVAT dung xong danh sach doi tuong cua frame moi
    }
    const cid = L.uiIdOf(state.uiIds, item);
    if (cid !== null) await activateInSidebar(cid);
  }

  /** Du phong khi khong dat duoc o frame: mo bang lien ket (tai lai trang; ket qua QC duoc khoi phuc tu sessionStorage). */
  function openObject(item) {
    saveLast();
    location.href = L.objectUrl(state.job.origin, state.job.taskId, state.job.jobId, item);
  }

  /** ID CVAT cua tung doi tuong: tinh tu annotation hien tai tren server (cung trang thai giao dien da tai). */
  function ensureUiIds() {
    if (state.uiIds || state.uiIdsLoading || !state.job || !state.last) return;
    state.uiIdsLoading = true;
    makeCvat(state.job.origin).getJson(`/api/jobs/${state.job.jobId}/annotations`)
      .then((ann) => { state.uiIds = L.uiIdMap(ann); })
      .catch(() => { /* khong co ID thi hien dau ? */ })
      .finally(() => { state.uiIdsLoading = false; render(); });
  }

  function toggle() {
    state.open = !state.open;
    sessionStorage.setItem('cuboidQcOpen', state.open ? '1' : '0');
    render();
  }

  // ---------------------------------------------------------------- vong doi (CVAT la SPA: URL doi khong tai lai trang)
  function sync() {
    const job = L.parseJobUrl(location.href);
    const changed = (job && job.jobId) !== (state.job && state.job.jobId);
    state.job = job;
    if (changed) {
      state.last = null; state.msg = ''; state.err = ''; state.active = null; state.uiIds = null;
      if (job) restoreLast();
    }
    if (!host) build();
    if (changed || !els.panel.childElementCount) render();
    else if (host) host.style.display = job ? '' : 'none';
  }

  function init() {
    try {
      if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.sendMessage) {
        sendBg({ type: 'qc-settings' }).then((s) => { if (s && s.policy) { state.policy = s.policy; render(); } }).catch(() => {});
      }
    } catch (e) { /* che do thu nghiem */ }
    sync();
    setInterval(sync, 1000);
  }

  window.__cuboidQc = { state, run, toggle, render };      // de kiem thu / go loi
  init();
})();
