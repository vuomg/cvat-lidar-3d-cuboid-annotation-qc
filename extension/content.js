/* Giao dien cuboid-qc trong trang CVAT (Shadow DOM, khong dung innerHTML cho du lieu dong).
 * Logic thuan nam trong lib.js (co test bang Node). */
(function () {
  'use strict';
  const L = self.QcLib;
  if (!L || window.__cuboidQcLoaded) return;
  window.__cuboidQcLoaded = true;

  const state = { job: null, open: sessionStorage.getItem('cuboidQcOpen') === '1', busy: false, last: null,
                  tab: 'results', openRules: new Set(), layout: null, verdicts: {}, leadNotes: {}, events: [], uiBase: null, confirmClear: false, groupBy: 'object', expanded: new Set(), autoExpand: false, showWarn: false, scrollToActive: false, rules: null, rulesErr: '', rulesMsg: '', rulesBusy: false, draft: null, confirmReset: false, pendingPreset: '', filter: { severity: '', issue: '' }, views: {}, viewOpen: '', adds: {}, msg: '', err: '' };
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
    LONG_OCCLUSION: 'Bị che quá 6 keyframe mà vẫn giữ cùng ID: nên kết thúc track và tạo track mới.',
    OUT_OF_SCOPE: 'Box nằm ngoài phạm vi gán nhãn của class (50/40/30 m); lẽ ra phải đặt Outside.',
    BOX_GROUND: 'Đáy box lơ lửng hoặc chìm so với mặt đất quanh nó (guideline: đáy chạm đường). Mặt đất ước lượng từ điểm LiDAR; bỏ qua khi thiếu điểm đất.',
    MISSING_BOX: 'Nhiều detector 3D cùng thấy một vật có điểm LiDAR ở đây nhưng chưa có box nào. Kiểm tra point cloud: có vật thì thêm box, không có thì bấm Báo nhầm.',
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

  /** Nhay toi loi truoc / sau theo dung thu tu dang hien tren man hinh. fromKey: giu con tro trong panel de bam J / K tiep. */
  function step(dir, fromKey) {
    const r = state.last && state.last.result;
    if (!r) return;
    const flat = flatItems(L.filterItems(r.items, state.filter));
    if (!flat.length) return;
    const at = flat.findIndex((it) => it.token === state.active);
    const done = go(flat[at < 0 ? (dir > 0 ? 0 : flat.length - 1) : (at + dir + flat.length) % flat.length]);
    if (fromKey) done.finally(() => { if (els.panel) els.panel.focus({ preventScroll: true }); });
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
      // Extension bi Reload ma trang chua F5: content script cu mat chrome.runtime.
      if (!dev) throw new Error(STALE);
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
      // Duy nhat de them track moi (L.writeTrack), bang phien dang nhap san cua trinh duyet + ma CSRF trong cookie
      async patchJson(path, body) {
        const r = await fetch(origin + path, { method: 'PATCH', credentials: 'same-origin', body: JSON.stringify(body),
          headers: { ...accept, 'Content-Type': 'application/json', 'X-CSRFToken': L.csrfToken(document.cookie) } });
        if (!r.ok) {
          let why = '';
          try { why = (await r.text()).slice(0, 200); } catch (e) { /* khong doc duoc than loi */ }
          throw new Error(`CVAT từ chối ghi (HTTP ${r.status})${why ? ': ' + why : ''}`);
        }
        return r.json();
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

  // Bang mau va co chu dung chung: nen trung tinh, mau chi dung cho trang thai (loi / canh bao / bao nham / dat) va thao tac chinh.
  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; font-family: "Segoe UI", system-ui, Roboto, sans-serif; }
    .panel, .fab {
      --bg:#14171d; --s1:#1b1f27; --s2:#232833; --s3:#2d3341; --line:#2a303c; --line2:#3a4252;
      --tx:#e7eaf0; --tx2:#aeb6c4; --tx3:#828b9c;
      --acc:#4c9aff; --acc-bg:rgba(76,154,255,.14);
      --err:#f26671; --err-bg:rgba(242,102,113,.13);
      --warn:#f0b44c; --warn-bg:rgba(240,180,76,.13);
      --ok:#3dbd84; --ok-bg:rgba(61,189,132,.13);
      --fp:#ad96f8; --fp-bg:rgba(173,150,248,.14); --info: var(--acc);
      --h: 30px; --h-sm: 26px; --r: 8px; --r-sm: 6px; --pad: 12px; --fs: 13px; --fs-sm: 12px; --fs-xs: 11px; }
    .num { font-variant-numeric: tabular-nums; }

    /* nut noi QC */
    .fab { position: fixed; right: 16px; bottom: 16px; width: 44px; height: 44px; border-radius: 12px; border: 1px solid #3f82dc;
           background: #2a6fcf; color: #fff; font-weight: 700; font-size: 13px; letter-spacing: .4px; cursor: pointer; z-index: 2147483000;
           box-shadow: 0 4px 14px rgba(0,0,0,.45); transition: background .12s; }
    .fab:hover { background: #3580e6; }
    .fab.on { background: var(--s2); border-color: var(--acc); color: var(--acc); box-shadow: 0 0 0 3px rgba(76,154,255,.2), 0 4px 14px rgba(0,0,0,.45); }
    .fab.on:hover { background: var(--s3); }
    .fab .n { position: absolute; top: -7px; right: -7px; min-width: 19px; height: 19px; padding: 0 5px; border-radius: 10px; font-size: 11px;
              line-height: 19px; font-weight: 700; background: var(--err); color: #fff; box-shadow: 0 0 0 2px #14171d; font-variant-numeric: tabular-nums; }
    .fab .n.w { background: var(--warn); color: #2a1d00; }

    /* khung panel */
    .panel { position: fixed; right: 16px; bottom: 72px; width: 400px; max-height: 80vh; display: flex; flex-direction: column;
             background: var(--bg); color: var(--tx); border: 1px solid var(--line2); border-radius: 10px; z-index: 2147483000;
             box-shadow: 0 16px 40px rgba(0,0,0,.55); min-width: 300px; max-width: 760px; font-size: var(--fs); line-height: 1.4; overflow: hidden; outline: none; container-type: inline-size; }
    .panel.tall { height: min(84vh, 760px); }
    .hd { flex: none; cursor: move; user-select: none; display: flex; align-items: center; gap: 8px; padding: 6px 6px 6px 12px;
          background: var(--s1); border-bottom: 1px solid var(--line); }
    .hd .ttl { font-weight: 700; font-size: 14px; white-space: nowrap; }
    .hd .job { color: var(--tx2); background: var(--s2); border: 1px solid var(--line); border-radius: 6px; padding: 0 7px; font-size: 11.5px; line-height: 18px; white-space: nowrap; }
    .tabs { margin-left: auto; display: inline-flex; gap: 2px; padding: 2px; background: var(--bg); border: 1px solid var(--line); border-radius: 7px; }
    .tab { display: inline-flex; align-items: center; gap: 5px; border: 0; background: none; color: var(--tx2); font-size: 12px; height: 24px; padding: 0 9px; border-radius: 5px; cursor: pointer; white-space: nowrap; }
    .tab:hover { color: var(--tx); background: var(--s2); }
    .tab.on { background: var(--s3); color: var(--tx); font-weight: 600; }
    .tab .bd { font-size: 10.5px; line-height: 15px; padding: 0 5px; border-radius: 8px; background: var(--fp-bg); color: var(--fp); font-weight: 700; }
    .icon { flex: none; width: 28px; height: 28px; border: 0; background: none; color: var(--tx3); border-radius: 6px; cursor: pointer; font-size: 18px; line-height: 1; }
    .icon:hover { background: var(--s2); color: var(--tx); }
    .rz { position: absolute; right: 0; bottom: 0; width: 16px; height: 16px; cursor: nwse-resize; z-index: 3;
          background: linear-gradient(135deg, transparent 52%, #5b6579 52%, #5b6579 60%, transparent 60%, transparent 72%, #5b6579 72%, #5b6579 80%, transparent 80%); }

    /* nut */
    button.b { display: inline-flex; align-items: center; justify-content: center; gap: 6px; white-space: nowrap; font-size: 12.5px; line-height: 1;
               height: var(--h); padding: 0 11px; border-radius: 7px; cursor: pointer; border: 1px solid var(--line2); background: var(--s2); color: var(--tx);
               transition: background .12s, border-color .12s; }
    button.b:hover:not([disabled]) { background: var(--s3); border-color: #4a5366; }
    button.b[disabled], .segb[disabled], .chip[disabled], input[disabled], select[disabled] { opacity: .5; cursor: default; }
    button.b.primary, button.b.save { background: var(--acc); border-color: var(--acc); color: #051a33; font-weight: 700; }
    button.b.primary:hover:not([disabled]), button.b.save:hover:not([disabled]) { background: #66a9ff; border-color: #66a9ff; }
    button.b.ghost { background: transparent; }
    button.b.sm { height: var(--h-sm); padding: 0 9px; font-size: var(--fs-sm); border-radius: var(--r-sm); }
    button.b.danger { background: transparent; color: var(--err); border-color: rgba(242,102,113,.45); }
    button.b.danger:hover:not([disabled]), button.b.danger.on { background: var(--err-bg); border-color: var(--err); }
    button:focus-visible, select:focus-visible, input:focus-visible, [tabindex="0"]:focus-visible { outline: 2px solid var(--acc); outline-offset: 1px; }
    .spin { display: inline-block; flex: none; width: 12px; height: 12px; border-radius: 50%; border: 2px solid rgba(255,255,255,.22);
            border-top-color: var(--acc); animation: sp .8s linear infinite; }
    button.b.primary .spin { border-color: rgba(5,26,51,.25); border-top-color: #051a33; }
    @keyframes sp { to { transform: rotate(360deg); } }

    /* hang chay QC + thong bao */
    .runrow { flex: none; display: flex; align-items: center; gap: 8px; padding: 8px var(--pad) 4px; }
    .runrow .b.primary { min-width: 124px; }
    .runrow .sp { flex: 1; }
    .b .bd { font-size: 10.5px; line-height: 15px; padding: 0 5px; border-radius: 8px; background: var(--fp-bg); color: var(--fp); font-weight: 700; }
    .meta { flex: none; padding: 0 var(--pad) 8px; color: var(--tx2); font-size: var(--fs-sm); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
    .meta .spin { margin-right: 6px; vertical-align: -2px; }
    .meta b { color: var(--tx); font-weight: 600; }
    .lnk { flex: none; background: none; border: 0; color: var(--warn); cursor: pointer; font-size: 12px; padding: 2px 0; white-space: nowrap; }
    .lnk:hover { text-decoration: underline; }
    .banner { flex: none; margin: 0 12px 8px; padding: 7px 10px; border-radius: 7px; border: 1px solid var(--line); border-left-width: 3px;
              font-size: 12.5px; line-height: 1.4; display: flex; gap: 8px; align-items: center; }
    .banner .bt { flex: 1; min-width: 0; }
    .banner.todo { background: var(--warn-bg); border-color: rgba(240,180,76,.3); border-left-color: var(--warn); color: #f7dcaa; cursor: help; }
    .banner.done { background: var(--ok-bg); border-color: rgba(61,189,132,.3); border-left-color: var(--ok); color: #aeeccd; cursor: help; }
    .banner.err { background: var(--err-bg); border-color: rgba(242,102,113,.3); border-left-color: var(--err); color: #ffc7cc; flex-direction: column; align-items: stretch; white-space: pre-wrap; }
    .banner.err .hx { color: var(--tx); white-space: normal; }
    .banner.info { background: var(--s1); border-left-color: var(--acc); color: var(--tx2); }
    .warnpop { flex: none; margin: 0 12px 8px; padding: 7px 10px; background: var(--warn-bg); border: 1px solid rgba(240,180,76,.3); border-radius: 7px;
               color: #f7dcaa; font-size: 12px; line-height: 1.5; max-height: 110px; overflow: auto; }

    /* tong quan: 4 o so lieu + loc theo loai co */
    .kpis { flex: none; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; padding: 0 12px 8px; }
    .kpi { min-width: 0; text-align: left; font: inherit; color: var(--tx); background: var(--s1); border: 1px solid var(--line); border-radius: 8px; padding: 5px 8px 4px; }
    button.kpi { cursor: pointer; }
    button.kpi:hover { background: var(--s2); border-color: var(--line2); }
    .kpi.on { border-color: var(--acc); box-shadow: inset 0 0 0 1px var(--acc); }
    .kpi .v { display: block; font-size: 18px; font-weight: 700; line-height: 1.2; font-variant-numeric: tabular-nums; white-space: nowrap; }
    .kpi .l { display: block; font-size: 11px; color: var(--tx2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .kpi.e .v { color: var(--err); } .kpi.w .v { color: var(--warn); } .kpi.f .v { color: var(--fp); } .kpi.ok .v { color: var(--ok); } .kpi.z .v { color: var(--tx3); }
    .chips { flex: none; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 0 var(--pad) 8px; }
    .chip { flex: none; display: inline-flex; align-items: center; gap: 6px; height: 24px; padding: 0 9px; border-radius: 12px; border: 1px solid var(--line);
            background: var(--s1); color: var(--tx2); font-size: 12px; cursor: pointer; white-space: nowrap; }
    .chip:hover { color: var(--tx); border-color: var(--line2); }
    .chip.on { color: var(--tx); border-color: var(--acc); background: var(--acc-bg); }
    .chip b { color: var(--tx); font-weight: 600; font-variant-numeric: tabular-nums; }
    .dot { flex: none; width: 7px; height: 7px; border-radius: 50%; background: var(--warn); }
    .dot.e { background: var(--err); }

    /* thanh dieu huong + loc dang bat */
    .tools { flex: none; display: flex; align-items: center; gap: 6px; padding: 6px 12px; background: var(--s1); border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }
    .tools .pos { min-width: 70px; text-align: center; font-size: 12px; color: var(--tx2); font-variant-numeric: tabular-nums; white-space: nowrap; }
    .tools .pos b { color: var(--tx); }
    .tools .sp { flex: 1; }
    .seg { display: inline-flex; border: 1px solid var(--line2); border-radius: 7px; overflow: hidden; }
    .segb { background: var(--s2); color: var(--tx2); border: 0; height: 26px; padding: 0 9px; font-size: 12px; cursor: pointer; white-space: nowrap; }
    .segb + .segb { border-left: 1px solid var(--line2); }
    .segb:hover { color: var(--tx); }
    .segb.on { background: var(--acc-bg); color: var(--tx); font-weight: 600; }
    .filt { flex: none; display: flex; align-items: center; gap: 8px; padding: 4px 8px 4px 12px; font-size: 12px; color: var(--tx2); background: var(--acc-bg); border-bottom: 1px solid var(--line); }
    .filt .grow b { color: var(--tx); font-weight: 600; }

    /* danh sach co */
    .list { flex: 1; min-height: 80px; overflow: auto; padding-bottom: 6px; scrollbar-width: thin; scrollbar-color: #3a4152 transparent; transition: opacity .15s; }
    .list.busy { opacity: .5; }
    .grow { flex: 1; min-width: 0; }
    .gh { position: sticky; top: 0; z-index: 1; display: flex; align-items: center; gap: 8px; height: 34px; padding: 0 12px 0 9px; cursor: pointer;
          background: var(--bg); border-bottom: 1px solid var(--line); border-left: 3px solid transparent; }
    .gh.e { border-left-color: var(--err); } .gh.w { border-left-color: var(--warn); } .gh.done { border-left-color: var(--fp); }
    .gh:hover, .gh.open { background: var(--s1); }
    .gh.done .gl, .gh.done .gi { color: var(--tx3); }
    .gh.cur .cid { background: var(--acc); color: #051a33; }
    .gh.cur { background: #19212d; }
    .chev { flex: none; width: 10px; color: var(--tx3); font-size: 10px; }
    .cid { flex: none; min-width: 40px; text-align: center; border-radius: 5px; padding: 1px 6px; font-size: 12px; font-weight: 700; background: #22314a; color: #cfe2ff; font-variant-numeric: tabular-nums; white-space: nowrap; }
    .cid.na { background: var(--s2); color: var(--tx3); font-weight: 500; }
    .gh .gl { flex: none; max-width: 38%; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .gh .gi { flex: 1; min-width: 0; color: var(--tx2); font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .cc { flex: none; margin-left: auto; display: flex; gap: 4px; }
    .pill { flex: none; font-size: 11px; line-height: 17px; font-weight: 700; border-radius: 9px; padding: 0 7px; white-space: nowrap; font-variant-numeric: tabular-nums; }
    .pill.e { background: var(--err-bg); color: var(--err); } .pill.w { background: var(--warn-bg); color: var(--warn); } .pill.f { background: var(--fp-bg); color: var(--fp); }
    .fh { position: sticky; top: 0; z-index: 1; display: flex; align-items: center; gap: 8px; height: 28px; padding: 0 12px; cursor: pointer;
          background: var(--bg); border-bottom: 1px solid var(--line); font-size: 11px; font-weight: 700; color: var(--tx2); text-transform: uppercase; letter-spacing: .5px; }
    .fh:hover { color: var(--tx); background: var(--s1); }
    .fh .c { margin-left: auto; font-weight: 500; text-transform: none; letter-spacing: 0; font-size: 11.5px; }
    .it { display: flex; gap: 8px; margin: 4px 8px 4px 22px; padding: 5px 8px; border-radius: 7px; background: var(--s1); border: 1px solid var(--line);
          border-left: 3px solid var(--tx3); cursor: pointer; }
    .list.byframe .it { margin-left: 8px; }
    .it:hover { background: var(--s2); }
    .it.ERROR { border-left-color: var(--err); } .it.WARNING { border-left-color: var(--warn); } .it.done { border-left-color: var(--fp); }
    .it.act { background: #1c283a; border-color: var(--acc); box-shadow: 0 0 0 1px var(--acc); }
    .fr { align-self: flex-start; flex: none; min-width: 56px; text-align: center; margin-top: 1px; border-radius: 5px; padding: 1px 5px; font-size: 11.5px; font-weight: 600;
          background: var(--s3); color: var(--tx2); font-variant-numeric: tabular-nums; white-space: nowrap; }
    .fr.id { min-width: 40px; background: #22314a; color: #cfe2ff; font-weight: 700; }
    .t { font-weight: 600; font-size: 12.5px; line-height: 20px; }
    .t .sub { color: var(--tx2); font-weight: 400; font-size: 12px; }
    .nrow { display: flex; align-items: flex-start; gap: 6px; }
    .note { flex: 1; min-width: 0; color: #d3d8e2; font-size: 12px; line-height: 20px; word-break: break-word;
            display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
    .note.fpd { color: var(--tx3); text-decoration: line-through; text-decoration-color: rgba(173,150,248,.6); }
    .fix { margin-top: 2px; color: var(--ok); font-size: 12px; display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden; }
    .vb { flex: none; height: 22px; margin-top: -1px; padding: 0 8px; border-radius: 6px; border: 1px solid var(--line2); background: transparent; color: var(--tx2);
          font-size: 11.5px; cursor: pointer; white-space: nowrap; }
    .vb:hover { border-color: var(--fp); color: var(--fp); }
    .vb.on { background: var(--fp-bg); border-color: var(--fp); color: var(--fp); font-weight: 700; }
    input.ln { display: block; width: 100%; height: var(--h-sm); margin: 4px 0 2px; background: var(--bg); color: var(--tx); border: 1px solid var(--line2); border-radius: var(--r-sm); padding: 0 8px; font-size: var(--fs-sm); }
    input.ln:focus { outline: none; border-color: var(--acc); }
    input.ln::placeholder { color: var(--tx3); }
    .empty { padding: 28px 22px; color: var(--tx2); text-align: center; line-height: 1.6; font-size: 12.5px; }
    .empty .et { color: var(--tx); font-weight: 600; font-size: 13px; margin-bottom: 4px; display: flex; gap: 8px; align-items: center; justify-content: center; }
    .empty.ok .et { color: var(--ok); }
    .empty .b { margin-top: 10px; }
    .foot { flex: none; display: flex; align-items: center; gap: 8px; padding: 5px 22px 5px 12px; border-top: 1px solid var(--line); background: var(--s1); font-size: 11.5px; color: var(--tx3); }
    .foot .tx { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .foot b { color: var(--tx2); font-weight: 600; }
    .kbd { display: inline-block; min-width: 16px; text-align: center; font-size: 10.5px; line-height: 15px; border: 1px solid var(--line2); border-bottom-width: 2px; border-radius: 4px; padding: 0 3px; color: var(--tx2); }

    /* tab bao cao */
    .report { flex: 1; overflow: auto; padding: 10px 12px 14px; scrollbar-width: thin; scrollbar-color: #3a4152 transparent; }
    .report .kpis { padding: 0; }
    .report h4 { margin: 16px 0 6px; font-size: 11px; color: var(--tx2); text-transform: uppercase; letter-spacing: .5px; font-weight: 700; }
    .card { background: var(--s1); border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; }
    .muted { color: var(--tx2); font-size: var(--fs-sm); }
    .tags { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
    .acts2 { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin-top: 8px; }
    .acts2 .danger { margin-left: auto; }
    table.tb { width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
    table.tb th { text-align: right; color: var(--tx3); font-weight: 600; font-size: 11px; padding: 3px 6px; border-bottom: 1px solid var(--line2); white-space: nowrap; }
    table.tb td { text-align: right; padding: 5px 6px; border-bottom: 1px solid var(--line); vertical-align: top; }
    table.tb th:first-child, table.tb td:first-child { text-align: left; padding-left: 0; }
    table.tb td.f { color: var(--fp); font-weight: 600; }
    table.tb td.down { color: var(--ok); } table.tb td.up { color: var(--err); } table.tb td.dim, table.tb td.pct { color: var(--tx3); }
    table.tb tr.sum td { font-weight: 700; border-bottom: 0; }
    .bar { display: flex; height: 5px; margin-top: 4px; border-radius: 3px; background: var(--s3); overflow: hidden; }
    .bar i { display: block; height: 100%; } .bar i.e { background: var(--err); } .bar i.w { background: var(--warn); }
    .spark { display: flex; align-items: flex-end; gap: 3px; height: 40px; margin: 2px 0 6px; padding-bottom: 1px; border-bottom: 1px solid var(--line2); }
    .spark i { flex: 1; max-width: 22px; min-height: 2px; border-radius: 2px 2px 0 0; background: var(--acc); opacity: .55; }
    .spark i:last-child { opacity: 1; }

    /* tab luat */
    .rules { flex: 1; overflow: auto; padding: 8px 12px 10px; scrollbar-width: thin; scrollbar-color: #3a4152 transparent; }
    .rules h4 { margin: 12px 0 6px; font-size: 11px; color: var(--tx2); text-transform: uppercase; letter-spacing: .5px; font-weight: 700; }
    .hint { margin: 0 12px 8px; padding: 7px 10px; background: var(--warn-bg); border: 1px solid rgba(240,180,76,.3); color: #f7dcaa;
            border-radius: 7px; font-size: 12px; display: flex; gap: 8px; align-items: center; }
    .hint span { flex: 1; }
    .status { display: flex; align-items: center; gap: 8px; padding: 0 12px 8px; color: var(--tx2); font-size: 12px; line-height: 1.45; }
    .status.err { color: var(--err); white-space: pre-wrap; }
    .presetbox select { height: var(--h); }
    .fld select { height: var(--h-sm); }
    .presetbox select, .fld select { width: 100%; background: var(--s1); color: var(--tx); border: 1px solid var(--line2); border-radius: var(--r-sm); padding: 0 8px; font-size: 12.5px; }
    .ridrow { padding: 4px 2px 0; font-size: 12px; color: var(--warn); }
    .sec { margin-top: 8px; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
    .sech { display: flex; align-items: center; gap: 7px; width: 100%; background: var(--s1); border: 0; color: var(--tx); font-size: 12.5px; font-weight: 600; padding: 7px 10px; cursor: pointer; text-align: left; }
    .sech:hover { background: var(--s2); }
    .secb { padding: 8px 10px; display: flex; flex-direction: column; gap: 6px; }
    .rule input[type=checkbox], .fld input[type=checkbox] { accent-color: var(--acc); width: 14px; height: 14px; margin: 0; flex: none; }
    .rule { background: var(--s1); border: 1px solid var(--line); border-radius: 8px; padding: 6px 10px; margin-bottom: 5px; }
    .rule.off { background: transparent; }
    .rule.off .n { color: var(--tx3); }
    .rh { display: flex; align-items: center; gap: 8px; }
    .rh .n { flex: 1; min-width: 0; font-weight: 600; font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .more { flex: none; background: none; border: 0; color: var(--tx3); cursor: pointer; font-size: 12px; padding: 0 4px; }
    .more:hover { color: var(--tx); }
    .rule .d { margin: 3px 0 0 22px; color: var(--tx2); font-size: 11.5px; }
    .need { margin: 3px 0 0 22px; color: var(--warn); font-size: 11.5px; }
    .flds { margin: 6px 0 1px 22px; display: flex; flex-direction: column; gap: 5px; }
    .fld { display: grid; grid-template-columns: 1fr 76px; gap: 1px 8px; align-items: center; font-size: 12px; color: #c4cbd9; }
    .fld.bool { display: flex; gap: 8px; }
    .fld.wide { grid-template-columns: 1fr 150px; }
    .fld input[type=number] { width: 100%; height: var(--h-sm); background: var(--bg); color: var(--tx); border: 1px solid var(--line2); border-radius: var(--r-sm); padding: 0 7px; font-size: var(--fs-sm); font-variant-numeric: tabular-nums; }
    .fld input[type=number]:focus, .fld select:focus { outline: none; border-color: var(--acc); }
    .fld input[disabled] { opacity: .5; }
    .fld em { grid-column: 1 / -1; font-style: normal; font-size: 11px; color: var(--warn); text-align: right; }
    .fld.chg span:first-child { color: var(--warn); }
    .gap { height: 2px; }
    .kv { display: grid; grid-template-columns: 108px 1fr; gap: 3px 8px; font-size: 12px; overflow-wrap: anywhere; }
    .kv span:nth-child(odd) { color: var(--tx2); }
    table.sz { border-collapse: collapse; width: 100%; font-size: 11.5px; font-variant-numeric: tabular-nums; }
    table.sz td, table.sz th { padding: 3px 4px; white-space: nowrap; border-bottom: 1px solid var(--line); text-align: left; }
    table.sz th { color: var(--tx3); font-weight: 600; }
    .rfoot { flex: none; display: flex; align-items: center; gap: 6px; padding: 6px 22px 6px 12px; border-top: 1px solid var(--line); background: var(--s1); }
    .rfoot.dirty { border-top-color: var(--warn); }
    .rfoot .tx { flex: 1; min-width: 0; font-size: 11.5px; color: var(--tx2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .rfoot.dirty .tx { color: var(--warn); } .rfoot .tx.bad { color: var(--err); } .rfoot .tx.good { color: var(--ok); }

    /* panel hep (keo nho): bo chu thua de nut dong va nut nhom khong bi day ra ngoai */
    @container (max-width: 370px) {
      .hd .ttl, .tools .wide { display: none; }
      .kpis { gap: 4px; } .kpi { padding: 5px 6px 4px; }
      .tools .pos { min-width: 0; }
    }
    /* man hinh thap: thu gon o so lieu de danh cho danh sach */
    .tag.exp { display: inline-block; margin-left: 6px; padding: 0 5px; border: 1px solid var(--warn); border-radius: 4px;
               color: var(--warn); font-size: 10px; font-weight: 700; line-height: 15px; vertical-align: middle; }
    .bev { margin-top: 8px; cursor: default; }
    .bev canvas { display: block; border-radius: 6px; border: 1px solid var(--line2); max-width: 100%; }
    .bevlg { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 5px; font-size: 11px; color: var(--tx3); }
    .bevlg b { font-weight: 600; }
    .bevlg .c { color: var(--acc); } .bevlg .a { color: #b8c0cf; } .bevlg .e { color: var(--ok); }
    .bevmsg { font-size: 12px; color: var(--tx2); padding: 4px 0; }
    .bevmsg.err { color: var(--err); }
    .addbox { margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--line); font-size: 12px; color: var(--tx2); }
    .addbox .row { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 6px; }
    .addbox .err { color: var(--err); } .addbox .ok { color: var(--ok); } .addbox .warn { color: var(--warn); }
    .addbox ul { margin: 4px 0 0; padding-left: 18px; }
    @media (max-height: 640px) {
      .kpis { gap: 4px; padding-bottom: 6px; }
      .kpi { display: flex; align-items: baseline; gap: 5px; padding: 3px 7px; }
      .kpi .v { font-size: 14px; }
      .runrow { padding: 6px 12px; }
    }
  `;

  // Ten de doc cua tung loai co
  const ISSUE_NAME = {
    LOW_LIDAR_PTS: 'Ít điểm LiDAR', BAD_SIZE: 'Sai kích thước', OVERLAP: 'Chồng box',
    HEADING_REVERSED: 'Ngược hướng', BOX_OFFSET: 'Box lệch điểm', TRACK_SIZE_DRIFT: 'Đổi kích thước',
    YAW_JUMP: 'Nhảy hướng', LONG_OCCLUSION: 'Che quá lâu',
    OUT_OF_SCOPE: 'Ngoài phạm vi', BOX_GROUND: 'Đáy lệch đất', MISSING_BOX: 'Thiếu box',
  };
  const nameOf = (i) => ISSUE_NAME[i] || i;
  const EXP_TIP = 'Tính năng thử nghiệm: bỏ phiếu 3 detector 3D. Trên 2 cảnh nuScenes model chưa thấy: bắt ~70% box thiếu có ≥5 điểm, '
    + '~9 báo nhầm / 100 frame. Nút Thêm box vào CVAT chưa được kiểm trên CVAT thật.';
  const expTag = () => h('span', { class: 'tag exp', title: EXP_TIP }, 'Thử nghiệm');

  /** replaceChildren nhung bo qua null / false (tranh chu "null" lot vao giao dien). */
  function put(el, ...nodes) {
    el.replaceChildren(...nodes.flat().filter((n) => n !== null && n !== undefined && n !== false));
  }

  // ---------------------------------------------------------------- luu ket qua qua cac lan tai lai trang
  const storeKey = () => `cuboidQc:last:${state.job.origin}:${state.job.jobId}`;

  function saveLast() {
    try {
      const r = state.last.result;
      sessionStorage.setItem(storeKey(), JSON.stringify({ ts: Date.now(),
        result: { summary: r.summary, items: r.items, warnings: r.warnings,
                  rules_id: r.rules_id, rules_modified: r.rules_modified, preset: r.preset } }));
    } catch (e) { /* day bo nho: bo qua, chi mat tinh nang khoi phuc */ }
  }

  function restoreLast() {
    try {
      const raw = sessionStorage.getItem(storeKey());
      if (!raw) return;
      const o = JSON.parse(raw);
      state.last = { result: o.result, restoredAt: o.ts };
      state.expanded = new Set();
      state.autoExpand = true;
    } catch (e) { /* du lieu hong: bo qua */ }
  }

  // ---------------------------------------------------------------- bao nham: nguoi gan danh dau co sai, ghi chu cho lead, luu log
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

  const noteStoreKey = () => `cuboidQc:notes:${state.job.origin}:${state.job.jobId}`;

  function loadLeadNotes() {
    try {
      const o = JSON.parse(localStorage.getItem(noteStoreKey()) || '{}');
      return o && typeof o === 'object' ? o : {};
    } catch (e) { return {}; }
  }

  /** Luu ngay khi go, KHONG render lai (render se lam mat con tro trong o nhap). */
  function setLeadNote(key, text) {
    if (text) state.leadNotes[key] = text; else delete state.leadNotes[key];
    try { localStorage.setItem(noteStoreKey(), JSON.stringify(state.leadNotes)); } catch (e) { /* day bo nho: bo qua */ }
  }

  const noteInput = (key, placeholder) => h('input', { type: 'text', class: 'ln', placeholder, value: state.leadNotes[key] || '',
    onclick: (e) => e.stopPropagation(), oninput: (e) => setLeadNote(key, e.target.value) });

  function clearMarks() {
    state.verdicts = {};
    state.leadNotes = {};
    state.confirmClear = false;
    saveVerdicts();
    try { localStorage.removeItem(noteStoreKey()); } catch (e) { /* bo qua */ }
    render();
  }

  // ---------------------------------------------------------------- nhat ky thao tac (de phan tich sau: tool yeu o dau)
  const eventKey = () => `cuboidQc:events:${state.job.origin}:${state.job.jobId}`;

  function loadEvents() {
    try {
      const o = JSON.parse(localStorage.getItem(eventKey()) || '[]');
      return Array.isArray(o) ? o : [];
    } catch (e) { return []; }
  }

  function logEvent(ev) {
    if (!state.job) return;
    state.events.push({ t: Date.now(), ...ev });
    if (state.events.length > 3000) state.events.splice(0, state.events.length - 3000);
    try { localStorage.setItem(eventKey(), JSON.stringify(state.events)); } catch (e) { /* day bo nho: bo qua */ }
  }

  /** Tai mot file CSV ve may (BOM de Excel doc dung tieng Viet). */
  function downloadCsv(name, csv) {
    const url = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }

  function saveEvents() {
    const r = state.last && state.last.result;
    downloadCsv(`nhat_ky_job${state.job.jobId}.csv`, L.eventsCsv({ jobId: state.job.jobId, rulesId: (r && r.rules_id) || '' }, state.events));
    setMsg(`Đã lưu nhat_ky_job${state.job.jobId}.csv (${state.events.length} sự kiện) vào thư mục tải về.`);
  }

  function setVerdict(key, v, it) {
    logEvent({ e: v === 'fp' ? 'fp' : 'unfp', issue: key.split('|')[1], label: it && it.label, frame: it && it.frame, obj: it ? L.uiIdOf(state.uiIds, it) : null });
    if (v) state.verdicts[key] = v; else delete state.verdicts[key];
    state.confirmClear = false;
    saveVerdicts();
    render();
  }

  /** Tai file CSV log bao nham ve may (BOM de Excel doc dung tieng Viet). */
  function saveLog() {
    const r = state.last && state.last.result;
    if (!r) return;
    const qt = loadQcTime();
    const info = { jobId: state.job.jobId, origin: state.job.origin, taskId: state.job.taskId, rulesId: r.rules_id || '', qcRuns: qt.runs, qcSeconds: qt.seconds };
    const name = `bao_nham_job${info.jobId}.csv`;
    downloadCsv(name, L.fpLogCsv(info, r.items, state.verdicts, state.leadNotes, state.uiIds));
    setMsg(`Đã lưu ${name} vào thư mục tải về. Gửi file cho lead.`);
  }

  async function copyJson() {
    const r = state.last && state.last.result;
    if (!r) return;
    const js = L.verdictJson(state.job.jobId, r.items, state.verdicts, state.uiIds, state.leadNotes);
    try {
      await navigator.clipboard.writeText(js);
      setMsg(`Đã sao chép JSON (${JSON.parse(js).flags.length} cờ, kèm mức lệch). Dán vào file .json.`);
    } catch (e) {
      setMsg('', 'Trình duyệt không cho sao chép tự động. Cho phép clipboard cho trang này rồi thử lại.');
    }
  }

  // ---------------------------------------------------------------- vi tri / kich thuoc panel (keo tha, keo goc, nho qua lan sau)
  const ZOOM = 1;                                       // phai trung voi `zoom` trong CSS cua .panel (hien khong dung zoom)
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
    const w = Math.min(Math.max(l.w, 300), Math.max(300, Math.min(760, W - 8)));      // rong 300-760 px, khong vuot man hinh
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

  /** Su kien ban phim xuat phat tu o nhap (go chu) hay khong. */
  const isEditable = (e) => { const t = e.composedPath()[0]; return !!t && /^(INPUT|SELECT|TEXTAREA)$/.test(t.tagName || ''); };

  /** J / K: muc sau / truoc khi con tro dang o trong panel (tab Ket qua). */
  function onPanelKey(e) {
    if (isEditable(e) || e.ctrlKey || e.metaKey || e.altKey || state.tab !== 'results') return;
    const k = (e.key || '').toLowerCase();
    if (k === 'j' || k === 'k') { e.preventDefault(); step(k === 'j' ? 1 : -1, true); }
  }

  function build() {
    host = h('div', { id: 'cuboid-qc-root' });
    // Phim go trong panel khong kich hoat phim tat CVAT. Ngoai o nhap: Ctrl/Cmd + phim (Ctrl+S, Ctrl+Z) va Delete van toi CVAT.
    for (const ev of ['keydown', 'keyup', 'keypress']) {
      host.addEventListener(ev, (e) => { if (!isEditable(e) && (e.ctrlKey || e.metaKey || e.key === 'Delete')) return; e.stopPropagation(); });
    }
    const root = host.attachShadow({ mode: 'open' });
    els.fab = h('button', { class: 'fab', title: 'Cuboid QC (kéo để di chuyển nút)', onmousedown: startFabDrag,
                            onclick: () => { if (!fabMoved) toggle(); } }, 'QC');
    els.panel = h('div', { class: 'panel', tabindex: '-1', onkeydown: onPanelKey });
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
    const sizes = Object.entries(R.size_ranges || {});
    const isOff = (id) => D.disabled.includes(id);
    const toggle = (id, on) => {
      D.disabled = on ? D.disabled.filter((x) => x !== id) : [...D.disabled, id];
      render();
    };
    const setVal = (k, v) => { D.values[k] = v; render(); };
    // khoi / card dang mo duoc nho trong state vi moi thay doi deu ve lai ca panel
    const flip = (key) => { if (state.openRules.has(key)) state.openRules.delete(key); else state.openRules.add(key); render(); };
    const section = (key, title, tip, body) => h('div', { class: 'sec' },
      h('button', { class: 'sech', title: tip, 'aria-expanded': String(state.openRules.has(key)), onclick: () => flip(key) },
        h('span', { class: 'chev' }, state.openRules.has(key) ? '▾' : '▸'), title),
      state.openRules.has(key) ? h('div', { class: 'secb' }, body) : null);

    const field = (k) => {
      const sp = R.editable[k];
      const cur = D.values[k];
      const changed = cur !== sp.default;
      const cls = 'fld' + (changed ? ' chg' : '');
      const tip = `Mặc định ${sp.default}` + (sp.type === 'bool' ? '' : `, khoảng ${sp.min}–${sp.max}`);
      if (sp.type === 'bool') {
        return h('label', { class: cls + ' bool', title: tip },
          h('input', { type: 'checkbox', checked: !!cur, disabled: state.rulesBusy, onchange: (e) => setVal(k, e.target.checked) }),
          h('span', {}, sp.label));
      }
      return h('label', { class: cls, title: tip },
        h('span', {}, sp.label),
        h('input', { type: 'number', value: String(cur), step: sp.type === 'int' ? '1' : 'any', min: String(sp.min), max: String(sp.max),
                     disabled: state.rulesBusy || isOff(sp.check),
                     onchange: (e) => { const n = Number(e.target.value); setVal(k, Number.isFinite(n) && e.target.value !== '' ? n : sp.default); } }),
        changed ? h('em', {}, `mặc định ${sp.default}`) : null);
    };

    // ---- khoi 1: bo luat va toa do cam bien
    const presets = R.presets || [];
    const cur = presets.find((p) => p.id === R.preset);
    const pickPreset = (id) => {
      if (id === R.preset) return;
      if (R.modified || dirty) { state.pendingPreset = id; render(); } else saveRules({ preset: id });
    };
    const presetBox = h('div', { class: 'presetbox' },
      presets.length ? h('select', { title: (cur ? 'Bộ luật. ' + cur.desc : 'Bộ luật') + NL + 'Mã luật ' + R.rules_id, disabled: state.rulesBusy, onchange: (e) => pickPreset(e.target.value) },
        R.preset ? null : h('option', { value: '', selected: true }, 'Tùy chỉnh (khởi động bằng --profile/--config)'),
        presets.map((p) => h('option', { value: p.id, selected: p.id === R.preset }, p.name))) : null,
      R.modified ? h('div', { class: 'ridrow' }, 'Đã chỉnh so với mặc định') : null,
      state.pendingPreset ? h('div', { class: 'hint', style: 'margin:6px 0 0' },
        h('span', {}, `Chuyển sang "${presetName(state.pendingPreset)}" sẽ bỏ chỉnh sửa hiện tại.`),
        h('button', { class: 'b sm', onclick: () => saveRules({ preset: state.pendingPreset }) }, 'Chuyển'),
        h('button', { class: 'b sm ghost', onclick: () => { state.pendingPreset = ''; render(); } }, 'Hủy')) : null);

    const F = R.frame, DF = D.frame;
    const FRONT_TEXT = { '+x': '+x (x về phía trước)', '-x': '-x (x về phía sau)', '+y': '+y (y về phía trước)', '-y': '-y (y về phía sau)' };
    const frameTip = ['Chỉ ảnh hưởng HEADING_REVERSED khi job có ego pose. Kích thước, khoảng cách, yaw nhảy... không phụ thuộc hệ trục.',
      F && F.note].filter(Boolean).join(NL);
    const frameBox = F && DF ? section('frame', 'Tọa độ cảm biến', frameTip, [
      h('div', { class: 'kv' },
        F.name ? [h('span', {}, 'Hệ'), h('span', {}, F.name)] : null,
        F.origin ? [h('span', {}, 'Gốc (0,0,0)'), h('span', {}, F.origin)] : null,
        F.axes ? [h('span', {}, 'Trục'), h('span', {}, F.axes)] : null),
      h('label', { class: 'fld wide' + (DF.front_axis !== F.defaults.front_axis ? ' chg' : '') },
        h('span', {}, 'Mũi xe theo trục'),
        h('select', { disabled: state.rulesBusy, onchange: (e) => { DF.front_axis = e.target.value; render(); } },
          F.options.map((o) => h('option', { value: o, selected: DF.front_axis === o }, FRONT_TEXT[o] || o)))),
      h('label', { class: 'fld' + (DF.ground_z !== F.defaults.ground_z ? ' chg' : '') },
        h('span', {}, 'Độ cao mặt đất z (m)'),
        h('input', { type: 'number', step: 'any', value: String(DF.ground_z), min: String(F.ground_range[0]), max: String(F.ground_range[1]),
                     disabled: state.rulesBusy,
                     onchange: (e) => { const n = Number(e.target.value); DF.ground_z = Number.isFinite(n) && e.target.value !== '' ? n : F.defaults.ground_z; render(); } }),
        )]) : null;

    // ---- khoi 2: cac kiem tra. Dang bat: hien tham so; dang tat: chi dong tom tat, bam de mo
    const card = (c) => {
      const off = isOff(c.id);
      const fields = Object.keys(R.editable).filter((k) => R.editable[k].check === c.id);
      const open = !off || state.openRules.has(c.id);
      return h('div', { class: 'rule' + (off || !c.enabled ? ' off' : '') + (open ? ' open' : '') },
        h('div', { class: 'rh' },
          h('input', { type: 'checkbox', checked: !off, disabled: state.rulesBusy, title: off ? 'Bật kiểm tra' : 'Tắt kiểm tra',
                       onchange: (e) => toggle(c.id, e.target.checked) }),
          h('span', { class: 'n', title: [c.name, c.rule, c.id].join(NL) }, ISSUE_NAME[c.id] || c.name, c.experimental || L.isExperimental(c.id) ? expTag() : null),
          off ? h('button', { class: 'more', title: open ? 'Thu gọn' : 'Xem tham số', 'aria-expanded': String(open), onclick: () => flip(c.id) },
            open ? '▾' : '▸') : null),
        off && open ? h('div', { class: 'd' }, c.rule) : null,
        !c.enabled ? h('div', { class: 'need' }, c.id === 'MISSING_BOX' ? 'Chưa chạy: server chưa nạp kết quả detector (--detections)' : 'Chưa chạy: cần ego pose') : null,
        open && fields.length ? h('div', { class: 'flds' }, fields.map(field)) : null);
    };

    // ---- khoi 3: bang kich thuoc
    const sizeBox = sizes.length ? section('sizes', `Kích thước class (${sizes.length})`, 'Khoảng cho phép theo từng class, đơn vị mét',
      h('table', { class: 'sz' }, h('tr', {}, h('th', {}, 'Class'), h('th', {}, 'w (m)'), h('th', {}, 'l (m)'), h('th', {}, 'h (m)')),
        sizes.map(([c, d]) => h('tr', {}, h('td', {}, c.replace(/^(vehicle|human|movable_object)\./, '')),
          (d || []).map((x) => h('td', {}, x[0].toFixed(2) + '–' + x[1].toFixed(2))))))) : null;

    // ---- chan ghim: chi noi bat khi co thay doi
    const reset = R.modified ? (state.confirmReset ?
      h('button', { class: 'b sm danger on', disabled: state.rulesBusy, onclick: () => saveRules({ reset: true }) }, 'Chắc chắn?') :
      h('button', { class: 'b sm ghost', disabled: state.rulesBusy, onclick: () => { state.confirmReset = true; render(); } }, 'Khôi phục mặc định')) : null;
    const note = state.rulesErr || state.rulesMsg || (dirty ? 'Chưa lưu' : 'Chưa có thay đổi');
    const foot = h('div', { class: 'rfoot' + (dirty ? ' dirty' : '') },
      h('span', { class: 'tx' + (state.rulesErr ? ' bad' : state.rulesMsg ? ' good' : ''),
                  title: note + NL + 'Luật lưu trên server, dùng chung cho mọi người' }, note),
      reset,
      dirty ? h('button', { class: 'b sm ghost', disabled: state.rulesBusy, onclick: () => { initDraft(); render(); } }, 'Hoàn tác') : null,
      dirty ? h('button', { class: 'b save', disabled: state.rulesBusy,
                            onclick: () => saveRules({ values: D.values, disabled: D.disabled, frame: D.frame }) }, 'Lưu luật') : null);

    return [h('div', { class: 'rules' },
      presetBox,
      frameBox,
      h('h4', {}, `Kiểm tra (${R.checks.filter((c) => !isOff(c.id)).length}/${R.checks.length})`),
      R.checks.map(card),
      h('div', { class: 'gap' }),
      sizeBox), foot];
  }

  const SEV_NAME = { ERROR: 'Lỗi', WARNING: 'Cảnh báo' };

  /** Props cho mot khoi bam duoc bang chuot va ban phim (Enter / Space tren chinh khoi do, khong tinh nut con ben trong).
   *  Bam chuot khong lay focus (giu phim tat CVAT nhu truoc); chi phim Tab moi dua focus vao. */
  const pressable = (fn, extra) => ({ ...extra, tabindex: '0', role: 'button', onclick: fn,
    onmousedown: (e) => { if (!/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) e.preventDefault(); },
    onkeydown: (e) => { if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); fn(e); } } });

  /** Thanh ngang / cot co do dai theo ti le (dat qua CSSOM, khong dung thuoc tinh style). */
  function sized(cls, prop, pct, title) {
    const el = h('i', { class: cls, title });
    el.style[prop] = Math.max(0, Math.min(100, pct)) + '%';
    return el;
  }

  function setTab(t) {
    state.tab = t;
    if (t === 'rules' && !state.rules) loadRules();
    render();
  }

  /** Bam o so lieu: loc theo muc do (bam lai de bo loc), luon quay ve tab Ket qua. */
  function sevFilter(sev) {
    state.filter.severity = state.tab === 'results' && state.filter.severity === sev ? '' : sev;
    state.tab = 'results';
    render();
  }

  const openOptions = () => sendBg({ type: 'qc-open-options' }).catch(() => {});

  /** Bon o so lieu cua job (chi tu ket qua QC va danh dau bao nham). */
  function kpiRow(ov) {
    const on = (sev) => state.tab === 'results' && state.filter.severity === sev;
    return h('div', { class: 'kpis' },
      h('button', { class: 'kpi ' + (ov.todo ? 'e' : 'ok') + (on('ERROR') ? ' on' : ''), 'aria-pressed': String(on('ERROR')), onclick: () => sevFilter('ERROR'),
                    title: 'Cờ mức Lỗi chưa báo nhầm: phải sửa hoặc Báo nhầm trước khi nộp. Bấm để chỉ xem mức Lỗi.' },
        h('span', { class: 'v' }, ov.todo), h('span', { class: 'l' }, 'Lỗi cần sửa')),
      h('button', { class: 'kpi ' + (ov.warnings ? 'w' : 'z') + (on('WARNING') ? ' on' : ''), 'aria-pressed': String(on('WARNING')), onclick: () => sevFilter('WARNING'),
                    title: 'Cờ mức Cảnh báo chưa báo nhầm: nên xem, không bắt buộc. Bấm để chỉ xem mức Cảnh báo.' },
        h('span', { class: 'v' }, ov.warnings), h('span', { class: 'l' }, 'Cảnh báo')),
      h('button', { class: 'kpi ' + (ov.fp ? 'f' : 'z'), onclick: () => setTab('report'), title: 'Cờ đã đánh dấu Báo nhầm. Bấm để mở Báo cáo và gửi log cho lead.' },
        h('span', { class: 'v' }, ov.fp), h('span', { class: 'l' }, 'Báo nhầm')),
      h('div', { class: 'kpi', title: `${ov.flagged} mục có cờ trên ${ov.cuboids} box (box đếm theo từng frame)` },
        h('span', { class: 'v' }, L.fmtPct(ov.rate)), h('span', { class: 'l' }, 'Box có cờ')));
  }

  /** Tab Bao cao: so lieu theo loai co, lich su chay, gui lead. Chi dung du lieu co that (ket qua, danh dau, nhat ky). */
  function reportView(r, ov) {
    if (!r) return h('div', { class: 'report' }, h('div', { class: 'empty' }, h('div', { class: 'et' }, 'Chưa có số liệu'), 'Chạy QC để có thống kê và log gửi lead.'));
    const marked = L.fpCases(r.items, state.verdicts);
    const byIssue = marked.reduce((m, c) => m.set(c.issue, (m.get(c.issue) || 0) + 1), new Map());
    const qt = loadQcTime();
    const lead = [
      h('h4', {}, 'Gửi lead'),
      h('div', { class: 'card' },
        marked.length ? h('div', { class: 'tags' }, h('span', { class: 'muted' }, 'Báo nhầm:'),
          [...byIssue].map(([i, n]) => h('span', { class: 'pill f', title: helpOf(i) }, `${nameOf(i)} ${n}`))) :
        h('div', { class: 'muted' },
          'Chưa đánh dấu báo nhầm nào. Cờ sai: bấm "Báo nhầm" ở mục đó trong tab Kết quả.'),
        noteInput('', 'Ghi chú chung cho lead (vd. frame thiếu box)'),
        h('div', { class: 'acts2' },
          h('button', { class: 'b sm primary', title: 'Tải file CSV: báo nhầm, ghi chú, link tới frame. File này gửi cho lead', onclick: saveLog }, 'Lưu log (.csv)'),
          h('button', { class: 'b sm ghost', title: 'Mọi cờ kèm mức lệch', onclick: copyJson }, 'Sao chép JSON'),
          h('button', { class: 'b sm ghost', title: 'Nhật ký thao tác: lần chạy QC, báo nhầm, mục đã xử lý. Dùng để phân tích tool yếu ở đâu', onclick: saveEvents }, 'Lưu nhật ký'),
          state.confirmClear ?
            h('button', { class: 'b sm danger on', onclick: clearMarks, title: 'Xóa mọi đánh dấu Báo nhầm và ghi chú của job này' }, 'Chắc chắn xóa?') :
            h('button', { class: 'b sm danger', onclick: () => { state.confirmClear = true; render(); } }, 'Xóa đánh dấu')))];

    const max = Math.max(1, ...ov.byIssue.map((x) => x.total));
    const sum = ov.byIssue.reduce((s, x) => ({ total: s.total + x.total, errors: s.errors + x.errors, warnings: s.warnings + x.warnings, fp: s.fp + x.fp }),
                                  { total: 0, errors: 0, warnings: 0, fp: 0 });
    const issues = [
      h('h4', {}, 'Theo loại cờ'),
      ov.byIssue.length ? h('table', { class: 'tb' },
        h('tr', {}, h('th', {}, 'Loại'), h('th', {}, 'Lỗi'), h('th', {}, 'Cảnh báo'), h('th', {}, 'Báo nhầm'),
          h('th', { title: 'Số cờ báo nhầm / tổng số cờ của loại này' }, 'Tỉ lệ nhầm')),
        ov.byIssue.map((x) => h('tr', {},
          h('td', { title: helpOf(x.issue) }, nameOf(x.issue),
            h('div', { class: 'bar' }, sized('e', 'width', 100 * x.errors / max), sized('w', 'width', 100 * x.warnings / max))),
          h('td', {}, x.errors), h('td', {}, x.warnings), h('td', { class: x.fp ? 'f' : '' }, x.fp), h('td', { class: 'pct' }, L.fmtPct(x.fp / x.total)))),
        h('tr', { class: 'sum' }, h('td', {}, 'Tổng'), h('td', {}, sum.errors), h('td', {}, sum.warnings), h('td', { class: sum.fp ? 'f' : '' }, sum.fp),
          h('td', {}, L.fmtPct(sum.total ? sum.fp / sum.total : 0)))) :
        h('div', { class: 'muted' }, 'Không có cờ nào.')];

    const runs = ov.runs.slice(-8);
    const top = Math.max(1, ...runs.map((x) => x.flagged || 0));
    const delta = (x) => {                                       // so voi lan chay ngay truoc trong nhat ky (khong co thi '–')
      const prev = ov.runs[x.run - 2];
      if (!prev || !Number.isFinite(prev.flagged) || !Number.isFinite(x.flagged)) return h('td', { class: 'dim' }, '–');
      const d = x.flagged - prev.flagged;
      return h('td', { class: d < 0 ? 'down' : d > 0 ? 'up' : 'dim' }, d > 0 ? '+' + d : d < 0 ? '−' + (-d) : '0');
    };
    const hhmm = (t) => new Date(t).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
    const history = [
      h('h4', {}, 'Lịch sử chạy QC'),
      runs.length ? [
        h('div', { class: 'spark', title: 'Số mục có cờ sau mỗi lần chạy (tối đa 8 lần gần nhất)' },
          runs.map((x) => sized('', 'height', 100 * (x.flagged || 0) / top, `Lần ${x.run}: ${x.flagged} mục`))),
        h('table', { class: 'tb' },
          h('tr', {}, h('th', {}, 'Lần'), h('th', {}, 'Lúc'), h('th', {}, 'Mục có cờ'), h('th', { title: 'So với lần chạy ngay trước' }, '± lần trước'), h('th', {}, 'Thời gian')),
          runs.slice().reverse().map((x) => h('tr', {}, h('td', {}, x.run), h('td', {}, hhmm(x.t)), h('td', {}, x.flagged), delta(x),
            h('td', {}, Number.isFinite(x.seconds) ? L.fmtSeconds(x.seconds) : '–'))))] :
        h('div', { class: 'muted' }, 'Nhật ký của trình duyệt này chưa có lần chạy nào (kết quả đang xem được khôi phục từ lần trước).'),
      qt.runs ? h('div', { class: 'muted', style: 'margin-top:6px', title: 'Gồm đọc nhãn, nạp point cloud và tính; cộng dồn theo job trong trình duyệt này' },
        `Tổng thời gian QC: ${qt.runs} lần, ${L.fmtSeconds(qt.seconds)}`) : null];

    return h('div', { class: 'report' }, kpiRow(ov), lead, issues, history);
  }

  function render() {
    if (!host) return;
    host.style.display = state.job ? '' : 'none';
    const r = state.last && state.last.result;
    const ov = r ? L.overview(r, state.verdicts, state.events) : null;
    // huy hieu tren nut QC: so loi con phai xu ly; het loi thi so canh bao (mau vang)
    els.fab.className = 'fab' + (state.open ? ' on' : '');
    els.fab.setAttribute('aria-expanded', String(state.open));
    put(els.fab, 'QC', !state.open && ov ? (ov.todo ? h('span', { class: 'n' }, ov.todo) : ov.warnings ? h('span', { class: 'n w' }, ov.warnings) : null) : null);
    els.fab.title = (state.open ? 'Đóng panel Cuboid QC' : 'Mở panel Cuboid QC') + (ov ? ` (${ov.todo} lỗi cần sửa, ${ov.warnings} cảnh báo)` : '') + '. Kéo để di chuyển nút.';
    els.panel.style.display = state.open ? '' : 'none';
    if (!state.open) return;
    const hadFocus = host.shadowRoot.activeElement;          // ve lai thay toan bo DOM: giu ban phim trong panel (phim J / K)

    const tab = (id, text, badge, tip) => h('button', { class: 'tab' + (state.tab === id ? ' on' : ''), role: 'tab', 'aria-selected': String(state.tab === id),
                                                       title: tip, onclick: () => setTab(id) }, text, badge ? h('span', { class: 'bd num' }, badge) : null);
    const header = h('div', { class: 'hd', title: 'Kéo để di chuyển, nhấp đúp để về vị trí mặc định',
                              onmousedown: (e) => { if (!e.target.closest('button')) startDrag(e, 'move'); },
                              ondblclick: (e) => { if (!e.target.closest('button')) resetLayout(); } },
      h('span', { class: 'ttl' }, 'Cuboid QC'),
      state.job ? h('span', { class: 'job num' }, `job ${state.job.jobId}`) : null,
      h('span', { class: 'tabs', role: 'tablist' },
        tab('results', 'Kết quả', null, 'Danh sách cờ của job'),
        tab('report', 'Báo cáo', ov && ov.fp, 'Thống kê theo loại cờ, lịch sử chạy, log gửi lead'),
        tab('rules', 'Luật', null, 'Các luật và ngưỡng server đang áp dụng')),
      h('button', { class: 'icon', onclick: toggle, title: 'Đóng (bấm nút QC để mở lại)', 'aria-label': 'Đóng' }, '×'));

    const keepFocus = () => { if (hadFocus && !hadFocus.isConnected) els.panel.focus({ preventScroll: true }); };
    if (state.tab === 'rules') {
      els.panel.className = 'panel tall';
      applyLayout();
      const old = els.panel.querySelector('.rules');
      const y = old ? old.scrollTop : 0;                         // bat / tat mot kiem tra khong duoc nhay ve dau trang
      put(els.panel, header, rulesView(), els.rz);
      const now = els.panel.querySelector('.rules');
      if (now) now.scrollTop = y;
      return keepFocus();
    }
    if (state.tab === 'report') {
      els.panel.className = 'panel tall';
      applyLayout();
      const old = els.panel.querySelector('.report');
      const y = old ? old.scrollTop : 0;
      put(els.panel, header, reportView(r, ov), els.rz);
      const now = els.panel.querySelector('.report');
      if (now) now.scrollTop = y;
      return keepFocus();
    }

    const items = r ? L.filterItems(r.items, state.filter) : [];
    const counts = issueCounts();
    const warns = r ? r.warnings : [];

    // ---- hang chay QC: nut chinh + mot dong trang thai (tien do, thong bao, hoac tom tat ket qua)
    const prevRun = ov && ov.runs.length > 1 ? ov.runs[ov.runs.length - 2] : null;
    const summary = r ? [h('b', { class: 'num' }, r.summary.cuboids), ' box · ', h('b', { class: 'num' }, r.items.length), ' mục có cờ',
      prevRun ? ` (lần trước ${prevRun.flagged})` : '', state.last.seconds ? ' · ' + L.fmtSeconds(state.last.seconds) : '',
      r.rules_modified ? ' · luật đã chỉnh' : '', state.last.restoredAt ? ' · kết quả cũ' : ''] :
      'Lưu (Ctrl+S) trước khi chạy: tool đọc nhãn đã lưu trên CVAT.';
    const msgTip = state.msg.startsWith('Đã chọn') ? state.msg + '. Camera chưa căn giữa thì nhấp đúp vào box trong CVAT.' : state.msg;
    const runRow = h('div', { class: 'runrow' },
      h('button', { class: 'b primary', disabled: state.busy, onclick: run, title: 'Đọc nhãn đã lưu và point cloud của job rồi chạy kiểm tra. Chỉ đọc, không ghi vào CVAT.' },
        state.busy ? h('span', { class: 'spin' }) : null, state.busy ? 'Đang chạy…' : (r ? 'Chạy lại QC' : 'Chạy QC')),
      r ? h('button', { class: 'b ghost', onclick: () => setTab('report'), title: 'Tab Báo cáo: ghi chú, lưu log CSV / JSON gửi lead' },
        'Gửi lead', ov.fp ? h('span', { class: 'bd num' }, ov.fp) : null) : null,
      h('span', { class: 'sp' }),
      warns.length ? h('button', { class: 'lnk', 'aria-expanded': String(state.showWarn), onclick: () => { state.showWarn = !state.showWarn; render(); } },
        `${warns.length} lưu ý`) : null);
    const metaRow = h('div', { class: 'meta', role: 'status', title: msgTip || (r ? `Bộ luật ${presetName(r.preset)}, mã ${r.rules_id}${r.rules_modified ? ' (đã chỉnh)' : ''}` +
                                                           (state.last.restoredAt ? '. Kết quả lưu từ lần trước, bấm "Chạy lại QC" để cập nhật.' : '') : '') },
        state.busy ? h('span', { class: 'spin' }) : null, state.msg || summary);

    const hint = state.err ? fixHint(state.err) : '';
    const errBox = state.err ? h('div', { class: 'banner err', role: 'alert' }, h('div', {}, state.err),
      hint ? h('div', { class: 'hx' }, hint) : null,
      hint ? h('div', { class: 'acts2', style: 'margin-top:4px' }, h('button', { class: 'b sm', onclick: openOptions }, 'Mở Tùy chọn')) : null) : null;
    const warnPop = r && state.showWarn && warns.length ? h('div', { class: 'warnpop' }, warns.map((w) => h('div', {}, '• ' + w))) : null;
    const stale = !!(r && r.rules_id && state.rules && state.rules.rules_id !== r.rules_id);
    const staleBox = stale ? h('div', { class: 'banner info' }, h('span', { class: 'bt' }, 'Luật đã đổi sau lần chạy này.'),
      h('button', { class: 'b sm', onclick: run, disabled: state.busy }, 'Chạy lại')) : null;

    // ---- viec tiep theo: nguoi dung khong phai tu doan sau khi quet xong
    const next = r ? L.nextStep(r.items, state.verdicts) : null;
    const stepBar = next ? h('div', { class: 'banner ' + (next.step === 1 ? 'todo' : 'done'), title: [
      '1. Bấm từng lỗi để tới box. Lỗi thật: sửa trong CVAT. Cờ sai: bấm Báo nhầm và ghi lý do.',
      '   Sửa xong Ctrl+S rồi Chạy lại QC cho đến khi hết lỗi.',
      '2. Soát bằng mắt box còn thiếu (tool không bắt được).',
      'Có báo nhầm hoặc ghi chú: tab Báo cáo > Lưu log, gửi file kèm.',
      'Nộp: Menu > Change job state > Completed, rồi giao job sang stage Validation.',
      `Cảnh báo (${next.warnings}) không bắt buộc xử lý.`].join(NL) },
      h('span', { class: 'bt' }, next.step === 1 ?
        [h('b', {}, 'Bước 1 · '), `Sửa ${next.todo} lỗi hoặc Báo nhầm, Ctrl+S, rồi Chạy lại QC`] :
        [h('b', {}, 'Bước 2 · '), 'Hết lỗi phải sửa. Soát box thiếu bằng mắt rồi nộp'])) : null;

    // ---- loc theo loai co: chip co so dem (loai co loi len truoc)
    const errOf = new Map(ov ? ov.byIssue.map((x) => [x.issue, x.errors]) : []);
    const chipList = Object.keys(counts).sort((a, b) => (errOf.get(b) || 0) - (errOf.get(a) || 0) || counts[b] - counts[a] || a.localeCompare(b));
    // loc theo muc do: bam o so lieu Loi / Canh bao o tren (khong lap lai o day)
    const chips = r && r.items.length && chipList.length ? h('div', { class: 'chips', role: 'toolbar', 'aria-label': 'Lọc theo loại cờ' },
      chipList.map((i) => h('button', { class: 'chip' + (state.filter.issue === i ? ' on' : ''), 'aria-pressed': String(state.filter.issue === i), title: helpOf(i),
                                        onclick: () => { state.filter.issue = state.filter.issue === i ? '' : i; render(); } },
        h('span', { class: 'dot' + (errOf.get(i) ? ' e' : '') }), nameOf(i), h('b', {}, counts[i])))) : null;
    const clearFilter = () => { state.filter = { severity: '', issue: '' }; render(); };
    const filt = r && (state.filter.severity || state.filter.issue) ? h('div', { class: 'filt' },
      h('span', { class: 'grow' }, 'Đang lọc: ', h('b', {}, [SEV_NAME[state.filter.severity], state.filter.issue && nameOf(state.filter.issue)].filter(Boolean).join(' · ')),
        ` · ${items.length}/${r.items.length} mục`),
      h('button', { class: 'b sm ghost', onclick: clearFilter }, 'Bỏ lọc')) : null;

    // ---- thanh dieu huong: truoc / sau, kieu nhom
    const seg = (mode, text, tip) => h('button', { class: 'segb' + (state.groupBy === mode ? ' on' : ''), title: tip, 'aria-pressed': String(state.groupBy === mode),
      onclick: () => { state.groupBy = mode; render(); } }, text);
    const at = r && state.active ? activeIndex(items) : -1;
    const tools = r && r.items.length ? h('div', { class: 'tools' },
      h('button', { class: 'b sm', title: 'Mục trước (phím K)', 'aria-label': 'Mục trước', onclick: () => step(-1) }, '‹', h('span', { class: 'wide' }, 'Trước')),
      h('span', { class: 'pos' }, at < 0 ? `${items.length} mục` : [h('b', {}, at + 1), ` / ${items.length}`]),
      h('button', { class: 'b sm', title: 'Mục sau (phím J)', 'aria-label': 'Mục sau', onclick: () => step(1) }, h('span', { class: 'wide' }, 'Sau'), '›'),
      h('span', { class: 'sp' }),
      h('span', { class: 'seg', role: 'group', 'aria-label': 'Nhóm theo' },
        seg('object', 'Đối tượng', 'Gom theo đối tượng (nên dùng: sửa từng đối tượng một)'), seg('frame', 'Frame', 'Gom theo frame'))) : null;

    // ---- danh sach
    ensureUiIds();
    const groups = r ? currentGroups(items) : [];
    // lan dau co ket qua: mo san vai nhom dau. Doi ID CVAT tai xong (khoa nhom doi tu track sang ID), neu khong nhom vua mo se dong lai
    if (r && state.autoExpand && groups.length && (state.uiIds || !state.uiIdsLoading)) {
      groups.slice(0, groups.length <= 3 ? groups.length : 1).forEach((g) => state.expanded.add(g.key));
      state.autoExpand = false;
    }
    const isFp = (it, n) => { const i = L.noteIssue(n); return !!i && state.verdicts[L.verdictKey(it.token, i)] === 'fp'; };
    const flagsOf = (its) => its.reduce((n, it) => n + new Set(it.notes.map(L.noteIssue).filter(Boolean)).size, 0);
    const fpOf = (its) => its.reduce((n, it) => n + new Set(it.notes.filter((nt) => isFp(it, nt)).map(L.noteIssue)).size, 0);
    const idText = (it, cid) => (it.kind === 'missing' ? '+' : cid === null ? '#?' : '#' + cid);   // '+': chua co box, can them
    const itemRow = (it, showObject, hideTitle) => {
      const cid = L.uiIdOf(state.uiIds, it);
      // goi y sua chi can mot dong rieng khi co ghi chu khong tu noi duoc viec phai lam
      const explain = !!it.fix && !it.notes.every((n) => L.actionOf(n, state.uiIds));
      const done = flagsOf([it]) > 0 && fpOf([it]) === flagsOf([it]);
      return h('div', pressable(() => go(it), { class: 'it ' + it.severity + (state.active === it.token ? ' act' : '') + (done ? ' done' : ''),
                                                title: 'Bấm: nhảy tới frame và chọn đối tượng này trong danh sách bên phải của CVAT' }),
        h('span', { class: 'fr' + (showObject ? ' id' : '') }, showObject ? idText(it, cid) : 'Frame ' + it.frame),
        h('div', { class: 'grow' },
          hideTitle ? null : h('div', { class: 't', title: it.issues.map(helpOf).join(NL) },
            it.issues.map(nameOf).join(', '), h('span', { class: 'sub' }, showObject ? ` (${it.label})` : ''),
            it.issues.some(L.isExperimental) ? expTag() : null),
          it.notes.map((n) => {                                                       // moi co co ly do rieng va phan quyet rieng
            const issue = L.noteIssue(n);
            const key = issue ? L.verdictKey(it.token, issue) : null;
            const marked = !!key && state.verdicts[key] === 'fp';
            return h('div', {},
              h('div', { class: 'nrow' },
                h('div', { class: 'note' + (marked ? ' fpd' : ''), title: (issue ? helpOf(issue) + NL : '') + n }, L.actionOf(n, state.uiIds) || n),
                key ? h('button', { class: 'vb' + (marked ? ' on' : ''), 'aria-pressed': String(marked),
                  title: marked ? 'Đã báo nhầm. Bấm lại để bỏ đánh dấu' : 'Cờ này sai: box vốn đúng',
                  onclick: (e) => { e.stopPropagation(); setVerdict(key, marked ? null : 'fp', it); } }, 'Báo nhầm') : null),
              marked ? noteInput(key, 'Ghi chú cho lead (vì sao nhầm)') : null);
          }),
          explain ? h('div', { class: 'fix', title: it.fix.text }, it.fix.text) : null,
          it.kind === 'missing' && state.viewOpen === it.token ? bevBlock(it) : null));
    };
    const bevBlock = (it) => {
      const v = state.views[it.token];
      const stop = (e) => e.stopPropagation();                  // bam trong khung khong nhay lai frame
      if (!it.job) return h('div', { class: 'bev bevmsg', onclick: stop }, 'Kết quả này chưa có dữ liệu khung nhìn: bấm Chạy QC lại.');
      if (!v || v.status === 'loading') return h('div', { class: 'bev bevmsg', onclick: stop }, 'Đang tải điểm LiDAR quanh chỗ thiếu box…');
      if (v.status === 'err') return h('div', { class: 'bev bevmsg err', onclick: stop }, v.err);
      const cv = h('canvas', { 'aria-label': `Nhìn từ trên xuống quanh chỗ nghi thiếu box ${it.label}, frame ${it.frame}` });
      drawBev(cv, it, v.data);
      const shown = v.data.points.length / 3;
      return h('div', { class: 'bev', onclick: stop, onmousedown: stop },
        cv,
        h('div', { class: 'bevlg' },
          h('span', { class: 'c' }, h('b', {}, '┅'), ' box model đề xuất'),
          h('span', { class: 'a' }, h('b', {}, '□'), ' box đã gán'),
          h('span', { class: 'e' }, h('b', {}, '▲'), ' xe (mũi hướng lên)'),
          h('span', {}, `nhìn từ trên, ${2 * v.data.r}×${2 * v.data.r} m, `,
            shown < v.data.n ? `${shown}/${v.data.n} điểm` : `${v.data.n} điểm`)),
        addBlock(it));
    };
    const addBlock = (it) => {
      const a = state.adds['m' + it.group];
      const grp = L.missingGroup(r.items, it);
      const span = grp.length > 1 ? `frame ${grp[0].frame}–${grp[grp.length - 1].frame}, ${grp.length} keyframe` : `frame ${it.frame}`;
      const issueList = (issues) => h('ul', {}, issues.slice(0, 6).map((i) => h('li', {}, `Frame ${i.frame}: `, i.notes.map((n) => L.actionOf(n, state.uiIds) || n).join('; '))),
        issues.length > 6 ? h('li', {}, `… và ${issues.length - 6} mục khác`) : null);
      const cancel = h('button', { class: 'b sm ghost', onclick: () => { delete state.adds['m' + it.group]; render(); } }, 'Hủy');
      if (!a) {
        return h('div', { class: 'addbox' },
          h('button', { class: 'b sm', title: 'Dựng track từ box model đề xuất cho cả nhóm, chạy QC trên track đó, rồi mới hỏi có ghi không',
                        onclick: () => checkAdd(it) }, `Thêm box ${it.label} vào CVAT (${span})…`), expTag());
      }
      if (a.status === 'checking') return h('div', { class: 'addbox' }, 'Đang dựng track và chạy QC trên box đề xuất…');
      if (a.status === 'writing') return h('div', { class: 'addbox' }, 'Đang thêm track vào CVAT…');
      if (a.status === 'err') return h('div', { class: 'addbox' }, h('div', { class: 'err' }, a.err), h('div', { class: 'row' },
        h('button', { class: 'b sm', onclick: () => { delete state.adds['m' + it.group]; checkAdd(it); } }, 'Thử lại'), cancel));
      const errs = a.res.issues.filter((i) => i.severity === 'ERROR'), warns = a.res.issues.filter((i) => i.severity !== 'ERROR');
      const forced = (a.res.forced || []).length ? h('div', { class: 'd' }, `Đã xét cả ${a.res.forced.map(nameOf).join(', ')} (đang tắt trong thẻ Luật) vì box sắp được thêm vào job.`) : null;
      if (a.status === 'blocked') {
        return h('div', { class: 'addbox' }, h('div', { class: 'err' }, `Không thêm: box đề xuất có ${errs.length} lỗi khi chạy QC`), issueList(errs), forced,
          h('div', { class: 'row' }, cancel));
      }
      return h('div', { class: 'addbox' },
        h('div', { class: 'ok' }, `QC box đề xuất: không có lỗi${warns.length ? `, ${warns.length} cảnh báo` : ''}. Track ${a.res.label}, ${span}, kích thước giữ cố định.`),
        warns.length ? h('div', { class: 'warn' }, issueList(warns)) : null, forced,
        h('div', {}, 'Trang sẽ tải lại để CVAT hiện box mới: lưu job (Ctrl+S) trước, phần chưa lưu sẽ mất. Box do model đoán, kiểm và chỉnh lại sau khi thêm.'),
        h('div', { class: 'row' }, h('button', { class: 'b sm primary', onclick: () => confirmAdd(it) }, 'Đã lưu, thêm vào CVAT và tải lại'), cancel));
    };
    const groupHead = (g, common) => {
      const open = state.expanded.has(g.key);
      const nf = flagsOf(g.items), nfp = fpOf(g.items);
      const done = nf > 0 && nfp === nf;
      const flip = () => { if (open) state.expanded.delete(g.key); else state.expanded.add(g.key); render(); };
      const cur = g.items.some((it) => it.token === state.active);
      return h('div', pressable(flip, { class: 'gh ' + (done ? 'done' : g.errors ? 'e' : 'w') + (open ? ' open' : '') + (cur ? ' cur' : ''), 'aria-expanded': String(open),
                                        title: (open ? 'Thu gọn' : 'Mở rộng') + (done ? '. Mọi cờ của đối tượng này đã báo nhầm' : '') }),
        h('span', { class: 'chev' }, open ? '▾' : '▸'),
        h('span', { class: 'cid' + (g.cid === null ? ' na' : ''),
                    title: g.items[0].kind === 'missing' ? 'Chưa có box: cần thêm mới' : g.cid === null ? 'Chưa rõ ID trong CVAT' : 'Đối tượng ' + g.cid },
          idText(g.items[0], g.cid)),
        h('span', { class: 'gl' }, g.label, g.items[0].kind === 'missing' ? expTag() : null),
        h('span', { class: 'gi', title: common ? common.map(helpOf).join(NL) : null }, common ? common.map(nameOf).join(', ') : ''),
        h('span', { class: 'cc' },
          g.errors ? h('span', { class: 'pill e' }, g.errors + ' lỗi') : null,
          g.warnings ? h('span', { class: 'pill w' }, g.warnings + ' cảnh báo') : null,
          nfp ? h('span', { class: 'pill f', title: nfp + ' cờ đã báo nhầm' }, nfp + ' nhầm') : null));
    };
    const frameHead = (g) => h('div', pressable(() => jumpToFrame(g.frame), { class: 'fh', title: 'Nhảy tới frame này' }),
      `Frame ${g.frame}`, h('span', { class: 'c' }, `${g.items.length} mục`));
    const objectBlock = (g) => {
      const common = L.commonIssues(g.items);            // cung loai loi: ghi mot lan o dau nhom
      return [groupHead(g, common), state.expanded.has(g.key) ? g.items.map((it) => itemRow(it, false, !!common)) : null];
    };
    const list = h('div', { class: 'list' + (state.groupBy === 'frame' ? ' byframe' : '') + (state.busy && r ? ' busy' : ''), 'aria-busy': String(state.busy) },
      !r ? (state.busy ? h('div', { class: 'empty' }, h('div', { class: 'et' }, h('span', { class: 'spin' }), 'Đang đọc job và kiểm tra…'), 'Lần đầu phải nạp point cloud nên lâu hơn.') :
        h('div', { class: 'empty' }, h('div', { class: 'et' }, 'Chưa có kết quả QC cho job này'), 'Bấm Chạy QC. Tool chỉ đọc nhãn và point cloud; chỉ ghi vào CVAT khi bạn bấm Thêm box ở mục thiếu box.')) :
      !r.items.length ? h('div', { class: 'empty ok' }, h('div', { class: 'et' }, '✓ Không phát hiện lỗi'), 'Soát box thiếu bằng mắt (tool không bắt được) rồi nộp.') :
      !items.length ? h('div', { class: 'empty' }, 'Không có mục khớp bộ lọc.', h('br'), h('button', { class: 'b sm', onclick: clearFilter }, 'Bỏ lọc')) :
      state.groupBy === 'frame' ?
        groups.map((g) => [frameHead(g), ...g.items.map((it) => itemRow(it, true, false))]) :
        groups.map(objectBlock));

    // ---- chan panel: chi doc, phim tat
    const foot = r ? h('div', { class: 'foot' }, h('span', { class: 'tx', title: 'Số mục đang hiện (sau bộ lọc) / tổng số mục có cờ. Tool chỉ ghi vào CVAT khi bạn bấm Thêm box ở mục thiếu box' },
        h('b', { class: 'num' }, items.length === r.items.length ? r.items.length : `${items.length}/${r.items.length}`), ' mục · chỉ ghi khi bấm Thêm box'),
      r.items.length ? h('span', { title: 'Khi con trỏ đang ở trong panel' }, h('span', { class: 'kbd' }, 'J'), ' ', h('span', { class: 'kbd' }, 'K'), ' chuyển mục') : null) : null;

    els.panel.className = 'panel' + (r ? ' tall' : '');
    applyLayout();
    const oldList = els.panel.querySelector('.list');
    const scrolled = oldList ? oldList.scrollTop : 0;
    put(els.panel, header, runRow, metaRow, errBox, stepBar, warnPop, staleBox, ov ? kpiRow(ov) : null, chips, tools, filt, list, foot, els.rz);
    list.scrollTop = scrolled;
    if (state.scrollToActive) {                                   // sau khi bam Truoc/Sau: dua muc dang chon vao tam nhin
      state.scrollToActive = false;
      const act = els.panel.querySelector('.it.act');
      if (act) act.scrollIntoView({ block: 'nearest' });
    }
    keepFocus();
  }

  // ---------------------------------------------------------------- hanh dong
  function setMsg(msg, err) {
    state.msg = msg || '';
    state.err = err || '';
    render();
  }

  const qcTimeKey = () => `cuboidQc:qctime:${state.job.origin}:${state.job.jobId}`;

  /** Cong don thoi gian cho QC cua job nay (so lan chay, tong giay): de do chi phi thoi gian cua buoc QC. */
  function addQcTime(seconds) {
    let t = { runs: 0, seconds: 0 };
    try { t = JSON.parse(localStorage.getItem(qcTimeKey()) || 'null') || t; } catch (e) { /* bo qua */ }
    t = { runs: (t.runs || 0) + 1, seconds: (t.seconds || 0) + seconds };
    try { localStorage.setItem(qcTimeKey(), JSON.stringify(t)); } catch (e) { /* day bo nho: bo qua */ }
    return t;
  }

  const loadQcTime = () => {
    try { return JSON.parse(localStorage.getItem(qcTimeKey()) || 'null') || { runs: 0, seconds: 0 }; } catch (e) { return { runs: 0, seconds: 0 }; }
  };

  async function run() {
    if (state.busy || !state.job) return;
    state.busy = true;
    setMsg('Bắt đầu...');
    const t0 = performance.now();
    try {
      const out = await L.runQc({ cvat: makeCvat(state.job.origin), server }, {
        jobId: state.job.jobId, origin: state.job.origin, onProgress: (m) => setMsg(m) });
      const prevItems = state.last && state.last.result ? state.last.result.items : null;
      state.last = out;
      out.seconds = (performance.now() - t0) / 1000;            // tu luc bam toi luc co ket qua: doc nhan + point cloud + tinh
      addQcTime(out.seconds);
      state.expanded = new Set();
      state.autoExpand = true;
      state.views = {};                                         // point cloud / box da doi: tai lai khung nhin khi mo
      state.adds = {};
      // ID hien trong danh sach doi tuong cua CVAT: tinh theo vi tri luc MO TRANG roi giu nguyen (CVAT khong danh so lai sau khi xoa box)
      const fresh = L.uiIdMap(out.annotations);
      if (!state.uiBase) state.uiBase = fresh;
      state.uiIds = L.mergeUiIds(state.uiBase, fresh);
      const res = out.result, runNo = state.events.filter((x) => x.e === 'run').length + 1;
      logEvent({ e: 'run', n: res.summary.flagged, s: Math.round(out.seconds * 10) / 10, d: `boxes=${res.summary.cuboids};run=${runNo}` });
      for (const [issue, n] of Object.entries(res.summary.by_issue || {})) logEvent({ e: 'flag', issue, n, d: `run=${runNo}` });
      if (prevItems) for (const [issue, n] of Object.entries(L.resolvedByIssue(prevItems, res.items))) logEvent({ e: 'resolved', issue, n, d: `run=${runNo}` });
      state.busy = false;
      saveLast();
      setMsg(out.uploaded ? `Đã nạp ${out.uploaded} frame point cloud lần đầu.` : '');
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
    // con tro dang o trong panel (bam Truoc / Sau, phim J / K) thi tra lai panel sau khi o frame cua CVAT lay focus;
    // bam chuot vao muc thi khong lay focus, phim tat CVAT (Delete...) van dung nhu truoc
    const inPanel = !!(host && host.shadowRoot.activeElement);
    try { return await goTo(item); } finally { if (inPanel && els.panel) els.panel.focus({ preventScroll: true }); }
  }

  async function goTo(item) {
    if (await syncDeleted() && !state.last.result.items.some((x) => x.token === item.token)) {
      setMsg('Box này đã bị xóa khỏi job, mục đã được bỏ.');
      return;
    }
    logEvent({ e: 'go', issue: item.issues[0], label: item.label, frame: item.frame, obj: L.uiIdOf(state.uiIds, item) });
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
    if (item.kind === 'missing') {                           // chua co doi tuong de chon: hien khung nhin quanh cho can them box
      setMsg(`Frame ${item.frame}: nghi thiếu box ${item.label} ở (${item.pos[0]}; ${item.pos[1]}), cách xe ${item.dist} m`);
      return openView(item);
    }
    const cid = L.uiIdOf(state.uiIds, item);
    if (cid !== null && await activateInSidebar(cid)) {
      setMsg(`Đã chọn đối tượng ${cid}, frame ${item.frame}`);
    }
  }

  const VIEW_R = 12;                                         // khung nhin box thieu: o vuong 24 x 24 m
  const VIEW_PX = 280;

  /** Mo khung nhin tu tren xuong cua muc thieu box: lay diem LiDAR quanh cho do tu server QC (chi doc). */
  async function openView(item) {
    state.viewOpen = item.token;
    const v = state.views[item.token];
    if (!item.job || (v && v.status !== 'err')) { render(); return; }
    state.views[item.token] = { status: 'loading' };
    render();
    let out;
    try {
      const r = await server.call('GET', L.viewPath(item, VIEW_R));
      out = r.status === 200 ? { status: 'ok', data: r.json } : { status: 'err', err: (r.json && r.json.error) || `Server QC: HTTP ${r.status}` };
    } catch (e) { out = { status: 'err', err: e.message }; }
    if (state.views[item.token] && state.views[item.token].status === 'loading') state.views[item.token] = out;   // chua bi Chay QC moi xoa
    render();
  }

  /** Nut "Them box vao CVAT": server dung track cho ca nhom va chay QC tren track do; chua ghi gi. */
  async function checkAdd(item) {
    const key = 'm' + item.group;
    state.adds[key] = { status: 'checking' };
    render();
    let out;
    try {
      const res = await L.proposeTrack({ cvat: makeCvat(state.job.origin), server },
        { jobId: state.job.jobId, items: L.missingGroup(state.last.result.items, item), onProgress: (m) => setMsg(m) });
      out = { status: res.ok ? 'ready' : 'blocked', res };
    } catch (e) { out = { status: 'err', err: e.message }; }
    if (state.adds[key] && state.adds[key].status === 'checking') state.adds[key] = out;
    render();
  }

  /** Nguoi dung da xac nhan: ghi track vao job roi tai lai trang (CVAT chi hien box ghi tu ngoai sau khi tai lai). */
  async function confirmAdd(item) {
    const key = 'm' + item.group, a = state.adds[key];
    if (!a || a.status !== 'ready') return;
    state.adds[key] = { ...a, status: 'writing' };
    render();
    try {
      await L.writeTrack(makeCvat(state.job.origin), state.job.jobId, a.res.track);
      logEvent({ e: 'add', issue: 'MISSING_BOX', label: a.res.label, frame: item.frame, d: `keyframes=${a.res.track.shapes.length}` });
      saveLast();
      location.reload();
    } catch (e) {
      state.adds[key] = { ...a, status: 'err', err: e.message };
      render();
    }
  }

  /** Ve khung nhin: diem LiDAR (mau theo do cao so voi mat dat uoc luong), box da gan (xam), box de xuat (net dut), xe. */
  function drawBev(canvas, item, d) {
    const S = VIEW_PX, dpr = window.devicePixelRatio || 1;
    canvas.width = S * dpr;
    canvas.height = S * dpr;
    canvas.style.width = canvas.style.height = S + 'px';
    const g = canvas.getContext('2d');
    if (!g) return;
    g.scale(dpr, dpr);
    g.fillStyle = '#0b0e13';
    g.fillRect(0, 0, S, S);
    const m = L.bevMap(d.x, d.y, d.r, S);
    const P = d.points;
    const zs = [];
    for (let i = 2; i < P.length; i += 3) zs.push(P[i]);
    zs.sort((a, b) => a - b);
    const ground = zs.length ? zs[Math.floor(zs.length * 0.05)] : 0;          // mat dat ~ phan vi 5% do cao trong khung
    for (let i = 0; i < P.length; i += 3) {
      const hgt = P[i + 2] - ground;
      const [u, v] = m.px(P[i], P[i + 1]);
      if (hgt < 0.25) g.fillStyle = 'rgba(120,128,145,0.45)';                // sat dat: mo
      else { const t = Math.min(1, (hgt - 0.25) / 2); g.fillStyle = `rgb(${Math.round(80 + 175 * t)},${Math.round(200 - 40 * t)},${Math.round(230 - 170 * t)})`; }
      g.fillRect(u - 0.8, v - 0.8, 1.6, 1.6);
    }
    const outline = (x, y, l, w, yaw, color, dash, width) => {
      const c = L.boxCorners(x, y, l, w, yaw).map(([a, b]) => m.px(a, b));
      g.strokeStyle = color;
      g.lineWidth = width;
      g.setLineDash(dash);
      g.beginPath();
      c.forEach(([u, v], k) => (k ? g.lineTo(u, v) : g.moveTo(u, v)));
      g.closePath();
      g.stroke();
      const [cu, cv] = m.px(x, y), fu = (c[0][0] + c[1][0]) / 2, fv = (c[0][1] + c[1][1]) / 2;   // vach tu tam toi mui
      g.setLineDash([]);
      g.beginPath(); g.moveTo(cu, cv); g.lineTo(fu, fv); g.stroke();
    };
    for (const [x, y, l, w, yaw] of item.near || []) outline(x, y, l, w, yaw, '#b8c0cf', [], 1.2);
    const [bx, by, , bl, bw, , byaw] = item.box;
    outline(bx, by, bl, bw, byaw, '#4c9aff', [5, 3], 2);
    const [eu, ev] = m.px(0, 0);                                                // xe thu: tam giac mui huong len (x ve truoc)
    if (eu >= 0 && eu <= S && ev >= 0 && ev <= S) {
      g.fillStyle = '#3dbd84';
      g.beginPath(); g.moveTo(eu, ev - 7); g.lineTo(eu - 5, ev + 5); g.lineTo(eu + 5, ev + 5); g.closePath(); g.fill();
    }
    const bar = 5 * m.scale;                                                    // thuoc 5 m
    g.strokeStyle = '#e7eaf0'; g.lineWidth = 2; g.setLineDash([]);
    g.beginPath(); g.moveTo(10, S - 12); g.lineTo(10 + bar, S - 12); g.stroke();
    g.fillStyle = '#e7eaf0'; g.font = '11px "Segoe UI", sans-serif';
    g.fillText('5 m', 14 + bar, S - 8);
  }

  /** Du phong khi khong dat duoc o frame: mo bang lien ket (tai lai trang; ket qua QC duoc khoi phuc tu sessionStorage). */
  function openObject(item) {
    saveLast();
    location.href = L.objectUrl(state.job.origin, state.job.taskId, state.job.jobId, item);
  }

  /** ID CVAT cua tung doi tuong: tinh tu annotation hien tai tren server (cung trang thai giao dien da tai). */
  /**
   * Bo cac muc cua box da bi xoa tren CVAT (chi thay duoc thay doi DA LUU, Ctrl+S). Chi doc. Tra so muc da bo.
   */
  async function syncDeleted() {
    const r = state.last && state.last.result;
    if (!r || !r.items.length || !state.job || state.busy) return 0;
    let ann;
    try { ann = await makeCvat(state.job.origin).getJson(`/api/jobs/${state.job.jobId}/annotations`); } catch (e) { return 0; }
    if (!state.last || state.last.result !== r) return 0;               // chay lai trong luc cho
    const { kept, removed } = L.pruneItems(r.items, ann);
    if (!removed.length) return 0;
    const count = (items, f) => items.reduce((m, it) => { for (const k of f(it)) m[k] = (m[k] || 0) + 1; return m; }, {});
    r.items = kept;
    r.summary = { ...r.summary, flagged: kept.length, by_issue: count(kept, (it) => it.issues), by_severity: count(kept, (it) => [it.severity]) };
    for (const [issue, n] of Object.entries(count(removed, (it) => it.issues))) logEvent({ e: 'prune', issue, n });
    saveLast();
    setMsg(`Đã bỏ ${removed.length} mục: box không còn trên CVAT.`);
    render();
    return removed.length;
  }

  function ensureUiIds() {
    if (state.uiBase && !state.uiIds) state.uiIds = state.uiBase;
    if (state.uiIds || state.uiIdsLoading || !state.job || !state.last) return;
    state.uiIdsLoading = true;
    makeCvat(state.job.origin).getJson(`/api/jobs/${state.job.jobId}/annotations`)
      .then((ann) => { state.uiBase = state.uiBase || L.uiIdMap(ann); state.uiIds = state.uiBase; })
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
      state.last = null; state.msg = ''; state.err = ''; state.active = null; state.uiIds = null; state.uiBase = null;
      state.events = job ? loadEvents() : [];
      if (job) loadUiBase();
      state.verdicts = job ? loadVerdicts() : {}; state.leadNotes = job ? loadLeadNotes() : {}; state.confirmClear = false;
      if (state.tab === 'report') state.tab = 'results';
      if (job) restoreLast();
    }
    if (!host) build();
    if (changed || !els.panel.childElementCount) render();
    else if (host) host.style.display = job ? '' : 'none';
  }

  /** Chot ID doi tuong ngay luc mo trang: sau khi xoa box CVAT khong danh so lai, nen khong tinh lai theo vi tri duoc. */
  function loadUiBase() {
    const jobId = state.job.jobId;
    makeCvat(state.job.origin).getJson(`/api/jobs/${jobId}/annotations`)
      .then((ann) => {
        if (!state.job || state.job.jobId !== jobId || state.uiBase) return;
        state.uiBase = L.uiIdMap(ann);
        if (!state.uiIds) { state.uiIds = state.uiBase; render(); }
      })
      .catch(() => { /* ensureUiIds thu lai khi co ket qua */ });
  }

  function init() {
    sync();
    setInterval(sync, 1000);
    setInterval(() => { if (state.open && !document.hidden) syncDeleted(); }, 8000);
  }

  window.__cuboidQc = { state, run, toggle, render };      // de kiem thu / go loi
  init();
})();
