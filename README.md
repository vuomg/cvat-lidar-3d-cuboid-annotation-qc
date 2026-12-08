# cvat-lidar-3d-cuboid-annotation-qc

> **Quality control for 3D LiDAR cuboid annotations.** Detects wrong heading, size, position offset, duplicate boxes and
> boxes with too few LiDAR points; suggests fixes; integrates with [CVAT](https://github.com/cvat-ai/cvat) through a browser
> extension. Developed and tested on nuScenes (project N2-04C: *QC cuboid 3D*).
> Keywords: CVAT, LiDAR, point cloud, 3D cuboid, annotation quality, label error detection, nuScenes.

Công cụ kiểm tra chất lượng nhãn **cuboid 3D** trên point cloud LiDAR: tìm box sai hướng, sai kích thước, lệch vị trí, trùng
nhau hoặc quá ít điểm, gợi ý sửa, và dùng trực tiếp trong CVAT (nút **QC** do extension thêm vào trang job).

**Cài đặt và chạy:** xem [`SETUP.md`](SETUP.md). **Guideline:** [`docs/GUIDELINE_COVERAGE.md`](docs/GUIDELINE_COVERAGE.md). **Trạng thái:** chạy được từ đầu đến cuối trên CVAT 2.81.1 và nuScenes Mini;
chưa có pilot với annotator thật (xem [Giới hạn](#giới-hạn-quan-trọng)).

## Đúng yêu cầu đề tài N2-04C

Đề yêu cầu *"đánh dấu cuboid có quá ít điểm LiDAR bên trong, kích thước phi lý theo class, cuboid chồng nhau, hướng ngược chiều di chuyển"*,
trên **dữ liệu nuScenes**, đo bằng **số vòng bị trả lại** và **IoU 3D** trước/sau khi dùng tool (baseline → pilot). Bộ luật **mặc định `n2_04c`** của repo
bật đúng bốn kiểm tra đó:

| Yêu cầu của đề | Checker mặc định |
|---|---|
| Quá ít điểm LiDAR bên trong | `LOW_LIDAR_PTS` |
| Kích thước phi lý theo class | `BAD_SIZE` |
| Cuboid chồng nhau | `OVERLAP` |
| Hướng ngược chiều di chuyển | `HEADING_REVERSED` (cần ego pose, nuScenes có sẵn) |

Các kiểm tra còn lại bên dưới (`BOX_OFFSET`, khóa kích thước theo track, yaw nhảy, phạm vi, che quá lâu, đáy chạm đất, vận tốc) là **phần mở rộng**,
tắt sẵn trong bộ mặc định và bật thêm được trong form "Luật đang áp dụng". Bộ `guideline_v1` / `guideline_plus` (bảng kích thước theo guideline docx)
và hệ trục riêng của dữ liệu VinFast là **tùy chọn ngoài phạm vi của đề**; việc xử lý dữ liệu VinFast do nhóm làm riêng.
Hai chỉ số của đề (vòng bị trả lại, IoU 3D) cần pilot thật theo [`docs/PILOT.md`](docs/PILOT.md); đã có bộ công cụ **pilot nhỏ** ([`docs/PILOT_MINI.md`](docs/PILOT_MINI.md): 2 người, 6 cảnh, reviewer tự động); **chưa có số đo thật** cho đến khi nhóm chạy pilot.

## Các checker

| Issue | Phát hiện |
|---|---|
| `LOW_LIDAR_PTS` | Quá ít điểm LiDAR so với class và khoảng cách (box bị che nhiều chỉ là `INFO`) |
| `BAD_SIZE` | Kích thước ngoài khoảng P1–P99 của class (hoặc khoảng định sẵn khi ít mẫu) |
| `OVERLAP` | IoU 3D hoặc tỉ lệ chứa nhau vượt ngưỡng (có danh sách cặp class hợp lệ, ví dụ người + xe đạp) |
| `HEADING_REVERSED` | Hướng box lệch ≥ 120° so với hướng di chuyển (cần ego pose) |
| `BOX_OFFSET` (mở rộng) | Dịch box ±1,5 m thấy chỗ chứa nhiều điểm hơn hẳn, bỏ điểm của box khác và vật dài như tường (cần numpy) |

Mỗi cờ có mức `ERROR` / `WARNING`, ghi chú lý do và (nếu có) **gợi ý sửa**: lật hướng, kích thước theo trung vị của track hoặc
của class, dịch box.

### Luật theo guideline gán nhãn (3D Cuboid Annotation Guideline V1)
Mặc định tool theo guideline của nhóm; đối chiếu từng hạng mục reviewer trong [`docs/GUIDELINE_COVERAGE.md`](docs/GUIDELINE_COVERAGE.md).

| Issue | Luật guideline | Phát hiện |
|---|---|---|
| `BAD_SIZE` | Bảng kích thước tham chiếu 4.3, sai số ±5% (xe) / ±10% (người, xe hai bánh, rào) | Ngoài khoảng của bảng (Barrier: cạnh dài ngang hướng) |
| `TRACK_SIZE_DRIFT` | Khóa kích thước trong track ±5%, theo keyframe dày điểm nhất | Một chiều lệch >5% (>10% là ERROR) |
| `YAW_JUMP` | Yaw đổi mượt, không nhảy 180° | Yaw nhảy ≥60° giữa hai keyframe liền nhau |
| `IMPLAUSIBLE_MOTION` | Quỹ đạo hợp lý theo vận tốc mỗi 0,5 s | Vị trí nhảy vượt vận tốc hợp lý của class |
| `LONG_OCCLUSION` | Che >6 keyframe thì kết thúc track, tạo track mới | Đoạn `occluded` dài hơn 6 frame |
| `OUT_OF_SCOPE` | Phạm vi vẽ: xe ≤50 m, người và xe hai bánh ≤40 m, rào ≤30 m | Box xa hơn phạm vi (+2 m) |
| `OVERLAP` | Người ngồi trên xe nằm **trong** box `Two_wheels` | Pedestrian chồng Two_wheels là lỗi (`RIDER_INSIDE_BOX`) |

Ngưỡng 60°, 150°, vận tốc theo class và 10% (ERROR) là **heuristic của tool**, guideline không nêu. Chưa đo precision/recall của các luật này trên
nhãn thật; chưa có checker cho "track_id không tái sử dụng". Đã có `BOX_GROUND` cho "đáy box chạm đường" (ngưỡng của tool, chưa kiểm chứng).

## Workflow và pipeline

### 1. Workflow gán nhãn có QC (tool nằm ở đâu)
Chỉ số của đề tài: **số vòng bị trả lại** và **IoU 3D của nhãn so với chuẩn**. Baseline là quy trình không có bước "Chạy QC".

```mermaid
flowchart LR
    A["Annotator gán nhãn<br/>trong CVAT"] --> B["Chạy QC trước khi nộp<br/>(nút QC)"]
    B --> C["Sửa lỗi bị cờ<br/>hoặc áp dụng gợi ý an toàn"]
    C --> D["Nộp task"]
    D --> E{"Reviewer duyệt"}
    E -->|"Còn lỗi"| F["Trả lại<br/>(+1 vòng bị trả lại)"]
    F --> A
    E -->|"Đạt"| G["Nhận<br/>(đo IoU 3D so với chuẩn)"]
```

### 2. Pipeline kỹ thuật của tool
Từ nhãn và point cloud đến cờ, gợi ý sửa, và quyết định của người. Quyết định "báo nhầm" quay lại để đo precision thật.

```mermaid
flowchart TB
    N["nuScenes<br/>JSON + .pcd.bin"] --> P
    V["Job CVAT 3D<br/>nhãn + .pcd"] --> P
    P["Chuẩn hóa + đặc trưng<br/>số điểm, vận tốc, IoU 3D"]
    P --> C["5 checker<br/>ERROR / WARNING / INFO"]
    C --> X["Gợi ý sửa<br/>hướng, kích thước, dịch box"]
    X --> VW["Viewer HTML"]
    X --> EXT["Extension CVAT"]
    VW --> H{"Người<br/>quyết định"}
    EXT --> H
    H -->|"Đúng lỗi"| FIX["Sửa hoặc áp dụng<br/>gợi ý an toàn, rồi QC lại"]
    H -->|"Báo nhầm"| DEC["decisions.csv<br/>đo precision thật"]
```

### 3. Kiến trúc khi dùng trong CVAT
Extension đọc và ghi bằng phiên đăng nhập sẵn có của trình duyệt; server QC chỉ tính toán và không có quyền vào CVAT.

```mermaid
flowchart LR
    subgraph BR["Trình duyệt Chrome hoặc Edge"]
        CV["Trang job CVAT"]
        EX["Extension<br/>content script + service worker"]
        CV --- EX
    end
    SV["Server QC local<br/>127.0.0.1:1836, có token"]
    CS["CVAT server<br/>localhost:8080"]
    EX -->|"đọc nhãn và point cloud<br/>(phiên đăng nhập của bạn)"| CS
    EX -->|"nhãn + point cloud"| SV
    SV -->|"lỗi + kế hoạch ghi"| EX
    EX -->|"PATCH cờ và gợi ý (CSRF)"| CS
```

### 4. Pipeline đánh giá
`nuScenes` là nhãn tham chiếu nhưng **không có nhãn "box nào là lỗi"**, nên recall đo trên lỗi tự chèn, còn precision chỉ có cận dưới.

```mermaid
flowchart LR
    G["Nhãn nuScenes (GT)"] --> I["Chèn lỗi giả<br/>nhiều mức nặng nhẹ"]
    G --> Q0["Chạy QC trên nhãn gốc"]
    I --> Q1["Chạy QC"]
    Q1 --> RC["Recall theo loại<br/>và mức lỗi"]
    Q0 --> PR["Cờ trên nhãn gốc<br/>= cận dưới của precision"]
    Q1 --> AP["Áp dụng gợi ý"]
    AP --> IOU["IoU 3D, sai số góc<br/>so với box gốc"]
    AP --> LOOP["Mô phỏng qc, apply, qc<br/>trên 7 scene: có làm hỏng<br/>nhãn đúng không"]
    RC --> PL["Pilot: số vòng trả lại và IoU 3D<br/>(mô phỏng, rồi người thật)"]
    IOU --> PL
```

Quy trình QC (gate sau khi nộp, trước reviewer): [`docs/QUY_TRINH.md`](docs/QUY_TRINH.md).

## Cấu trúc repo

```
cvat-lidar-3d-cuboid-annotation-qc/
├── cuboidqc/                  # package Python
│   ├── paths.py               # mọi đường dẫn mặc định ở một chỗ
│   ├── core/                  # qc (checker), boxfit, fixes, lidar, pcdio, qcprofile
│   ├── cvat/                  # adapter, client REST, runner (QC trên job), setup, demo, calibrate
│   ├── server/app.py          # server QC local cho extension
│   ├── evaluation/            # đánh giá, quét ngưỡng, mô phỏng và phân tích pilot
│   └── viewer/                # viewer HTML tự đủ
├── extension/                 # extension trình duyệt (Manifest V3) + test JS
├── scripts/                   # demo.ps1, save_login.ps1, start_server.ps1, run_server.py, make_synthetic.py
├── configs/                   # profile.json (thống kê tham chiếu), config.json (ngưỡng)
├── docs/                      # PILOT, CVAT_CALIBRATION, REFERENCES, reports/
├── tests/                     # 323 test Python + kiểm tra đột biến
└── data/                      # sinh ra khi chạy (demo, log, báo cáo); không đưa vào git
```

## Dùng nhanh

```powershell
pip install -r requirements.txt

# 1) QC trên nuScenes (không cần CVAT)
python -m cuboidqc.core.qc --dataroot <thư mục nuScenes> --version v1.0-mini

# 2) Trong CVAT: chạy server QC bằng Docker, nạp thư mục extension vào Chrome/Edge, bấm QC trong job
docker compose up -d --build
docker compose logs qc-server        # lấy token để dán vào extension
```

Chi tiết từng bước, cách nạp extension và xử lý sự cố: [`SETUP.md`](SETUP.md). Cách dùng extension và danh sách kiểm tra thủ công:
[`extension/README.md`](extension/README.md).

## Kết quả đã đo (và độ tin cậy)

> Các con số dưới đây đo **trước khi chuyển sang luật guideline**, với quy ước nuScenes. Muốn tái lập: thêm
> `--config configs/config_nuscenes.json` (kích thước theo thống kê nuScenes, người và xe là hai box). Mặc định mới (theo guideline) cờ `BAD_SIZE` trên
> nhãn nuScenes nhiều hơn rõ rệt (693 → 2598 dòng), vì nuScenes không gán nhãn theo guideline này; xem `docs/GUIDELINE_COVERAGE.md`.

Mọi con số dưới đây đo trên **lỗi tự chèn vào nhãn nuScenes Mini** (nhãn người, nhưng không có nhãn "box nào là lỗi"), nên
độ chính xác thật (precision) **chưa biết**; precision nêu là **cận dưới** (mọi cờ trên nhãn gốc đều tính là báo nhầm).

| Checker | Bắt lỗi chèn | Cờ trên nhãn gốc (cận dưới precision) |
|---|---|---|
| Hướng ngược | 100% từ lệch ≥ 135°; 0% ở lệch 90° | 1 box (~100%) |
| Box chồng | 100% | 48 box (88%) |
| Kích thước | ×1,6 trở lên 95–100%; lỗi nhẹ ×1,15 gần như không bắt được | 109 box (85%) |
| Box lệch vị trí | 50–75% | 277 box (31%) |
| Ít điểm LiDAR | 0 điểm 100%; giảm một nửa gần 0% | 273 box (27%) |

Báo cáo đầy đủ: [`docs/reports/`](docs/reports/).

**Trên CVAT thật** (scene-0553, 1.142 cuboid, 9 lỗi chèn): bắt **9/9**, 27 cuboid bị cờ, IoU 3D của các box lỗi **0,12 → 0,89**
sau khi áp dụng gợi ý.

**Phát hiện quan trọng: không nên tự áp dụng mọi gợi ý.** Tự áp dụng gợi ý dịch box làm hỏng nhãn đúng (118 mẫu trên nhãn
đúng, chỉ 5% còn gần nhãn gốc). Trên 7 scene nuScenes, chính sách `conservative` (mặc định: chỉ lật hướng khi `ERROR` và sửa
kích thước theo track) làm hỏng **0** box đúng, còn `all` làm hỏng 4–75 box mỗi scene. Lỗi lệch vị trí vì vậy luôn để người quyết định.

## Giới hạn quan trọng
- **Chưa có người thật dùng**: không biết cờ nào là lỗi thật của nhãn; chưa có pilot với annotator và reviewer.
- **Lỗi tự chèn dễ hơn lỗi thật**; `profile.json` tính từ toàn bộ 10 scene Mini (gồm cả scene dùng để đánh giá), nên số liệu
  `BAD_SIZE` và `LOW_LIDAR_PTS` ở bảng trên là **trong mẫu và lạc quan**. Đo held-out (5 fold, mỗi lần 2 scene test, profile chỉ từ 8 scene
  còn lại; [`docs/reports/heldout_report.md`](docs/reports/heldout_report.md)): cờ trên nhãn gốc tăng rõ (`BAD_SIZE` 3% trong mẫu, 8% held-out;
  `LOW_LIDAR_PTS` 1% và 3%), recall trên lỗi chèn gần như không đổi. Chưa kết luận được bao nhiêu cờ này là báo nhầm thật.
- **Quy tắc đếm theo track:** chỉ dùng thống kê từ dữ liệu khi class có đủ box **và** đủ vật thể (`MIN_TRACKS_FOR_STATS` = 30), vì box cùng track
  gần như giống hệt nhau. Kết quả lẫn lộn: held-out giảm 1853 → 1549 cờ `BAD_SIZE` (không đổi ở `barrier`, `trafficcone`, `car`: đó là khác biệt giữa scene,
  không phải thiếu mẫu), nhưng cờ trong mẫu tăng 109 → 590 box vì class ít vật thể quay về khoảng định sẵn (`PRIOR_SIZE`) do tôi đặt tay và quá chặt
  (truck, bus). **Các số trong bảng "Kết quả đã đo" và `configs/profile.json` chưa tính lại theo quy tắc này.**
  Với dữ liệu của nhóm nên **tính lại profile** từ nhãn đã duyệt.
- Lỗi lệch vị trí và ít điểm LiDAR có precision thấp (27–31%): nhiều cờ là nhiễu.
- Kiểm tra hướng ngược cần **ego pose** (không có trong CVAT thô); hướng "phía trước" giả định là +x.
- Chỉ thử trên nuScenes Mini, CVAT 2.81.1; **ghi cờ vào job bằng extension thật** chưa được kiểm chứng.
- Mô phỏng pilot ([`docs/PILOT.md`](docs/PILOT.md)) dựa trên giả định, không phải thực nghiệm.

## Tài liệu
| File | Nội dung |
|---|---|
| [`SETUP.md`](SETUP.md) | Cài đặt, chạy server, nạp extension, demo trên CVAT, xử lý sự cố |
| [`extension/README.md`](extension/README.md) | Cách dùng extension, bảo mật, giới hạn, danh sách kiểm tra thủ công |
| [`docs/GUIDELINE_COVERAGE.md`](docs/GUIDELINE_COVERAGE.md) | Đối chiếu từng hạng mục reviewer của guideline với checker, quy ước đã suy ra cần xác nhận |
| [`docs/QUY_TRINH.md`](docs/QUY_TRINH.md) | Quy trình QC trong dây chuyền gán nhãn |
| [`docs/VOTE_MODEL.md`](docs/VOTE_MODEL.md) | So nhãn với dự đoán của một hay nhiều model (mở rộng, chưa chạy với model thật) |
| [`docs/REFERENCES.md`](docs/REFERENCES.md) | Bài báo tham khảo, bài nào ảnh hưởng phần nào, đã áp dụng đến đâu |
| [`docs/CVAT_CALIBRATION.md`](docs/CVAT_CALIBRATION.md) | Quy ước cuboid của CVAT (thứ tự scale, chiều quay) đã kiểm chứng |
| [`docs/PILOT.md`](docs/PILOT.md) | Quy trình pilot với người thật và tiêu chí thành công |
| [`docs/reports/`](docs/reports/) | Báo cáo đánh giá, đo ảnh hưởng của gợi ý sửa, mô phỏng pilot |

## Kiểm thử
```powershell
python -W error::ResourceWarning -m unittest discover -s tests   # 323 test (hình học, checker, gợi ý sửa, CVAT, server)
node --test extension/test/lib.test.js                           # 26 test JS (logic extension)
python tests/mutation_check.py                                   # phá code có chủ đích: 42 đột biến, test phải bắt hết
```

## Giấy phép
**Chưa chọn giấy phép**: cần thêm file `LICENSE` trước khi công khai. Dữ liệu nuScenes tuân theo điều khoản riêng của nuScenes
(phi thương mại); `configs/profile.json` chỉ chứa thống kê tính từ nuScenes, không chứa dữ liệu gốc.
