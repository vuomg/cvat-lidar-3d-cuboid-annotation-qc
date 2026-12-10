"""Ban HTML tu chua cho demo quet so voi GT (scan_vs_gt): trinh phat theo frame nhu video, bang tong hop, anh tung loi chen.

Mo bang trinh duyet, khong can mang. Du lieu sinh boi scan_vs_gt.scan_scene(..., views=True)."""
import base64
import html
import json
import math
from collections import Counter

import numpy as np

from cuboidqc.cvat import adapter as ca
from cuboidqc.evaluation import scan_vs_gt as sv

# ------------------------------------------------------------------ anh nhin tu tren xuong cho tung loi chen
VIEW_PX = 260          # canh anh SVG (px)
MAX_PTS = 1500         # so diem LiDAR toi da ve moi anh (lay deu)


def _box2d(points):
    """Cuboid CVAT -> (cx, cy, l, w, yaw, h, cz) theo quy uoc adapter (dung CONVENTION hien hanh)."""
    t, (w, l, h), yaw = ca.points_to_box(points)
    return t[0], t[1], l, w, yaw, h, t[2]


def _corners(b):
    cx, cy, l, w, yaw = b[:5]
    c, s = math.cos(yaw), math.sin(yaw)
    return [(cx + c * dx - s * dy, cy + s * dx + c * dy) for dx, dy in ((l / 2, w / 2), (l / 2, -w / 2), (-l / 2, -w / 2), (-l / 2, w / 2))]


def _count_in(P, b):
    cx, cy, l, w, yaw, h, cz = b
    c, s = math.cos(yaw), math.sin(yaw)
    dx, dy, dz = P[:, 0] - cx, P[:, 1] - cy, P[:, 2] - cz
    return int(((abs(dx * c + dy * s) <= l / 2) & (abs(-dx * s + dy * c) <= w / 2) & (abs(dz) <= h / 2)).sum())


def make_view(P, neutral, inj):
    """Du lieu ve cho mot loi chen: diem LiDAR quanh box (bo mat dat), box GT, box hien tai, box khac cung frame."""
    frame = inj["frame"]
    cur_pts = next((s["points"] for t in neutral["tracks"] if t["key"] == inj["track"]
                    for s in t["shapes"] if s["frame"] == frame and not s["outside"]), None)
    if cur_pts is None:
        return None
    cur = _box2d(cur_pts)
    gold = _box2d(inj["original_points"]) if inj.get("original_points") else None
    focus = [cur] + ([gold] if gold else [])
    mx = sum(b[0] for b in focus) / len(focus)
    my = sum(b[1] for b in focus) / len(focus)
    span = max(max(b[2], b[3]) for b in focus) + max(math.hypot(b[0] - mx, b[1] - my) for b in focus) * 2
    half = max(4.0, 0.75 * span + 2.5)
    bottom = cur[6] - cur[5] / 2
    sel = (abs(P[:, 0] - mx) <= half) & (abs(P[:, 1] - my) <= half) & (P[:, 2] > bottom + 0.25) & (P[:, 2] < bottom + 4.0)
    W = P[sel]
    step = max(1, len(W) // MAX_PTS)
    others = []
    for t in neutral["tracks"]:
        if t["key"] == inj["track"]:
            continue
        for s in t["shapes"]:
            if s["frame"] == frame and not s["outside"]:
                b = _box2d(s["points"])
                if abs(b[0] - mx) <= half + 3 and abs(b[1] - my) <= half + 3:
                    others.append((t["key"], t["label"], b))
    return {"cx": mx, "cy": my, "half": half, "pts": [(float(x), float(y)) for x, y in W[::step, :2]],
            "cur": cur, "gold": gold, "others": others,
            "n_cur": _count_in(P, cur), "n_gold": _count_in(P, gold) if gold else None,
            "dist": math.hypot(cur[0], cur[1])}


def _svg(v):
    k = VIEW_PX / (2 * v["half"])

    def xy(x, y):                         # ego: x truoc -> len tren, y trai -> sang trai
        return (VIEW_PX / 2 - (y - v["cy"]) * k, VIEW_PX / 2 - (x - v["cx"]) * k)

    def poly(b, cls, tip):
        pts = " ".join("%.1f,%.1f" % xy(*p) for p in _corners(b))
        cx, cy, l, _w, yaw = b[:5]
        a0 = xy(cx, cy)
        a1 = xy(cx + math.cos(yaw) * l * 0.5, cy + math.sin(yaw) * l * 0.5)
        return ('<g class="%s"><title>%s</title><polygon points="%s"/><line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/></g>'
                % (cls, html.escape(tip), pts, a0[0], a0[1], a1[0], a1[1]))

    def tip(name, b, n):
        return "%s: %.2f × %.2f m, hướng %d°, %s điểm LiDAR trong box" % (name, b[2], b[3], round(math.degrees(b[4])),
                                                                         "?" if n is None else n)

    d = "".join("M%.1f %.1fh0" % xy(x, y) for x, y in v["pts"])
    parts = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Ảnh nhìn từ trên xuống quanh box lỗi">' % (VIEW_PX, VIEW_PX),
             '<rect class="bg" width="%d" height="%d"/>' % (VIEW_PX, VIEW_PX),
             '<path class="pts" d="%s"/>' % d]
    parts += [poly(b, "oth", "Box khác (%s, track %s)" % (lab, key)) for key, lab, b in v["others"]]
    if v["gold"]:
        parts.append(poly(v["gold"], "gold", tip("GT (box đúng)", v["gold"], v["n_gold"])))
    parts.append(poly(v["cur"], "cur", tip("Box đang có lỗi", v["cur"], v["n_cur"])))
    m = 2.0 * k                          # thuoc 2 m
    parts.append('<g class="scale"><line x1="10" y1="%d" x2="%.1f" y2="%d"/><text x="10" y="%d">2 m</text></g>'
                 % (VIEW_PX - 10, 10 + m, VIEW_PX - 10, VIEW_PX - 15))
    parts.append('</svg>')
    return "".join(parts)


STATUS_CLS = {sv.CAUGHT: "good", sv.CAUGHT_PARTNER: "good", sv.OTHER: "warn", sv.MISSED: "bad"}
STATUS_TXT = {"good": "Bắt đúng", "warn": "Có cờ, khác loại", "bad": "Bỏ sót"}
STATUS_ICON = {"good": "✓", "warn": "!", "bad": "✕"}

CSS = """
.viz-root{color-scheme:light;--surface-0:#f6f6f4;--surface-1:#ffffff;--border:#e2e2de;--text-primary:#191919;--text-secondary:#666666;
--gold:#257de0;--cur:#f47230;--pts:#5f6b7a;--oth:#b9b9b4;--flag:#00b894;--good:#0aac23;--warn:#fbb315;--bad:#dc3c3d}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-0:#111111;--surface-1:#191919;
--border:#333333;--text-primary:#efefef;--text-secondary:#9c9c9c;--gold:#338ced;--cur:#e76624;--pts:#aab4c0;--oth:#555555;--flag:#00a888}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-0:#111111;--surface-1:#191919;--border:#333333;--text-primary:#efefef;
--text-secondary:#9c9c9c;--gold:#338ced;--cur:#e76624;--pts:#aab4c0;--oth:#555555;--flag:#00a888}
*{box-sizing:border-box}body{margin:0}
.viz-root{font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--surface-0);color:var(--text-primary);
padding:28px clamp(16px,4vw,48px);min-height:100vh}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:32px 0 10px}
.sub{color:var(--text-secondary);max-width:900px;margin:0 0 20px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}
.tile{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:14px 16px}
.tile .v{font-size:28px;font-weight:650;font-variant-numeric:tabular-nums}.tile .l{color:var(--text-secondary);font-size:13px}
table{border-collapse:collapse;background:var(--surface-1);border:1px solid var(--border);border-radius:10px;overflow:hidden;width:100%;max-width:1100px}
th,td{padding:7px 10px;border-bottom:1px solid var(--border);text-align:left;font-variant-numeric:tabular-nums}
th{font-size:12px;color:var(--text-secondary);font-weight:600}td.n{text-align:right}tr:last-child td{border-bottom:0}
.bar{display:flex;gap:2px;width:160px;height:10px}.bar span{border-radius:2px}
.b-good{background:var(--good)}.b-warn{background:var(--warn)}.b-bad{background:var(--bad)}
.st{display:inline-flex;align-items:center;gap:6px;font-weight:600;font-size:13px}
.st i{font-style:normal;display:inline-grid;place-items:center;width:18px;height:18px;border-radius:50%;color:#fff;font-size:11px}
.st.good i{background:var(--good)}.st.warn i{background:var(--warn);color:#191919}.st.bad i{background:var(--bad)}
.filters{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:4px 0 14px}
.filters button,.filters select{font:inherit;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--border);
border-radius:999px;padding:5px 12px;cursor:pointer}.filters button[aria-pressed="true"]{border-color:var(--text-primary);font-weight:600}
.legend{display:flex;flex-wrap:wrap;gap:16px;color:var(--text-secondary);font-size:13px;margin-bottom:10px}
.legend span{display:inline-flex;align-items:center;gap:6px}.sw{width:18px;height:0;border-top:2px solid}
.sw.gold{border-color:var(--gold)}.sw.cur{border-color:var(--cur);border-top-style:dashed}.sw.oth{border-color:var(--oth)}.sw.flag{border-color:var(--flag);border-top-width:8px;opacity:.6}
.dot{width:6px;height:6px;border-radius:50%;background:var(--pts)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:14px}
.card{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:10px}
.card h3{font-size:14px;margin:0 0 2px}.card .meta{color:var(--text-secondary);font-size:12px;margin-bottom:6px}
.card svg{width:100%;height:auto;display:block;border-radius:6px}
.card dl{display:grid;grid-template-columns:auto 1fr;gap:2px 10px;margin:8px 0 0;font-size:12.5px}.card dt{color:var(--text-secondary)}.card dd{margin:0}
svg .bg{fill:var(--surface-0)}svg .pts{stroke:var(--pts);stroke-width:2.2;stroke-linecap:round;opacity:.75}
svg polygon{fill:none;stroke-width:2}svg line{stroke-width:2}
svg .oth polygon,svg .oth line{stroke:var(--oth);stroke-width:1.5}
svg .gold polygon,svg .gold line{stroke:var(--gold)}
svg .cur polygon,svg .cur line{stroke:var(--cur);stroke-dasharray:5 3}
svg g:hover polygon{stroke-width:3.5}svg .scale line{stroke:var(--text-secondary)}svg .scale text{fill:var(--text-secondary);font-size:11px}
.note{color:var(--text-secondary);font-size:13px;max-width:900px}
code{font-size:12.5px}
"""

JS = """
const cards=[...document.querySelectorAll('.card')];let st='all',kd='all';
function apply(){let n=0;for(const c of cards){const ok=(st==='all'||c.dataset.st===st)&&(kd==='all'||c.dataset.kind===kd);c.hidden=!ok;n+=ok}
document.getElementById('shown').textContent=n+' / '+cards.length+' lỗi';}
document.querySelectorAll('[data-f]').forEach(b=>b.onclick=()=>{st=b.dataset.f;
document.querySelectorAll('[data-f]').forEach(x=>x.setAttribute('aria-pressed',x===b));apply();});
document.getElementById('kind').onchange=e=>{kd=e.target.value;apply();};apply();
"""


def render_html(results):
    """results: danh sach ket qua scan_scene(..., views=True) -> trang HTML (chuoi)."""
    E = html.escape
    kind_vi, topic_issues, caught, partner = sv.KIND_VI, sv.TOPIC_ISSUES, sv.CAUGHT, sv.CAUGHT_PARTNER
    players = [dict(s["player"], scene=s["scene"]) for s in results if s.get("player")]
    player_html = render_player(players) if players else ""
    extra_css = PLAYER_CSS
    rows = [dict(r, scene=s["scene"]) for s in results for r in s["rows"]]
    extra = [e for s in results for e in s["extra"]]
    topic = [r for r in rows if r["expect"] in topic_issues]
    th = sum(1 for r in topic if r["status"] in (caught, partner))
    hit = sum(1 for r in rows if r["status"] in (caught, partner))
    boxes = sum(s["boxes"] for s in results)
    secs = sum(s["seconds"] for s in results)
    preset = results[0]["preset"] if results else ""

    def stat(r):
        c = STATUS_CLS[r["status"]]
        return '<span class="st %s"><i aria-hidden="true">%s</i>%s</span>' % (c, STATUS_ICON[c], STATUS_TXT[c])

    def bar(g, w, b):
        tot = max(g + w + b, 1)
        return '<div class="bar" role="img" aria-label="%d bắt, %d khác loại, %d sót">%s</div>' % (g, w, b, "".join(
            '<span class="b-%s" style="flex:%d"></span>' % (c, n) for c, n in (("good", g), ("warn", w), ("bad", b)) if n)) if tot else ""

    L = ['<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
         '<title>Demo: tool QC quét so với đáp án (GT)</title><style>%s</style></head><body><div class="viz-root">' % (CSS + extra_css),
         '<h1>Demo: tool QC quét so với đáp án (GT)</h1>',
         '<p class="sub">%d cảnh nuScenes v1.0-mini của pilot, %d frame, %d box, đã chèn lỗi có đáp án. Tool chạy đúng đường phân tích '
         'của extension (server QC, bộ luật <code>%s</code>, point cloud thật), không cần CVAT. Sinh bởi '
         '<code>python -m cuboidqc.evaluation.scan_vs_gt</code>.</p>' % (len(results), sum(s["frames"] for s in results), boxes, E(preset)),
         '<div class="tiles">',
         '<div class="tile"><div class="v">%d/%d</div><div class="l">lỗi thuộc 4 kiểm tra của đề được bắt</div></div>' % (th, len(topic)),
         '<div class="tile"><div class="v">%d/%d</div><div class="l">tất cả lỗi chèn, kể cả box lệch vị trí</div></div>' % (hit, len(rows)),
         '<div class="tile"><div class="v">%d</div><div class="l">cờ trên %d box nuScenes gốc (%.0f%%, cận trên của báo nhầm)</div></div>'
         % (len(extra), boxes, 100.0 * len(extra) / max(boxes, 1)),
         '<div class="tile"><div class="v">%.1f s</div><div class="l">thời gian quét trung bình mỗi cảnh</div></div>' % (secs / max(len(results), 1)),
         '</div>', player_html,
         '<h2>Theo loại lỗi chèn</h2><table><thead><tr><th>Loại lỗi</th><th>Kiểm tra kỳ vọng</th><th class="n">Số lỗi</th>'
         '<th class="n">Bắt đúng</th><th class="n">Khác loại</th><th class="n">Bỏ sót</th><th>Tỷ lệ</th></tr></thead><tbody>']
    for kind, name in kind_vi.items():
        rk = [r for r in rows if r["kind"] == kind]
        if not rk:
            continue
        c = Counter(STATUS_CLS[r["status"]] for r in rk)
        L.append('<tr><td>%s</td><td><code>%s</code></td><td class="n">%d</td><td class="n">%d</td><td class="n">%d</td><td class="n">%d</td><td>%s</td></tr>'
                 % (E(name), E(rk[0]["expect"]), len(rk), c["good"], c["warn"], c["bad"], bar(c["good"], c["warn"], c["bad"])))
    L += ['</tbody></table>',
          '<p class="note">Box lệch vị trí kỳ vọng <code>BOX_OFFSET</code>; kiểm tra này tắt trong <code>n2_04c</code> (ngoài 4 kiểm tra '
          'của đề), nên tool không hứa bắt. Có cờ là nhờ kiểm tra khác. Người duyệt vẫn phải tự soát vị trí box.</p>',
          '<h2>Theo cảnh</h2><table><thead><tr><th>Cảnh</th><th class="n">Frame</th><th class="n">Track</th><th class="n">Box</th>'
          '<th class="n">Lỗi chèn</th><th class="n">Bắt đúng</th><th class="n">Bỏ sót</th>' +
          "".join('<th class="n">Cờ gốc %s</th>' % E(i) for i in topic_issues) + '<th class="n">Thời gian</th></tr></thead><tbody>']
    for s in results:
        c = Counter(STATUS_CLS[r["status"]] for r in s["rows"])
        ci = Counter(i for e in s["extra"] for i in e["issues"])
        L.append('<tr><td>%s</td><td class="n">%d</td><td class="n">%d</td><td class="n">%d</td><td class="n">%d</td><td class="n">%d</td><td class="n">%d</td>%s<td class="n">%.1f s</td></tr>'
                 % (E(s["scene"]), s["frames"], s["tracks"], s["boxes"], len(s["rows"]), c["good"], c["bad"],
                    "".join('<td class="n">%d</td>' % ci[i] for i in topic_issues), s["seconds"]))
    L += ['</tbody></table>',
          '<p class="note">"Cờ gốc" = cờ trên box nuScenes không bị chèn lỗi. Không phải tất cả là báo nhầm: nhãn gốc có thể sai thật '
          '(box ở xa chỉ còn vài điểm, đám đông đứng sát nhau). Người duyệt xem rồi bỏ qua nếu box đúng.</p>',
          '<h2>Từng lỗi chèn</h2>',
          '<div class="legend"><span><span class="sw gold"></span>GT (box đúng)</span><span><span class="sw cur"></span>Box đang có lỗi '
          '(đang nằm trong job)</span><span><span class="sw oth"></span>Box khác cùng frame</span><span><span class="dot"></span>Điểm LiDAR '
          '(đã bỏ mặt đất)</span><span>Gạch trong box = hướng đầu xe. Nhìn từ trên xuống, phía trước xe ego hướng lên trên.</span></div>',
          '<div class="filters"><button data-f="all" aria-pressed="true">Tất cả</button><button data-f="good" aria-pressed="false">✓ Bắt đúng</button>'
          '<button data-f="warn" aria-pressed="false">! Có cờ, khác loại</button><button data-f="bad" aria-pressed="false">✕ Bỏ sót</button>'
          '<select id="kind" aria-label="Loại lỗi"><option value="all">Mọi loại lỗi</option>' +
          "".join('<option value="%s">%s</option>' % (E(k), E(n)) for k, n in kind_vi.items() if any(r["kind"] == k for r in rows)) +
          '</select><span id="shown" class="note"></span></div><div class="grid">']
    for r in rows:
        v = r.get("view")
        c = STATUS_CLS[r["status"]]
        pts = ("%d (GT %d)" % (v["n_cur"], v["n_gold"]) if v and v["n_gold"] is not None else (str(v["n_cur"]) if v else "?"))
        L.append('<article class="card" data-st="%s" data-kind="%s"><h3>%s</h3><div class="meta">%s · track %s · frame %d · %s · cách xe %.0f m</div>%s'
                 '<dl><dt>Chèn</dt><dd>%s</dd><dt>Kỳ vọng</dt><dd><code>%s</code></dd><dt class="tool">Tool gắn cờ</dt><dd class="tool">%s</dd>'
                 '<dt>Điểm trong box</dt><dd>%s</dd><dt class="tool">Kết quả</dt><dd class="tool">%s%s</dd></dl></article>'
                 % (c, E(r["kind"]), E(kind_vi.get(r["kind"], r["kind"])), E(r["scene"]), E(r["track"]), r["frame"], E(r["label"]),
                    v["dist"] if v else 0, _svg(v) if v else "", E(r["note"]), E(r["expect"]),
                    E(", ".join(r["found"])) or "–", pts, stat(r),
                    " (cờ ở box gốc bị trùng)" if r["status"] == partner else ""))
    L += ['</div>',
          '<h2>Cách đọc và hạn chế</h2><ul class="note">',
          '<li><b>GT</b> = danh sách lỗi chèn (<code>injected.json</code> / <code>injected.key</code>) cùng box gốc nuScenes.</li>',
          '<li><b>Bắt đúng</b>: box lỗi có cờ đúng loại kỳ vọng. Với box trùng, cờ <code>OVERLAP</code> có thể nằm ở box gốc bị trùng; '
          'vẫn tính là bắt vì người duyệt được dẫn tới đúng chỗ.</li>',
          '<li>Chỉ đánh giá phát hiện: tool chỉ đọc, không sửa. Chất lượng sửa của người làm chấm riêng bằng <code>pilot_kit report</code> '
          '(IoU 3D so với gold).</li>',
          '<li>Lỗi chèn ở mức rõ (kích thước ×1,7–1,9, lật 180°, box ma không có điểm); lỗi nhẹ hơn khó bắt hơn '
          '(xem <code>docs/reports/eval_report.md</code>). Ngưỡng <code>LOW_FRAC</code> của <code>n2_04c</code> đã chỉnh trên chính các '
          'cảnh này, nên số bắt được có thể lạc quan so với dữ liệu mới.</li></ul>',
          '<script>%s</script></div></body></html>' % JS]
    return "\n".join(L)


# ------------------------------------------------------------------ trinh phat theo frame (kieu video)
PLAYER_RANGE = 45.0     # m quanh xe ego duoc ve
PLAYER_PTS = 3500       # so diem toi da moi frame (lay deu)


def _b(points):
    """[x, y, dai, rong, yaw, z tam, cao] (he ego, m / rad)."""
    t, (w, l, h), yaw = ca.points_to_box(points)
    return [round(t[0], 2), round(t[1], 2), round(l, 2), round(w, 2), round(yaw, 3), round(t[2], 2), round(h, 2)]


def player_scene(clouds, neutral, injected, result):
    """Du lieu cho trinh phat mot canh.

    clouds : point cloud tung frame (he ego); result: ket qua compare() (rows cung thu tu voi injected, flags, partners)
    Diem LiDAR: int16 don vi dm (x, y, z), bo mat dat, base64 -> nhe.
    """
    rows, flags, partners = result["rows"], result["flags"], result["partners"]
    labels = sorted({t["label"] for t in neutral["tracks"]})
    inj_at = {(i["track"], i["frame"]): (i, r) for i, r in zip(injected, rows)}
    frames = []
    for n, P in enumerate(clouds):
        sel = (np.abs(P[:, 0]) <= PLAYER_RANGE) & (np.abs(P[:, 1]) <= PLAYER_RANGE) & (P[:, 2] > 0.3) & (P[:, 2] < 4.0)
        W = P[sel]
        W = W[::max(1, len(W) // PLAYER_PTS), :3]
        pts = base64.b64encode(np.round(W * 10).astype("<i2").tobytes()).decode("ascii")
        boxes = []
        for t in neutral["tracks"]:
            for s in t["shapes"]:
                if s["frame"] != n or s["outside"]:
                    continue
                k = (t["key"], n)
                b = {"k": t["key"], "c": labels.index(t["label"]), "b": _b(s["points"])}
                if k in flags:
                    b["f"] = flags[k]
                if k in partners:
                    b["p"] = 1
                if k in inj_at:
                    i, r = inj_at[k]
                    b["e"] = {"kind": i["kind"], "note": i.get("note", ""), "expect": i["expect_issue"], "st": r["status"],
                              "g": _b(i["original_points"]) if i.get("original_points") else None}
                boxes.append(b)
        frames.append({"p": pts, "b": boxes})
    marks = sorted({(i["frame"], r["status"]) for i, r in zip(injected, rows)})
    return {"labels": labels, "frames": frames, "marks": marks}


PLAYER_CSS = """
.player{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:14px;max-width:1240px}
@media (max-width:900px){.player{grid-template-columns:1fr}}
.stage{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:10px}
.stage canvas{width:100%;aspect-ratio:1/1;display:block;border-radius:6px;background:var(--surface-0);cursor:grab}
.ctrl{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:8px}
.ctrl button,.ctrl select{font:inherit;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--border);border-radius:999px;padding:5px 12px;cursor:pointer}
.ctrl .fr{font-variant-numeric:tabular-nums;color:var(--text-secondary)}
.seek{position:relative;margin-top:8px}.seek input{width:100%}
.ticks{position:relative;height:12px}.ticks span{position:absolute;top:2px;width:4px;height:8px;border-radius:2px;transform:translateX(-2px);cursor:pointer}
.side{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:12px;font-size:13px;max-height:760px;overflow:auto}
.layers{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;border:0;padding:0;margin:0 0 8px;font-size:13px}
.layers legend{float:left;color:var(--text-secondary);margin-right:4px;padding:0}
.layers label{display:inline-flex;align-items:center;gap:6px;cursor:pointer;border:1px solid var(--border);border-radius:999px;padding:3px 10px}
.layers input{margin:0;accent-color:var(--text-primary)}
.hide-gold .card svg .gold,.hide-err .card svg .cur,.hide-oth .card svg .oth,.hide-tool .card .tool{display:none}
.side h4{margin:0 0 6px;font-size:13px}.side ul{list-style:none;padding:0;margin:0 0 12px}.side li{padding:5px 0;border-bottom:1px solid var(--border)}
.side li:last-child{border-bottom:0}.side .muted{color:var(--text-secondary)}
"""

PLAYER_JS = r"""
(()=>{
const D=JSON.parse(document.getElementById('player-data').textContent);
const cv=document.getElementById('cv'),ctx=cv.getContext('2d');
const sel=document.getElementById('p-scene'),seek=document.getElementById('p-seek'),btn=document.getElementById('p-play');
const fr=document.getElementById('p-fr'),side=document.getElementById('p-side'),ticks=document.getElementById('p-ticks'),spd=document.getElementById('p-speed');
const ST={'bat dung':['good','✓ Bắt đúng'],'bat qua box bi trung':['good','✓ Bắt (cờ ở box gốc)'],'co, khac loai':['warn','! Có cờ, khác loại'],'bo sot':['bad','✕ Bỏ sót']};
const KIND=JSON.parse(document.getElementById('kind-data').textContent);
let S=null,f=0,timer=null,zoom=1,pan=[0,0],drag=null,mode='2d';
const CAM0={az:Math.PI,el:0.55,dist:42,t:[10,0,1]};let cam={...CAM0,t:[...CAM0.t]};
const sub=(a,b)=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]],dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2],
 cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],norm=a=>{const n=Math.hypot(...a)||1;return [a[0]/n,a[1]/n,a[2]/n];};
const L={gold:true,err:true,tool:true,oth:true},root=document.querySelector('.viz-root');
function setLayer(n,on){L[n]=on;root.classList.toggle('hide-'+n,!on);const c=document.querySelector('[data-layer="'+n+'"]');if(c)c.checked=on;}
document.querySelectorAll('[data-layer]').forEach(c=>c.onchange=()=>{setLayer(c.dataset.layer,c.checked);draw();});
const css=n=>getComputedStyle(document.querySelector('.viz-root')).getPropertyValue(n).trim();
function pts(b64){const s=atob(b64),u=new Uint8Array(s.length);for(let i=0;i<s.length;i++)u[i]=s.charCodeAt(i);return new Int16Array(u.buffer);}
function load(i){S=D[i];S.cache=S.cache||{};seek.max=S.frames.length-1;f=Math.min(f,S.frames.length-1);
 ticks.innerHTML='';for(const [fi,st] of S.marks){const t=document.createElement('span');t.className='b-'+ST[st][0];
 t.style.left=(S.frames.length>1?fi/(S.frames.length-1)*100:0)+'%';t.title='frame '+fi+': '+ST[st][1];t.onclick=()=>jump(fi);ticks.appendChild(t);}
 draw();}
function go(i){f=Math.max(0,Math.min(S.frames.length-1,i));seek.value=f;draw();}
function jump(i){f=Math.max(0,Math.min(S.frames.length-1,i));seek.value=f;const b=S.frames[f].b.find(x=>x.e);   // dua camera toi box loi
 if(b){pan=[b.b[0],b.b[1]];zoom=3;cam.t=[b.b[0],b.b[1],b.b[5]];cam.dist=18;}draw();}
function corners(b){const [x,y,l,w,yaw]=b,c=Math.cos(yaw),s=Math.sin(yaw);return [[l/2,w/2],[l/2,-w/2],[-l/2,-w/2],[-l/2,w/2]].map(([a,d])=>[x+c*a-s*d,y+s*a+c*d]);}
function draw(){
 const dpr=window.devicePixelRatio||1,W=cv.clientWidth;cv.width=W*dpr;cv.height=W*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);
 const k=W/(2*45)*zoom;let P;
 if(mode==='2d') P=(x,y)=>[W/2-(y-pan[1])*k,W/2-(x-pan[0])*k];
 else{const ce=Math.cos(cam.el),C=[cam.t[0]+cam.dist*ce*Math.cos(cam.az),cam.t[1]+cam.dist*ce*Math.sin(cam.az),cam.t[2]+cam.dist*Math.sin(cam.el)];
  const fw=norm(sub(cam.t,C)),rt=norm(cross(fw,[0,0,1])),up=cross(rt,fw),fl=W/2/Math.tan(0.55);
  P=(x,y,z)=>{const d=[x-C[0],y-C[1],z-C[2]],zc=dot(d,fw);return zc<0.5?null:[W/2+fl*dot(d,rt)/zc,W/2-fl*dot(d,up)/zc];};}
 const seg=(p,q)=>{if(p&&q){ctx.moveTo(...p);ctx.lineTo(...q);}};
 ctx.fillStyle=css('--surface-0');ctx.fillRect(0,0,W,W);
 if(mode==='3d'){ctx.strokeStyle=css('--oth');ctx.globalAlpha=.35;ctx.lineWidth=1;ctx.beginPath();     // luoi mat dat 10 m
  for(let g=-40;g<=40;g+=10)for(let h=-40;h<40;h+=5){seg(P(g,h,0),P(g,h+5,0));seg(P(h,g,0),P(h+5,g,0));}ctx.stroke();ctx.globalAlpha=1;}
 const F=S.frames[f];const a=S.cache[f]||(S.cache[f]=pts(F.p));
 ctx.fillStyle=css('--pts');ctx.globalAlpha=.75;const ps=mode==='3d'?1.6:1.8;
 for(let i=0;i<a.length;i+=3){const q=P(a[i]/10,a[i+1]/10,a[i+2]/10);if(q)ctx.fillRect(q[0]-ps/2,q[1]-ps/2,ps,ps);}ctx.globalAlpha=1;
 // ve box: 2D = day box; 3D = khung 12 canh. Tra ve 4 dinh (mat tren / day) tren man hinh de to nen, gan nhan
 const poly=(b,col,dash,lw)=>{const xy=corners(b);ctx.setLineDash(dash);ctx.strokeStyle=col;ctx.lineWidth=lw;ctx.beginPath();let top;
  const hx=b[0]+Math.cos(b[4])*b[2]/2,hy=b[1]+Math.sin(b[4])*b[2]/2;
  if(mode==='2d'){top=xy.map(p=>P(...p));for(let i=0;i<4;i++)seg(top[i],top[(i+1)%4]);seg(P(b[0],b[1]),P(hx,hy));}
  else{const z0=b[5]-b[6]/2,z1=b[5]+b[6]/2,bot=xy.map(([x,y])=>P(x,y,z0));top=xy.map(([x,y])=>P(x,y,z1));
   if(top.some(q=>!q)){ctx.setLineDash([]);return null;}
   for(let i=0;i<4;i++){seg(bot[i],bot[(i+1)%4]);seg(top[i],top[(i+1)%4]);seg(bot[i],top[i]);}seg(P(b[0],b[1],z1),P(hx,hy,z1));}
  ctx.stroke();ctx.setLineDash([]);return top;};
 // xe ego
 if(mode==='2d'){const e=P(0,0);ctx.fillStyle=css('--text-secondary');ctx.fillRect(e[0]-4,e[1]-9,8,18);}
 else poly([1.3,0,4.6,1.9,0,0.85,1.7],css('--text-secondary'),[],1.5);
 const ev=[],fl=[],pl=[];
 function halo(c){if(!c)return;ctx.save();ctx.globalAlpha=.18;ctx.fillStyle=css('--flag');ctx.beginPath();ctx.moveTo(...c[0]);for(const q of c.slice(1))ctx.lineTo(...q);ctx.closePath();ctx.fill();ctx.restore();}
 function tag(x,y,cls){const t={good:'✓',warn:'!',bad:'✕'}[cls];ctx.fillStyle=css('--'+cls);ctx.beginPath();ctx.arc(x+8,y,8,0,7);ctx.fill();
  ctx.fillStyle=cls==='warn'?'#191919':'#fff';ctx.font='bold 11px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(t,x+8,y+.5);}
 function xmark(c,col){if(!c)return;ctx.strokeStyle=col;ctx.lineWidth=2.2;ctx.beginPath();ctx.moveTo(...c[0]);ctx.lineTo(...c[2]);ctx.moveTo(...c[1]);ctx.lineTo(...c[3]);ctx.stroke();}
 const topRight=c=>c.reduce((p,q)=>[Math.max(p[0],q[0]),Math.min(p[1],q[1])],[-1e9,1e9]);
 // 1) box binh thuong (khong co loi chen): xam, hoac to nen neu tool gan co
 for(const b of F.b){ if(b.e) continue;
   if(b.f&&L.tool){const c=poly(b.b,css('--flag'),[],2.2);halo(c);(b.p?pl:fl).push(b);}
   else if(L.oth) poly(b.b,css('--oth'),[],1.2); }
 // 2) box co loi chen: GT (dap an) / loi chen / ket qua cua tool
 for(const b of F.b){ if(!b.e) continue; ev.push(b);
   if(L.gold&&b.e.g) poly(b.e.g,css('--gold'),[],2.2);
   let c=null;
   if(L.err) c=poly(b.b,css('--cur'),[6,3],2.4);
   else if(b.f&&L.tool) c=poly(b.b,css('--flag'),[],2.2);
   else if(L.oth) c=poly(b.b,css('--oth'),[],1.2);
   const sc=()=>c||(mode==='2d'?corners(b.b).map(p=>P(...p)):null);
   if(L.gold&&!b.e.g){const q=sc();xmark(q,css('--gold'));}   // dap an: box nay phai xoa
   if(L.tool){const q=sc();if(q){if(b.f)halo(q);const m=topRight(q);tag(m[0]+6,m[1]-2,ST[b.e.st][0]);}} }
 ctx.fillStyle=css('--text-secondary');ctx.font='12px system-ui';ctx.textAlign='left';ctx.textBaseline='alphabetic';
 if(mode==='2d'){const m10=10*k;ctx.fillRect(12,W-14,m10,2);ctx.fillText('10 m',12,W-20);}else ctx.fillText('Lưới mặt đất 10 m',12,W-14);
 fr.textContent='frame '+f+' / '+(S.frames.length-1);
 const lab=i=>S.labels[i];
 const gtTxt=b=>b.e.g?'GT: box đúng ở vị trí khác (xanh)':'GT: không có box này, phải xóa';
 const show=L.gold||L.err||L.tool;
 side.innerHTML=(show?'<h4>Lỗi chèn ở frame này ('+ev.length+')</h4>'+(ev.length?'<ul>'+ev.map(b=>'<li>'+
  (L.tool?'<span class="st '+ST[b.e.st][0]+'">'+ST[b.e.st][1]+'</span><br>':'')+KIND[b.e.kind]+' · '+lab(b.c)+' · track '+b.k+'<br><span class="muted">'+
  [L.err?'chèn: '+b.e.note:'',L.gold?gtTxt(b):'',L.tool?'kỳ vọng '+b.e.expect+' · tool: '+(b.f?b.f.join(', '):'không cờ'):''].filter(Boolean).join(' · ')+
  '</span></li>').join('')+'</ul>':'<p class="muted">Không có</p>'):'')+
  (L.tool?'<h4>Cờ trên box gốc ('+fl.length+')</h4>'+(fl.length?'<ul>'+fl.map(b=>'<li>'+lab(b.c)+' · track '+b.k+'<br><span class="muted">'+b.f.join(', ')+'</span></li>').join('')+'</ul>':'<p class="muted">Không có</p>')+
  (pl.length?'<h4>Box gốc bị box trùng chèn đè ('+pl.length+')</h4><ul>'+pl.map(b=>'<li>'+lab(b.c)+' · track '+b.k+'<br><span class="muted">'+b.f.join(', ')+' (cờ do lỗi chèn, không tính là cờ thừa)</span></li>').join('')+'</ul>':''):'')+
  '<p class="muted">Tổng box ở frame: '+F.b.length+'</p>';
}
function play(){if(timer){clearInterval(timer);timer=null;btn.textContent='▶ Phát';return;}btn.textContent='⏸ Dừng';
 timer=setInterval(()=>{if(f>=S.frames.length-1){go(0);}else go(f+1);},1000/ +spd.value);}
btn.onclick=play;spd.onchange=()=>{if(timer){play();play();}};
seek.oninput=()=>go(+seek.value);sel.onchange=()=>{f=0;zoom=1;pan=[0,0];cam={...CAM0,t:[...CAM0.t]};load(+sel.value);};
document.getElementById('p-prev').onclick=()=>go(f-1);document.getElementById('p-next').onclick=()=>go(f+1);
document.getElementById('p-jump').onclick=()=>{const n=S.marks.map(m=>m[0]).find(x=>x>f);jump(n===undefined?(S.marks[0]||[0])[0]:n);};
cv.addEventListener('wheel',e=>{e.preventDefault();const s=e.deltaY<0?1.2:1/1.2;
 if(mode==='2d')zoom=Math.max(.5,Math.min(8,zoom*s));else cam.dist=Math.max(4,Math.min(160,cam.dist/s));draw();},{passive:false});
cv.oncontextmenu=e=>e.preventDefault();
cv.onmousedown=e=>{drag={x:e.clientX,y:e.clientY,pan:[...pan],az:cam.az,el:cam.el,t:[...cam.t],move:e.button===2||e.shiftKey};};window.onmouseup=()=>drag=null;
cv.onmousemove=e=>{if(!drag)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
 if(mode==='2d'){const k=cv.clientWidth/(2*45)*zoom;pan=[drag.pan[0]+dy/k,drag.pan[1]+dx/k];}
 else if(drag.move){const s=cam.dist/cv.clientWidth*1.2,ca=Math.cos(cam.az),sa=Math.sin(cam.az);   // doi diem nhin tren mat dat
  cam.t=[drag.t[0]+(dy*ca-dx*sa)*s,drag.t[1]+(dy*sa+dx*ca)*s,drag.t[2]];}
 else{cam.az=drag.az-dx*0.008;cam.el=Math.max(0.05,Math.min(1.5,drag.el+dy*0.008));}draw();};
cv.ondblclick=()=>{zoom=1;pan=[0,0];cam={...CAM0,t:[...CAM0.t]};draw();};
const mb=document.getElementById('p-mode');
function setMode(m){mode=m;mb.textContent=m==='2d'?'Xem 3D':'Xem 2D';mb.setAttribute('aria-pressed',m==='3d');
 document.getElementById('p-help').textContent=m==='2d'?'2D: lăn chuột phóng to, kéo để dời.':'3D: kéo để xoay, lăn chuột phóng to, chuột phải (hoặc Shift + kéo) để dời.';draw();}
mb.onclick=()=>setMode(mode==='2d'?'3d':'2d');
document.addEventListener('keydown',e=>{if(e.target.tagName==='SELECT')return;if(e.key==='ArrowRight')go(f+1);else if(e.key==='ArrowLeft')go(f-1);else if(e.key===' '){e.preventDefault();play();}});
window.addEventListener('resize',draw);
D.forEach((s,i)=>{const o=document.createElement('option');o.value=i;o.textContent=s.scene;sel.appendChild(o);});
const h=new URLSearchParams(location.hash.slice(1)),si=Math.max(0,D.findIndex(s=>s.scene===h.get('scene')));
if(h.has('layers')){const on=h.get('layers').split(',');for(const n in L)setLayer(n,on.includes(n));}
sel.value=si;f=+(h.get('frame')||0);load(si);setMode(h.get('view')==='3d'?'3d':'2d');if(h.has('frame'))jump(f);
})();
"""


def render_player(scenes, kind_vi=None):
    kind_vi = kind_vi or sv.KIND_VI
    """scenes: [{scene, labels, frames, marks}] -> doan HTML (can CSS --gold/--cur/--oth/--pts/--flag cua trang)."""
    data = json.dumps(scenes, separators=(",", ":")).replace("</", "<\\/")
    return "\n".join([
        '<h2>Xem theo frame (như video)</h2>',
        '<div class="legend"><span><span class="dot"></span>Điểm LiDAR (bỏ mặt đất)</span><span>GT: box xanh = vị trí đúng; ✕ xanh = box phải xóa '
        '(box trùng / box ma)</span><span>Tool bắt: tô nền = có cờ; ✓ / ! / ✕ = bắt đúng / khác loại / bỏ sót lỗi chèn</span></div>',
        '<div class="player"><div class="stage"><div class="ctrl"><select id="p-scene" aria-label="Cảnh"></select>'
        '<button id="p-prev" aria-label="Frame trước">◀</button><button id="p-play">▶ Phát</button><button id="p-next" aria-label="Frame sau">▶|</button>'
        '<select id="p-speed" aria-label="Tốc độ"><option value="1">1 frame/s</option><option value="2" selected>2 frame/s (thời gian thật)</option>'
        '<option value="5">5 frame/s</option></select><button id="p-jump">Tới lỗi kế tiếp</button><button id="p-mode" aria-pressed="false">Xem 3D</button><span class="fr" id="p-fr"></span></div>'
        '<fieldset class="layers"><legend>Hiện</legend>'
        '<label><input type="checkbox" data-layer="gold" checked><span class="sw gold"></span>GT (đáp án)</label>'
        '<label><input type="checkbox" data-layer="err" checked><span class="sw cur"></span>Lỗi chèn vào</label>'
        '<label><input type="checkbox" data-layer="tool" checked><span class="sw flag"></span>Tool bắt (cờ + ✓/!/✕)</label>'
        '<label><input type="checkbox" data-layer="oth" checked><span class="sw oth"></span>Box khác</label></fieldset>'
        '<canvas id="cv" aria-label="Ảnh nhìn từ trên xuống của frame đang phát"></canvas>'
        '<div class="seek"><input type="range" id="p-seek" min="0" value="0" aria-label="Chọn frame"><div class="ticks" id="p-ticks"></div></div>'
        '<p class="note"><span id="p-help"></span> Nhấp đúp để về góc nhìn ban đầu. Bật/tắt từng lớp ở hàng "Hiện" '
        '(áp dụng cả cho ảnh từng lỗi bên dưới). Phím ← → đổi frame, Space phát/dừng. '
        'Vạch dưới thanh kéo = frame có lỗi chèn (màu theo kết quả); bấm để nhảy tới. Xe ego ở giữa, đầu xe hướng lên.</p></div>'
        '<aside class="side" id="p-side" aria-live="polite"></aside></div>',
        '<script type="application/json" id="player-data">%s</script>' % data,
        '<script type="application/json" id="kind-data">%s</script>' % json.dumps(kind_vi, ensure_ascii=False),
        '<script>%s</script>' % PLAYER_JS])
