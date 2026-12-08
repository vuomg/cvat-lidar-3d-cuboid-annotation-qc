/* Giao dien cuboid-qc trong trang CVAT (Shadow DOM, khong dung innerHTML cho du lieu dong).
 * Logic thuan nam trong lib.js (co test bang Node). */
(function () {
  'use strict';
  const L = self.QcLib;
  if (!L || window.__cuboidQcLoaded) return;
  window.__cuboidQcLoaded = true;

  const SEV_COLOR = { ERROR: '#ef5350', WARNING: '#ffb74d', INFO: '#8b93a1' };
  const state = { job: null, open: sessionStorage.getItem('cuboidQcOpen') === '1', busy: false, last: null,
                  lastApply: false, showRules: false, layout: null, verdicts: {}, showReview: false, confirmClear: false, groupBy: 'object', expanded: new Set(), autoExpand: false, showWarn: false, scrollToActive: false, rules: null, rulesErr: '', rulesMsg: '', rulesBusy: false, draft: null, confirmReset: false, pendingPreset: '', filter: { severity: '', issue: '' }, msg: '', err: '', policy: 'conservative' };
  const NL = String.fromCharCode(10);
  let host = null;
  let els = {};

  // Chu thich ngan cho tung loai co (hien khi re chuot vao nhan loc va ten loi)
  const ISSUE_HELP = {
    LOW_LIDAR_PTS: 'Box chứa quá ít điểm LiDAR so với vật cùng loại ở khoảng cách đó: box lệch, thừa hoặc vật không tồn tại. Xóa box nếu không có vật.',
    BAD_SIZE: 'Kích thước ngoài khoảng của class (bảng 4.3 trong guideline).',
    OVERLAP: 'Hai box chồng lên nhau nhiều bất thường.',
    HEADING_REVERSED: 'Hướng box ngược với hướng xe đang chạy (cần ego pose).',
    BOX_OFFSET: 'Tâm box lệch khỏi đám điểm LiDAR.',
    TRACK_SIZE_DRIFT: 'Kích thước lệch so với keyframe chuẩn của track (guideline 4.1: giữ nguyên ±5% mỗi chiều). Ngoại lệ được phép: xe mở cửa, hạ sàn, bốc dỡ hàng, người ngồi/cúi, lên/xuống xe, đầu kéo ghép/tháo rơ-moóc. Cờ chỉ để tham khảo, gặp ngoại lệ thì bỏ qua.',
    YAW_JUMP: 'Hướng (yaw) nhảy đột ngột giữa hai keyframe.',
    IMPLAUSIBLE_MOTION: 'Vận tốc suy ra từ các keyframe vô lý với loại vật này.',
    LONG_OCCLUSION: 'Bị che quá 6 keyframe mà vẫn giữ cùng ID: nên kết thúc track và tạo track mới.',
    OUT_OF_SCOPE: 'Box nằm ngoài phạm vi gán nhãn của class (50/40/30 m); lẽ ra phải đặt Outside.',
    BOX_GROUND: 'Đáy box lơ lửng hoặc chìm so với mặt đất quanh nó (guideline: đáy chạm đường). Mặt đất ước lượng từ điểm LiDAR; bỏ qua khi thiếu điểm đất.',
  };
  const helpOf = (i) => ISSUE_HELP[i] || i;

  /** Loi ket noi / token: tra ve huong dan co nut mo Tuy chon. */
  function fixHint(err) {
    if (/Token không hợp lệ/i.test(err)) return 'Token sai hoặc chưa dán. Chạy scripts/copy_token.ps1 rồi dán vào Tùy chọn.';
    if (/Không kết nối được server/i.test(err)) return 'Server QC chưa chạy: mở terminal ở thư mục repo, chạy "docker compose up -d", rồi bấm Chạy QC lại.';
    return '';
  }

  /** Cac nhom dang hien (theo kieu nhom da chon). Moi nhom: {key, items, ...}. */
  function currentGroups(items) {
    if (state.groupBy === 'frame') return L.groupByFrame(items, state.uiIds).map((g) => ({ ...g, key: 'f' + g.frame }));
    return L.groupByObject(items, state.uiIds);
  }

  const flatItems = (items) => currentGroups(items).flatMap((g) => g.items);
  const activeIndex = (items) => flatItems(items).findIndex((it) => it.token === state.active);

  /** Nhay toi loi truoc / sau theo dung thu tu dang hien tren man hinh. */
  function step(dir) {
    const r = state.last && state.last.result;
    if (!r) return;
    const flat = flatItems(L.filterItems(r.items, state.filter));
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
    .panel { --bg:#171a21; --bg2:#1e222b; --bg3:#272c38; --line:#2c3240; --tx:#e8eaf0; --mut:#a6afc0;
             --err:#ff6b6b; --warn:#ffb454; --ok:#4cc38a; --acc:#5aa9ff; }
    .fab { position: fixed; right: 16px; bottom: 16px; width: 44px; height: 44px; border-radius: 14px; border: 0;
           background: linear-gradient(135deg,#2fa36b,#1f7a52); color: #fff; font-weight: 800; font-size: 13px; letter-spacing: .5px;
           cursor: pointer; z-index: 2147483000; box-shadow: 0 4px 14px rgba(0,0,0,.45); transition: transform .12s; }
    .fab:hover { transform: translateY(-1px) scale(1.04); }
    .fab .n { position: absolute; top: -6px; right: -6px; background: #ff6b6b; border-radius: 10px; font-size: 10.5px;
              padding: 1px 6px; font-weight: 700; box-shadow: 0 1px 4px rgba(0,0,0,.4); }
    .panel.tall { height: min(84vh, 780px); }
    .panel { position: fixed; right: 16px; bottom: 84px; width: 420px; max-height: 78vh; zoom: 0.88; display: flex; flex-direction: column;
             background: var(--bg); color: var(--tx); border: 1px solid var(--line); border-radius: 12px; z-index: 2147483000;
             box-shadow: 0 12px 36px rgba(0,0,0,.55); font-size: 13px; overflow: hidden; }
    .hd { cursor: move; user-select: none; display: flex; align-items: center; gap: 8px; padding: 7px 10px 7px 12px; background: var(--bg2); border-bottom: 1px solid var(--line); }
    .hd .ttl { font-weight: 700; font-size: 14px; }
    .hd .job { background: var(--bg3); color: var(--mut); border-radius: 10px; padding: 1px 9px; font-size: 11.5px; }
    .hd .x { margin-left: auto; padding: 0 6px; height: 26px; border-radius: 6px; background: none; border: 0; color: var(--mut); font-size: 12px; cursor: pointer; }
    .hd .x:hover { background: var(--bg3); color: var(--tx); }
    .acts { display: flex; gap: 6px; padding: 8px 12px 6px; }
    button.b { white-space: nowrap; font-size: 12.5px; border-radius: 7px; padding: 5px 10px; cursor: pointer; border: 1px solid var(--line);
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
    .it { display: flex; gap: 8px; margin: 3px 8px; padding: 4px 6px; border-radius: 8px; background: var(--bg2);
          border: 1px solid var(--line); border-left: 4px solid var(--mut); cursor: pointer; }
    .it:hover { background: #222733; } .it.act { border-color: var(--acc); background: #232b3b; }
    .it.ERROR { border-left-color: var(--err); } .it.WARNING { border-left-color: var(--warn); }
    .grow { flex: 1; min-width: 0; }
    .cid { align-self: flex-start; flex: none; min-width: 38px; text-align: center; border-radius: 6px; padding: 2px 6px;
           font-size: 12px; font-weight: 700; background: #2b3955; color: #cfe4ff; }
    .cid.na { background: var(--bg3); color: var(--mut); font-weight: 400; }
    .t { font-weight: 650; font-size: 12.5px; line-height: 22px; } .m { color: var(--mut); font-size: 11.5px; margin-top: 1px; }
    .note { color: #d5dae5; font-size: 12px; line-height: 18px; padding: 2px 0; word-break: break-word; }
    .fix { margin-top: 2px; color: var(--ok); font-size: 12px; }
    .auto.man { background: #3a3320; color: var(--warn); }
    .nrow .auto { flex: none; background: transparent; border: 1px solid #3f8f68; color: #a8f0cc; line-height: 16px; margin: 2px 8px 0 0; }
    .auto { background: #1b3b2b; color: #a8f0cc; border-radius: 8px; padding: 0 6px; margin-left: 5px; font-size: 11px; }
    .empty { padding: 26px 20px; color: var(--mut); text-align: center; line-height: 1.6; }
        .foot { padding: 7px 18px 7px 14px; border-top: 1px solid var(--line); background: var(--bg2); display: flex; gap: 10px; align-items: center; }
    .foot .tx { flex: 1; min-width: 0; font-size: 12px; color: var(--tx); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .rules { overflow: auto; flex: 1; padding: 4px 14px 12px; scrollbar-width: thin; scrollbar-color: #3a4152 transparent; }
    .framebox { margin: 4px 0 8px; } .framebox .fld { grid-template-columns: 1fr 150px; } .framebox .fld input[type=number] { width: 150px; }
    .framebox .fld select { background: var(--bg); color: var(--tx); border: 1px solid var(--line); border-radius: 6px; padding: 3px 6px; font-size: 12px; max-width: 150px; }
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
    .strip { display: flex; align-items: center; gap: 8px; padding: 0 12px 5px; font-size: 11.5px; color: var(--mut); }
    .strip > span.sm { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .lnk { background: none; border: 0; color: var(--warn); cursor: pointer; font-size: 11.5px; padding: 2px 4px; }
    .warnpop { margin: 0 14px 8px; padding: 8px 10px; background: #2a2412; border: 1px solid #4a3d16; border-radius: 8px; color: #ffd27a; font-size: 11.5px; line-height: 1.5; max-height: 120px; overflow: auto; }
    .tools { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; padding: 0 12px 6px; }
    .tools .cnt { color: var(--tx); font-size: 11.5px; min-width: 70px; text-align: center; }
    .nav { display: inline-flex; align-items: center; gap: 4px; }
    .tools .seg { margin-left: auto; }
    .tools select { flex: 1 1 40%; min-width: 0; background: var(--bg2); color: var(--tx); border: 1px solid var(--line); border-radius: 8px; padding: 5px 8px; font-size: 12px; }
    .seg { display: inline-flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
    .segb { background: var(--bg2); color: var(--mut); border: 0; padding: 5px 9px; font-size: 12px; cursor: pointer; }
    .segb:hover { color: var(--tx); }
    .segb.on { background: #2b3955; color: #fff; }
    button:focus-visible, select:focus-visible { outline: 2px solid var(--acc); outline-offset: 1px; }
    .gh { display: flex; align-items: center; gap: 8px; padding: 5px 14px; cursor: pointer; background: var(--bg2); border-bottom: 1px solid var(--line); position: sticky; top: 0; z-index: 1; }
    .gh:hover { background: #222733; }
    .gh .chev { color: var(--mut); width: 10px; }
    .gh .gl { font-weight: 650; flex: none; max-width: 45%; padding-right: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .cid, .fr, .gh .cc b { white-space: nowrap; }
    .gh .gi { flex: 1; min-width: 0; color: var(--mut); font-size: 11.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .gh .cc { margin-left: auto; flex: none; display: flex; gap: 8px; font-size: 11.5px; }
    .gh .cc b.e { color: var(--err); } .gh .cc b.w { color: var(--warn); }
    .fr { align-self: flex-start; flex: none; min-width: 40px; text-align: center; border-radius: 6px; padding: 1px 5px; font-size: 11.5px; font-weight: 700; background: #2b3955; color: #cfe4ff; }
    .t .sub { color: var(--mut); font-weight: 400; font-size: 11.5px; }
    .note { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
    .fix { display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden; }
    .status { display: flex; align-items: center; }
    .nrow { display: flex; align-items: flex-start; gap: 6px; }
    .nrow .note { flex: 1; min-width: 0; }
    .vbs { flex: none; display: inline-flex; gap: 3px; }
    .vb { min-width: 34px; height: 22px; border-radius: 6px; border: 1px solid var(--line); background: var(--bg); color: var(--mut); font-size: 12px; cursor: pointer; padding: 0; line-height: 1; }
    .vb:hover { border-color: var(--acc); color: var(--tx); opacity: 1; }
    .vbs.set .vb:not(.on) { opacity: .45; }
    .vbs.set .vb:not(.on):hover { opacity: 1; }
    .vb.ok.on { background: var(--ok); border-color: var(--ok); color: #06210f; font-weight: 700; }
    .vb.fp.on { background: var(--err); border-color: var(--err); color: #2b0708; font-weight: 700; }
    .review { padding: 2px 14px 6px; border-bottom: 1px solid var(--line); font-size: 12px; }
    .review .rv { margin-top: 4px; } .review .rl { padding: 2px 0; color: #b4bbc9; }
    button.b.ghost.on { border-color: var(--acc); color: var(--acc); background: #1c2a3f; }
    .prev { display: flex; align-items: center; gap: 8px; margin: 0 12px 6px; padding: 4px 9px; background: #1c2a3f; border: 1px solid #2f4a73; border-radius: 8px; font-size: 12px; line-height: 1.45; }
    .prev span { flex: 1; }
    .rz { position: absolute; right: 0; bottom: 0; width: 16px; height: 16px; cursor: nwse-resize; z-index: 3;
          background: linear-gradient(135deg, transparent 52%, #5b6579 52%, #5b6579 60%, transparent 60%, transparent 72%, #5b6579 72%, #5b6579 80%, transparent 80%); }
    .rules h4 { margin: 12px 0 5px; font-size: 11.5px; color: var(--mut); text-transform: uppercase; letter-spacing: .4px; }
    .kv { display: grid; grid-template-columns: 120px 1fr; gap: 3px 8px; font-size: 12px; }
    .kv span:nth-child(odd) { color: var(--mut); }
    .rule { background: var(--bg2); border: 1px solid var(--line); border-radius: 8px; padding: 6px 10px; margin-bottom: 6px; }
    .rule.off { opacity: .55; }
    .rule .n { font-weight: 650; font-size: 12.5px; } .rule .n i { font-style: normal; font-weight: 400; color: var(--mut); font-size: 11px; margin-left: 6px; }
    .rule .m { overflow-wrap: anywhere; }
    .rule .d { color: #b4bbc9; font-size: 12px; margin-top: 2px; }
    .tag { display: inline-block; border-radius: 8px; padding: 0 7px; font-size: 11px; margin-left: 6px; background: #1b3b2b; color: var(--ok); }
    .tag.src-implied { background: #3a3320; color: var(--warn); }
    .tag.src-tool { background: #3d2226; color: var(--err); }
    .tag.off { background: #3a3320; color: var(--warn); }
    details { font-size: 12px; } details summary { cursor: pointer; color: var(--acc); }
    table.sz { border-collapse: collapse; margin-top: 6px; width: 100%; font-size: 11.5px; }
    table.sz td, table.sz th { padding: 2px 6px; border-bottom: 1px solid var(--line); text-align: left; }
    table.sz th { color: var(--mut); font-weight: 600; }
    button.b.write { background: var(--acc); border-color: var(--acc); color: #04172e; font-weight: 700; }
  `;

  // Ten de doc cua tung loai co
  const ISSUE_NAME = {
    LOW_LIDAR_PTS: 'Ít điểm LiDAR', BAD_SIZE: 'Sai kích thước', OVERLAP: 'Chồng box',
    HEADING_REVERSED: 'Ngược hướng', BOX_OFFSET: 'Box lệch điểm', TRACK_SIZE_DRIFT: 'Đổi kích thước',
    YAW_JUMP: 'Nhảy hướng', IMPLAUSIBLE_MOTION: 'Chuyển động vô lý', LONG_OCCLUSION: 'Che quá lâu',
    OUT_OF_SCOPE: 'Ngoài phạm vi', BOX_GROUND: 'Đáy lệch đất',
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
      state.expanded = new Set();
      state.autoExpand = true;
      state.lastApply = !!o.apply;
    } catch (e) { /* du lieu hong: bo qua */ }
  }

  // ---------------------------------------------------------------- duyet co: nguoi dung danh dau tung co dung / nham
  const verdictStoreKey = () => `cuboidQc:verdicts:${state.job.origin}:${state.job.jobId}`;

  function loadVerdicts() {
    try {
      const o = JSON.parse(localStorage.getItem(verdictStoreKey()) || '{}');
      return o && typeof o === 'object' ? o : {};
    } catch (e) { return {}; }
  }

  function saveVerdicts() {
    try { localStorage.setItem(verdictStoreKey(), JSON.stringify(state.verdicts)); } catch (e) { /* day bo nho: bo qua */ }
  }

  function setVerdict(key, v) {
    if (v) state.verdicts[key] = v; else delete state.verdicts[key];
    state.confirmClear = false;
    saveVerdicts();
    render();
  }

  async function copyCsv() {
    const r = state.last && state.last.result;
    if (!r) return;
    const csv = L.verdictCsv(state.job.jobId, r.items, state.verdicts, state.uiIds);
    try {
      await navigator.clipboard.writeText(csv);
      setMsg(`Đã sao chép CSV (${csv.trim().split(NL).length - 1} dòng). Dán vào file .csv hoặc gửi cho nhóm.`);
    } catch (e) {
      setMsg('', 'Trình duyệt không cho sao chép tự động. Cho phép clipboard cho trang này rồi thử lại.');
    }
  }

  async function copyJson() {
    const r = state.last && state.last.result;
    if (!r) return;
    const js = L.verdictJson(state.job.jobId, r.items, state.verdicts, state.uiIds);
    try {
      await navigator.clipboard.writeText(js);
      setMsg(`Đã sao chép JSON (${JSON.parse(js).flags.length} cờ, kèm mức lệch). Dán vào file .json.`);
    } catch (e) {
      setMsg('', 'Trình duyệt không cho sao chép tự động. Cho phép clipboard cho trang này rồi thử lại.');
    }
  }

  // ---------------------------------------------------------------- vi tri / kich thuoc panel (keo tha, keo goc, nho qua lan sau)
  const ZOOM = 0.88;                                    // phai trung voi `zoom` trong CSS cua .panel
  const LAYOUT_KEY = 'cuboidQc:layout';

  function loadLayout() {
    try {
      const o = JSON.parse(localStorage.getItem(LAYOUT_KEY) || 'null');
      return o && ['x', 'y', 'w', 'h'].every((k) => Number.isFinite(o[k])) ? o : null;
    } catch (e) { return null; }
  }

  function saveLayout() {
    try {
      if (state.layout) localStorage.setItem(LAYOUT_KEY, JSON.stringify(state.layout)); else localStorage.removeItem(LAYOUT_KEY);
    } catch (e) { /* day bo nho: bo qua */ }
  }

  /** Giu panel trong man hinh (toa do theo pixel man hinh, chua nhan he so zoom). */
  function clampLayout(l) {
    const W = window.innerWidth, H = window.innerHeight;
    const w = Math.min(Math.max(l.w, 300), Math.max(300, W - 8));
    const h = Math.min(Math.max(l.h, 260), Math.max(260, H - 8));
    return { x: Math.min(Math.max(l.x, 0), Math.max(0, W - w)), y: Math.min(Math.max(l.y, 0), Math.max(0, H - h)), w, h };
  }

  function applyLayout() {
    const st = els.panel.style;
    const l = state.layout && clampLayout(state.layout);
    if (!l) { st.left = st.top = st.right = st.bottom = st.width = st.height = st.maxHeight = ''; return; }
    st.left = (l.x / ZOOM) + 'px'; st.top = (l.y / ZOOM) + 'px'; st.right = 'auto'; st.bottom = 'auto';
    st.width = (l.w / ZOOM) + 'px'; st.height = (l.h / ZOOM) + 'px'; st.maxHeight = 'none';
  }

  /** mode 'move': keo tieu de de di chuyen; mode 'size': keo goc duoi phai de doi kich thuoc. */
  function startDrag(e, mode) {
    if (e.button !== 0) return;
    e.preventDefault();
    const r = els.panel.getBoundingClientRect();
    const base = { x: r.left, y: r.top, w: r.width, h: r.height };
    const sx = e.clientX, sy = e.clientY;
    const move = (ev) => {
      const dx = ev.clientX - sx, dy = ev.clientY - sy;
      state.layout = clampLayout(mode === 'move' ? { ...base, x: base.x + dx, y: base.y + dy } : { ...base, w: base.w + dx, h: base.h + dy });
      applyLayout();
    };
    const up = () => {
      document.removeEventListener('mousemove', move, true);
      document.removeEventListener('mouseup', up, true);
      saveLayout();
    };
    document.addEventListener('mousemove', move, true);
    document.addEventListener('mouseup', up, true);
  }

  function resetLayout() { state.layout = null; saveLayout(); render(); }

  /** Chuyen nhanh panel sang ben kia man hinh (giu kich thuoc hien tai). */
  function flipSide() {
    const r = els.panel.getBoundingClientRect();
    const W = window.innerWidth;
    state.layout = clampLayout({ x: r.left + r.width / 2 > W / 2 ? 16 : W - r.width - 16, y: r.top, w: r.width, h: r.height });
    saveLayout();
    applyLayout();
  }

  // nut tron QC cung keo duoc (keo > 4 px thi coi la keo, khong mo panel)
  const FAB_KEY = 'cuboidQc:fab';
  let fabMoved = false;

  function applyFab(pos) {
    const st = els.fab.style;
    if (!pos) { st.left = st.top = ''; st.right = st.bottom = ''; return; }
    const x = Math.min(Math.max(pos.x, 0), Math.max(0, window.innerWidth - 44));
    const y = Math.min(Math.max(pos.y, 0), Math.max(0, window.innerHeight - 44));
    st.left = x + 'px'; st.top = y + 'px'; st.right = 'auto'; st.bottom = 'auto';
  }

  function startFabDrag(e) {
    if (e.button !== 0) return;
    const r = els.fab.getBoundingClientRect();
    const sx = e.clientX, sy = e.clientY;
    fabMoved = false;
    const move = (ev) => {
      const dx = ev.clientX - sx, dy = ev.clientY - sy;
      if (!fabMoved && Math.hypot(dx, dy) < 4) return;
      fabMoved = true;
      applyFab({ x: r.left + dx, y: r.top + dy });
    };
    const up = () => {
      document.removeEventListener('mousemove', move, true);
      document.removeEventListener('mouseup', up, true);
      if (fabMoved) {
        const b = els.fab.getBoundingClientRect();
        try { localStorage.setItem(FAB_KEY, JSON.stringify({ x: b.left, y: b.top })); } catch (er) { /* bo qua */ }
        setTimeout(() => { fabMoved = false; }, 0);
      }
    };
    document.addEventListener('mousemove', move, true);
    document.addEventListener('mouseup', up, true);
  }

  function build() {
    host = h('div', { id: 'cuboid-qc-root' });
    for (const ev of ['keydown', 'keyup', 'keypress']) host.addEventListener(ev, (e) => e.stopPropagation());   // khong kich hoat phim tat CVAT
    const root = host.attachShadow({ mode: 'open' });
    els.fab = h('button', { class: 'fab', title: 'Cuboid QC (kéo để di chuyển nút)', onmousedown: startFabDrag,
                            onclick: () => { if (!fabMoved) toggle(); } }, 'QC');
    els.panel = h('div', { class: 'panel' });
    els.rz = h('div', { class: 'rz', title: 'Kéo để đổi kích thước (nhấp đúp vào tiêu đề để về mặc định)', onmousedown: (e) => startDrag(e, 'size') });
    state.layout = loadLayout();
    try { applyFab(JSON.parse(localStorage.getItem(FAB_KEY) || 'null')); } catch (e) { /* vi tri mac dinh */ }
    window.addEventListener('resize', () => { try { applyFab(JSON.parse(localStorage.getItem(FAB_KEY) || 'null')); } catch (e) { /* bo qua */ } });
    window.addEventListener('resize', () => { if (state.layout) applyLayout(); });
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

  const SRC_SHORT = { guideline: 'theo guideline', implied: 'ngưỡng do tool đặt', tool: 'ngoài guideline' };

  const presetName = (id) => {
    const p = state.rules && (state.rules.presets || []).find((x) => x.id === id);
    return p ? p.name : (id || 'Tùy chỉnh');
  };

  /** Ban nhap cua form luat: tach khoi state.rules cho den khi bam Luu. */
  function initDraft() {
    const R = state.rules;
    state.draft = R ? { values: { ...R.values }, disabled: [...R.disabled],
                        frame: R.frame ? { front_axis: R.frame.front_axis, ground_z: R.frame.ground_z } : null } : null;
    state.rulesMsg = ''; state.rulesErr = ''; state.confirmReset = false; state.pendingPreset = '';
  }

  function draftDirty() {
    const R = state.rules, d = state.draft;
    if (!R || !d) return false;
    return JSON.stringify(R.values) !== JSON.stringify(d.values) ||
      JSON.stringify([...R.disabled].sort()) !== JSON.stringify([...d.disabled].sort()) ||
      (!!R.frame && !!d.frame && (R.frame.front_axis !== d.frame.front_axis || R.frame.ground_z !== d.frame.ground_z));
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

    const F = R.frame, DF = D.frame;
    const FRONT_TEXT = { '+x': '+x (x về phía trước)', '-x': '-x (x về phía sau)', '+y': '+y (y về phía trước)', '-y': '-y (y về phía sau)' };
    const frameBox = F && DF ? h('div', { class: 'framebox' },
      h('h4', {}, 'Hệ tọa độ cảm biến'),
      h('div', { class: 'kv' },
        F.name ? [h('span', {}, 'Hệ'), h('span', {}, F.name)] : null,
        F.origin ? [h('span', {}, 'Gốc (0,0,0)'), h('span', {}, F.origin)] : null,
        F.axes ? [h('span', {}, 'Trục'), h('span', {}, F.axes)] : null),
      h('label', { class: 'fld' + (DF.front_axis !== F.defaults.front_axis ? ' chg' : '') },
        h('span', {}, 'Mũi xe hướng về trục'),
        h('select', { disabled: state.rulesBusy, onchange: (e) => { DF.front_axis = e.target.value; render(); } },
          F.options.map((o) => h('option', { value: o, selected: DF.front_axis === o }, FRONT_TEXT[o] || o)))),
      h('label', { class: 'fld' + (DF.ground_z !== F.defaults.ground_z ? ' chg' : '') },
        h('span', {}, 'Độ cao mặt đất z (m)'),
        h('input', { type: 'number', step: 'any', value: String(DF.ground_z), min: String(F.ground_range[0]), max: String(F.ground_range[1]),
                     disabled: state.rulesBusy,
                     onchange: (e) => { const n = Number(e.target.value); DF.ground_z = Number.isFinite(n) && e.target.value !== '' ? n : F.defaults.ground_z; render(); } }),
        h('i', {}, `mặc định ${F.defaults.ground_z}`)),
      h('div', { class: 'm' }, 'Chỉ ảnh hưởng HEADING_REVERSED khi job có ego pose. Kích thước, khoảng cách, yaw nhảy... không phụ thuộc hệ trục.'),
      F.note ? h('div', { class: 'm', style: 'margin-top:4px' }, F.note) : null) : null;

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

      frameBox,
      h('h4', {}, `Các kiểm tra (${R.checks.filter((c) => !isOff(c.id)).length}/${R.checks.length})`),
      R.checks.map((c) => {
        const off = isOff(c.id);
        const fields = Object.keys(R.editable).filter((k) => R.editable[k].check === c.id);
        return h('div', { class: 'rule' + (off || !c.enabled ? ' off' : '') },
          h('label', { class: 'n tg' },
            h('input', { type: 'checkbox', checked: !off, disabled: state.rulesBusy, onchange: (e) => toggle(c.id, e.target.checked) }),
            c.name, h('i', {}, c.id),
            h('span', { class: 'tag src-' + c.source, title: c.source_label }, SRC_SHORT[c.source] || c.source),
            !c.enabled ? h('span', { class: 'tag off' }, 'chưa chạy: cần ego pose') : null),
          h('div', { class: 'd' }, c.rule),
          fields.length ? h('div', { class: 'flds' }, fields.map(field)) : null);
      }),

      h('div', { class: 'acts2' },
        h('button', { class: 'b write', disabled: !dirty || state.rulesBusy,
                      onclick: () => saveRules({ values: D.values, disabled: D.disabled, frame: D.frame }) }, dirty ? 'Lưu luật' : 'Chưa có thay đổi'),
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
    put(els.fab, 'QC', !state.open && r && r.summary.flagged ? h('span', { class: 'n' }, r.summary.flagged) : null);
    els.panel.style.display = state.open ? '' : 'none';
    if (!state.open) return;

    // ket qua khoi phuc sau khi tai lai trang khong con ke hoach (plan): khi bam Ghi se tu chay lai QC de tinh
    const canWrite = !!(r && r.can_write && (!r.plan || L.planSteps(r.plan).length)) && !state.busy;
    const items = r ? L.filterItems(r.items, state.filter) : [];
    const issues = Object.keys(issueCounts());
    const bySev = r ? r.summary.by_severity || {} : {};

    const header = h('div', { class: 'hd', title: 'Kéo để di chuyển, nhấp đúp để về vị trí mặc định',
                              onmousedown: (e) => { if (!e.target.closest('button')) startDrag(e, 'move'); }, ondblclick: resetLayout },
      h('span', { class: 'ttl' }, 'Cuboid QC'),
      state.job ? h('span', { class: 'job' }, `job ${state.job.jobId}`) : null,
      h('button', { class: 'b sm ghost', style: 'margin-left:auto', onclick: flipSide, title: 'Chuyển panel sang bên trái / phải màn hình' }, 'Đổi bên'),
      h('button', { class: 'b sm ghost', onclick: toggleRules,
                    title: 'Xem các luật và ngưỡng server đang áp dụng' }, state.showRules ? 'Kết quả' : 'Luật'),
      h('button', { class: 'x', style: 'margin-left:0', onclick: toggle, title: 'Đóng' }, 'Đóng'));
    if (state.showRules) { els.panel.className = 'panel tall'; applyLayout(); put(els.panel, header, rulesView(), els.rz); return; }

    const policyText = state.policy === 'all' ?
      'Chính sách "all": áp dụng mọi gợi ý có box, kể cả dịch box (có thể làm hỏng nhãn đúng).' :
      'Chính sách "conservative": chỉ lật hướng khi lỗi mức ERROR và đưa kích thước về mốc của chính track.';
    const preview = !!(r && state.lastApply);
    const acts = h('div', { class: 'acts' },
      h('button', { class: 'b primary', disabled: state.busy, onclick: () => run(false) },
        state.busy ? h('span', { class: 'spin' }) : null, state.busy ? 'Đang chạy...' : (r ? 'Chạy lại QC' : 'Chạy QC')),
      h('button', { class: 'b sm ghost' + (preview ? ' on' : ''), disabled: state.busy, onclick: () => run(true),
                    title: 'Chạy QC rồi tính xem những box nào sửa được tự động. CHỈ XEM, chưa ghi gì vào CVAT. ' + policyText },
        preview ? 'Đang xem' : 'Xem tự sửa'));
    const previewBox = preview ? h('div', { class: 'prev', title: 'Mục có nhãn "tự sửa" sẽ được sửa khi bấm "Ghi thay đổi". ' + policyText },
      h('span', {}, r.can_write ? 'Chưa ghi vào CVAT' : `${L.footText(r, true)}, chưa ghi`),
      h('button', { class: 'b sm', onclick: () => run(false) }, 'Thoát')) : null;

    const status = [];
    if (state.msg && !r) status.push(h('div', { class: 'status' }, state.busy ? h('span', { class: 'spin' }) : null, state.msg));
    if (state.err) {
      status.push(h('div', { class: 'status err' }, state.err));
      const hint = fixHint(state.err);
      if (hint) status.push(h('div', { class: 'hint' }, h('span', {}, hint),
        h('button', { class: 'b sm', onclick: () => sendBg({ type: 'qc-open-options' }).catch(() => {}) }, 'Mở Tùy chọn')));
    }

    // ---- dong tom tat: so box, bo luat, so luu y, xuat ket qua duyet
    const warns = r ? r.warnings : [];
    const stale = !!(r && r.rules_id && state.rules && state.rules.rules_id !== r.rules_id);
    const sum = r && r.items.length ? L.verdictSummary(r.items, state.verdicts) : null;
    const msgTip = state.msg.startsWith('Đã chọn') ? state.msg + '. Camera chưa căn giữa thì nhấp đúp vào box trong CVAT.' : state.msg;
    const strip = r ? h('div', { class: 'strip' },
      h('span', { class: 'sm', title: msgTip || `Chạy với bộ luật ${presetName(r.preset)}, mã ${r.rules_id}${r.rules_modified ? ' (đã chỉnh)' : ''}` +
                                       (state.last.restoredAt ? '. Kết quả lưu từ lần trước, bấm "Chạy lại QC" để cập nhật.' : '') },
        state.busy ? h('span', { class: 'spin' }) : null,
        state.msg || `${r.summary.cuboids} box, ${presetName(r.preset)}${r.rules_modified ? '*' : ''}${state.last.restoredAt ? ', kết quả cũ' : ''}`),
      warns.length ? h('button', { class: 'lnk', onclick: () => { state.showWarn = !state.showWarn; render(); } },
        `${warns.length} lưu ý`) : null,
      sum && sum.total ? h('button', { class: 'b sm ghost' + (state.showReview ? ' on' : ''),
        title: `Đúng ${sum.yes}, sai ${sum.no}. Mở để xem tỷ lệ và sao chép CSV, JSON`,
        onclick: () => { state.showReview = !state.showReview; render(); } },
        sum.reviewed ? `Duyệt ${sum.reviewed}/${sum.total} \u2022 Xuất` : 'Xuất') : null) : null;
    const warnPop = r && state.showWarn && warns.length ? h('div', { class: 'warnpop' }, warns.map((w) => h('div', {}, '• ' + w))) : null;
    const staleBox = stale ? h('div', { class: 'hint' }, h('span', {}, 'Luật đã đổi.'),
      h('button', { class: 'b sm', onclick: () => run(state.lastApply) }, 'Chạy lại')) : null;

    // ---- thanh cong cu: loc loai loi, kieu nhom, dieu huong
    const counts = issueCounts();
    const issueSel = r && issues.length ? h('select', { title: 'Lọc theo loại lỗi',
      onchange: (e) => { state.filter.issue = e.target.value; render(); } },
      h('option', { value: '' }, 'Mọi loại'),
      issues.map((i) => h('option', { value: i, selected: state.filter.issue === i }, `${nameOf(i)} (${counts[i]})`))) : null;
    const sevSel = r && r.items.length ? h('select', { title: 'Lọc theo mức độ',
      onchange: (e) => { state.filter.severity = e.target.value; render(); } },
      h('option', { value: '' }, 'Mọi mức'),
      h('option', { value: 'ERROR', selected: state.filter.severity === 'ERROR' }, `Lỗi (${bySev.ERROR || 0})`),
      h('option', { value: 'WARNING', selected: state.filter.severity === 'WARNING' }, `Cảnh báo (${bySev.WARNING || 0})`)) : null;
    const seg = (mode, text, tip) => h('button', { class: 'segb' + (state.groupBy === mode ? ' on' : ''), title: tip,
      onclick: () => { state.groupBy = mode; render(); } }, text);
    const at = r && state.active ? activeIndex(items) : -1;
    const tools = r && r.items.length ? h('div', { class: 'tools' },
      h('span', { class: 'nav' },
        h('button', { class: 'b sm', title: 'Mục trước', onclick: () => step(-1) }, 'Trước'),
        h('span', { class: 'cnt' }, at < 0 ? `${items.length} mục` : `Mục ${at + 1}/${items.length}`),
        h('button', { class: 'b sm', title: 'Mục sau', onclick: () => step(1) }, 'Sau')),
      h('span', { class: 'seg' }, seg('object', 'Đối tượng', 'Gom theo đối tượng (nên dùng: sửa từng đối tượng một)'), seg('frame', 'Frame', 'Gom theo frame')),
      sevSel, issueSel) : null;

    // ---- tong ket duyet co (do chinh xac thuc te theo loai co, khoang tin cay Wilson 95%)
    const pct = (x) => Math.round(x * 100) + '%';
    const review = sum && sum.total && state.showReview ? h('div', { class: 'review' },
      h('div', { class: 'rv' },
        sum.issues.map((e) => h('div', { class: 'rl' }, h('b', {}, nameOf(e.issue)), e.n ?
          `: đúng ${e.yes}/${e.n} = ${pct(e.p)} (95%: ${pct(e.ci[0])} đến ${pct(e.ci[1])})` + (e.total > e.n ? `, còn ${e.total - e.n}` : '') :
          `: chưa duyệt (${e.total} cờ)`)),
        h('div', { class: 'm', style: 'margin:4px 0', title: 'Mẫu nhỏ thì khoảng tin cậy rộng' }, 'Chỉ tính cờ đã duyệt'),
        h('div', { class: 'acts2', style: 'position:static;border:0;padding:4px 0 0' },
          h('button', { class: 'b sm', onclick: copyCsv }, 'Sao chép CSV'),
          h('button', { class: 'b sm', onclick: copyJson }, 'Sao chép JSON'),
          state.confirmClear ?
            h('button', { class: 'b sm warn', onclick: () => { state.verdicts = {}; state.confirmClear = false; saveVerdicts(); render(); } }, 'Chắc chắn xóa?') :
            h('button', { class: 'b sm ghost', onclick: () => { state.confirmClear = true; render(); } }, 'Xóa duyệt')))) : null;

    // ---- danh sach
    ensureUiIds();
    const groups = r ? currentGroups(items) : [];
    if (r && state.autoExpand && groups.length) {                 // lan dau co ket qua: mo san vai nhom dau
      groups.slice(0, groups.length <= 3 ? groups.length : 1).forEach((g) => state.expanded.add(g.key));
      state.autoExpand = false;
    }
    const itemRow = (it, showObject, hideTitle) => {
      const cid = L.uiIdOf(state.uiIds, it);
      // goi y sua chi can mot dong rieng khi co ghi chu khong tu noi duoc viec phai lam; con lai chi gan nhan "tu sua"
      const explain = !!it.fix && !it.notes.every((n) => L.actionOf(n, state.uiIds));
      const autoTag = it.fix && it.fix.auto ? h('span', { class: 'auto', title: it.fix.text + NL + 'Sẽ được tự sửa khi bấm Ghi thay đổi (theo chính sách)' }, 'tự sửa') : null;
      return h('div', { class: 'it ' + it.severity + (state.active === it.token ? ' act' : ''), onclick: () => go(it),
                        title: 'Bấm: nhảy tới frame và chọn đối tượng này trong danh sách bên phải của CVAT' },
        h('span', { class: 'fr' }, showObject ? (cid === null ? '#?' : '#' + cid) : 'Frame ' + it.frame),
        h('div', { class: 'grow' },
          hideTitle ? null : h('div', { class: 't', title: it.issues.map(helpOf).join(NL) },
            it.issues.map(nameOf).join(', '), h('span', { class: 'sub' }, showObject ? ` (${it.label})` : '')),
          it.notes.map((n, i) => {                                                    // moi co co ly do rieng va phan quyet rieng
            const issue = L.noteIssue(n);
            const key = issue ? L.verdictKey(it.token, issue) : null;
            const cur = key ? state.verdicts[key] : null;
            const vb = (kind, text, tip) => h('button', { class: 'vb ' + kind + (cur === kind ? ' on' : ''),
              title: cur === kind ? 'Bấm lại để bỏ chọn' : tip, 'aria-pressed': String(cur === kind),
              onclick: (e) => { e.stopPropagation(); setVerdict(key, cur === kind ? null : kind); } }, text);
            return h('div', { class: 'nrow' },
              h('div', { class: 'note', title: (issue ? helpOf(issue) + NL : '') + n }, L.actionOf(n, state.uiIds) || n),
              i === 0 && !explain ? autoTag : null,
              key ? h('span', { class: 'vbs' + (cur ? ' set' : '') }, vb('ok', 'Đúng', 'Cờ đúng (lỗi thật)'), vb('fp', 'Sai', 'Báo nhầm')) : null);
          }),
          explain ? h('div', { class: 'fix', title: it.fix.text }, it.fix.text,
            autoTag || h('span', { class: 'auto man', title: 'Tool không tự áp dụng gợi ý này: bạn tự sửa hoặc xóa trong CVAT' }, 'bạn quyết')) : null));
    };
    const groupHead = (g, common) => {
      const open = state.expanded.has(g.key);
      return h('div', { class: 'gh', onclick: () => { if (open) state.expanded.delete(g.key); else state.expanded.add(g.key); render(); },
                        title: open ? 'Thu gọn' : 'Mở rộng' },
        h('span', { class: 'chev' }, open ? '▾' : '▸'),
        h('span', { class: 'cid' + (g.cid === null ? ' na' : ''), title: g.cid === null ? 'Chưa rõ ID trong CVAT' : 'Đối tượng ' + g.cid },
          g.cid === null ? '#?' : '#' + g.cid),
        h('span', { class: 'gl' }, g.label),
        h('span', { class: 'gi', title: common ? common.map(helpOf).join(NL) : null }, common ? common.map(nameOf).join(', ') : ''),
        h('span', { class: 'cc' }, g.errors ? h('b', { class: 'e' }, g.errors + ' lỗi') : null, g.warnings ? h('b', { class: 'w' }, g.warnings + ' cảnh báo') : null));
    };
    const frameHead = (g) => h('div', { class: 'fh', title: 'Nhảy tới frame này', onclick: () => jumpToFrame(g.frame) },
      `Frame ${g.frame}`, h('span', { class: 'c' }, `${g.items.length} mục`));
    const objectBlock = (g) => {
      const common = L.commonIssues(g.items);            // cung loai loi: ghi mot lan o dau nhom
      return [groupHead(g, common), state.expanded.has(g.key) ? g.items.map((it) => itemRow(it, false, !!common)) : null];
    };
    const list = h('div', { class: 'list' },
      !r ? h('div', { class: 'empty' }, 'Chưa có kết quả.', h('br'), 'Chạy QC chỉ đọc, không ghi vào CVAT.') :
      !items.length ? h('div', { class: 'empty' }, r.items.length ? 'Không có mục khớp bộ lọc.' : 'Không phát hiện lỗi.') :
      state.groupBy === 'frame' ?
        groups.map((g) => [frameHead(g), ...g.items.map((it) => itemRow(it, true, false))]) :
        groups.map(objectBlock));

    // ---- chan panel: chi hien nut Ghi khi ghi duoc; khong thi noi ro ly do (khong hien so "se ghi" gay hieu nham)
    const foot = r ? (r.can_write ?
      h('div', { class: 'foot' },
        h('div', { class: 'tx', title: state.lastApply ? `Tự sửa ${r.stats.applied} box, giữ ${r.stats.skipped} gợi ý cho bạn quyết định` :
          `${r.summary.flagged} mục cần xem. ${r.stats.suggestions} box gợi ý (QC_SUGGESTION) sẽ được thêm khi ghi.` },
          L.footText(r, state.lastApply)),
        h('button', { class: 'b write', disabled: !canWrite, onclick: write }, state.lastApply ? 'Ghi thay đổi' : 'Ghi vào job')) :
      h('div', { class: 'foot' }, h('div', { class: 'tx', title: 'Chưa ghi được vào job, xem mục lưu ý. Cờ chỉ mang tính tham khảo.' },
        'Chỉ xem: thiếu label hoặc thuộc tính'))) : null;

    els.panel.className = 'panel' + (r || state.showRules ? ' tall' : '');
    applyLayout();
    const oldList = els.panel.querySelector('.list');
    const scrolled = oldList ? oldList.scrollTop : 0;
    put(els.panel, header, acts, previewBox, ...status, strip, warnPop, staleBox, tools, review, list, foot, els.rz);
    list.scrollTop = scrolled;
    if (state.scrollToActive) {                                   // sau khi bam Truoc/Sau: dua muc dang chon vao tam nhin
      state.scrollToActive = false;
      const act = els.panel.querySelector('.it.act');
      if (act) act.scrollIntoView({ block: 'nearest' });
    }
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
      state.expanded = new Set();
      state.autoExpand = true;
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
    // CVAT (ban cap nhat point cloud): nhap dup vao doi tuong se can giua camera vao no. Chua kiem chung tren CVAT 2.81.1 cua nhom.
    await sleep(150);
    el.dispatchEvent(new MouseEvent('dblclick', { ...opts, detail: 2, button: 0 }));
    return true;
  }

  /** Bam vao loi: nhay toi frame ngay trong trang (giu ket qua QC) roi chon dung doi tuong trong danh sach cua CVAT. */
  async function go(item) {
    state.active = item.token;
    state.expanded.add(L.objectKey(state.uiIds, item));
    state.scrollToActive = true;
    render();
    if (currentFrame() !== item.frame) {
      if (!jumpToFrame(item.frame)) return openObject(item);
      for (let i = 0; i < 12 && currentFrame() !== item.frame; i++) await sleep(100);
      if (currentFrame() !== item.frame) return openObject(item);
      await sleep(700);                                      // doi CVAT dung xong danh sach doi tuong cua frame moi
    }
    const cid = L.uiIdOf(state.uiIds, item);
    if (cid !== null && await activateInSidebar(cid)) {
      setMsg(`Đã chọn đối tượng ${cid}, frame ${item.frame}`);
    }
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
      state.verdicts = job ? loadVerdicts() : {}; state.showReview = false; state.confirmClear = false;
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
