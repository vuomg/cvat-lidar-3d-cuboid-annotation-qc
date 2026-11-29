# Cài đặt và chạy

Hướng dẫn từ đầu đến khi dùng được nút **QC** trong CVAT. Các lệnh dùng PowerShell trên Windows; trên Linux/macOS thay
`\` bằng `/` và bỏ phần `.ps1`.

## 1. Yêu cầu

| Thành phần | Bắt buộc? | Ghi chú |
|---|---|---|
| Docker (Docker Desktop) | Có, để chạy server QC | Đã thử Docker 29.9.2; xem mục 3.1 |
| Python 3.10+ (đã thử 3.11) | Chỉ khi chạy không qua Docker | Image Docker đã có sẵn Python 3.11 |
| `numpy` | Chỉ khi chạy không qua Docker | `pip install -r requirements.txt` |
| Chrome hoặc Edge (Manifest V3) | Để dùng extension | Đã thử: Chrome (đầy đủ), Edge (nạp và kết nối) |
| CVAT chạy local (Docker) | Để dùng trong CVAT | Đã thử bản **2.81.1** tại `http://localhost:8080` |
| Node.js 18+ | Chỉ để chạy test JS | `node --test` |
| nuScenes Mini | Tùy chọn | Để tạo demo và đánh giá; xem mục 5 |

```powershell
git clone https://github.com/vuomg/cvat-lidar-3d-cuboid-annotation-qc.git
cd cvat-lidar-3d-cuboid-annotation-qc
pip install -r requirements.txt
python -W error::ResourceWarning -m unittest discover -s tests     # kỳ vọng: OK (bỏ qua test cần dữ liệu demo nếu chưa tạo)
```

## 2. Chỉ chạy QC (không cần CVAT)

```powershell
python -m cuboidqc.core.qc --dataroot <thư mục nuScenes> --version v1.0-mini --out data\report.csv
```
In tóm tắt số cờ theo loại và ghi `data\report.csv`. Cần cả point cloud (`samples\LIDAR_TOP`) để chạy checker `BOX_OFFSET`;
thêm `--no-points` để bỏ checker này. Viewer HTML để xem từng lỗi:
```powershell
python -m cuboidqc.viewer.build --dataroot <thư mục nuScenes> --report data\report.csv
```
rồi mở `data\viewer.html` bằng trình duyệt.

## 3. Dùng trong CVAT bằng extension

### 3.1 Chạy server QC

**Cách chính: Docker** (cần Docker Desktop; không phải cài Python hay numpy trên máy):
```powershell
docker compose up -d --build
```
**Chế độ máy cá nhân (mặc định, không cần token):** server chạy với `--no-auth`, chỉ nhận yêu cầu từ extension gửi tới `127.0.0.1`/`localhost`
(header riêng của extension, kiểm `Host`, từ chối `Origin` của trang web). Cách này chặn được trang web lạ và DNS rebinding, nhưng **không chặn
được chương trình khác chạy trên cùng máy**, nên chỉ dùng trên máy bạn dùng một mình. Máy dùng chung: bỏ dòng `command: ["--no-auth"]` trong
`docker-compose.yml`, chạy `powershell -File scripts/copy_token.ps1` (chép token vào clipboard) rồi dán vào Tùy chọn extension.
Cổng chỉ được publish ra `127.0.0.1:1836` của máy bạn (không ra mạng LAN); trong container server nghe `0.0.0.0` nên
**đừng bỏ tiền tố `127.0.0.1:` trong `docker-compose.yml`**. Có ego pose của demo (kiểm tra hướng ngược):
`docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d --build`. Dừng: `docker compose down`
(thêm `-v` nếu muốn xóa cả token). Chạy test Python trong container:
`docker compose --profile test run --rm tests`.

Nếu `docker compose build` dừng với thông báo `additional privileges requested: --allow=fs.read=Dockerfile` (Docker
mới dùng bake), build trực tiếp: `docker build -t cuboid-qc-qc-server .` rồi `docker compose up -d`.

**Cách thay thế: chạy thẳng bằng Python** (để phát triển):
```powershell
python scripts\run_server.py
```
Server lắng nghe `127.0.0.1:1836` và in **token** (thêm `--no-auth` để chạy không token như bản Docker). Token được lưu trong `.qc_token`
(cùng thư mục repo) nên các lần chạy sau **giữ nguyên**, bạn chỉ phải dán một lần. Giữ cửa sổ này mở khi dùng extension.

Tùy chọn hữu ích (mọi tham số xem `python scripts\run_server.py --help`):

| Tham số | Việc làm |
|---|---|
| `--meta <meta.json>` | Cho ego pose theo tên frame để kiểm tra hướng ngược (demo có sẵn `data\demo_data\meta.json`) |
| `--coords global` | Nếu nhãn và point cloud đã ở tọa độ global (kèm `--frame-dt` giây giữa hai frame) |
| `--profile <file>` | Dùng profile riêng thay cho `configs\profile.json` |
| `--port` | Đổi cổng (khi đó nhớ sửa địa chỉ trong Tùy chọn của extension) |

### 3.2 Nạp extension
1. Mở `chrome://extensions` (Chrome) hoặc `edge://extensions` (Edge).
2. Bật **Developer mode**.
3. Bấm **Load unpacked** và chọn thư mục **`extension`** của repo (thư mục chứa `manifest.json`, không phải thư mục gốc repo).
4. Ở thẻ extension chọn **Details → Extension options**, điền:
   - **Địa chỉ server:** `http://127.0.0.1:1836`
   - **Token:** để trống khi server chạy `--no-auth` (mặc định của Docker). Nếu server yêu cầu token: dán nội dung `.qc_token`
5. Bấm **Kiểm tra kết nối**: phải thấy "Kết nối tốt". "TOKEN SAI" nghĩa là server đang yêu cầu token mà token chưa khớp.

Khi sửa mã extension: bấm **Reload** ở thẻ extension rồi **F5** trang CVAT.

### 3.3 Chuẩn bị project CVAT
Để **ghi** cờ và gợi ý vào job, project cần:
- label `QC_SUGGESTION` (loại cuboid) có ba attribute dạng text: `issue`, `target`, `note`;
- mỗi label đối tượng có hai attribute dạng text: `qc_issue`, `qc_note`.

Thiếu thì extension vẫn **hiện lỗi** nhưng tắt nút ghi và nêu rõ còn thiếu gì. Extension không tự sửa cấu hình project.
Muốn có project mẫu đã đủ, làm mục 5.

### Đăng nhập CVAT local (file `.env.cvat`) và dựng job demo
Sao chép `.env.cvat.example` thành `.env.cvat` (hoặc dùng file `.env.cvat` đã tạo sẵn), tự điền `CVAT_USER` + `CVAT_PASS` (hoặc chỉ `CVAT_TOKEN`).
File này đã nằm trong `.gitignore` và `.dockerignore`, không bao giờ commit; mật khẩu nằm **dạng chữ thường** trong file, nên chỉ dùng trên máy của bạn
(muốn mã hóa thì dùng `scripts/save_login.ps1`). Biến môi trường đặt sẵn trong terminal luôn thắng file. Các lệnh `cuboidqc.cvat.*`
và `scripts/demo.ps1` tự đọc file này.
```powershell
python -m cuboidqc.cvat.setup --demo data/demo_data --recreate      # tạo project / task / job cuboid-qc-demo (chỉ đụng project này)
docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d --no-build   # server QC có ego pose của demo + bộ luật nuScenes
```
Mở job in ra ở cuối lệnh đầu. Trở lại cấu hình thường: `docker compose up -d`.

### Luật QC (bật/tắt và chỉnh ngưỡng)
Có bốn **bộ luật đặt tên** trong `configs/presets/`: `n2_04c` (**mặc định**, đúng yêu cầu đề N2-04C: nuScenes, chỉ bật 4 kiểm tra của đề: ít điểm LiDAR,
kích thước phi lý, chồng box, hướng ngược), `guideline_v1` (chỉ các luật guideline nêu rõ, các kiểm tra có ngưỡng do tool
tự đặt tắt sẵn), `guideline_plus` (cùng bảng kích thước nhưng bật thêm mọi kiểm tra của tool) và `nuscenes` (quy ước nuScenes, dùng cho demo
và các số đo trên nuScenes Mini). Chọn ở đầu form "Luật đang áp dụng" hoặc khởi động bằng
`--preset nuscenes`. Đổi bộ luật sẽ bỏ các chỉnh sửa của bộ cũ; lựa chọn được nhớ qua lần khởi động lại.
Trong panel của extension, nút **Luật đang áp dụng** hiện form: công tắc từng checker và các ngưỡng chỉnh được (có kiểm giá trị).
Luật lưu ở server (`/state/rules.json` trong volume `qc_state`) nên mọi người dùng chung, và còn nguyên sau khi khởi động lại.
Mỗi lần chạy QC ghi **mã luật** (ví dụ `0cb3fe87`, thêm `*` nếu đã chỉnh so với mặc định) vào kết quả và vào ghi chú cờ trong job,
để hai lần chạy khác luật không bị so sánh nhầm. Bảng guideline 4.3 (kích thước, phạm vi, sai số) **không** chỉnh trong form:
sửa `configs/guideline.json` qua git rồi build lại image.

### 3.3b Chạy checker trên một job CVAT thật bằng dòng lệnh (chỉ đọc)
Không cần extension. Đặt đăng nhập **trong terminal của bạn** (không ghi ra file; tool không bao giờ hỏi mật khẩu):
```powershell
$env:CVAT_USER = 'ten-dang-nhap'; $env:CVAT_PASS = Read-Host 'CVAT password' -AsSecureString | ForEach-Object { [System.Net.NetworkCredential]::new('', $_).Password }
python -m cuboidqc.cvat.check_job --list                           # tìm số job
python -m cuboidqc.cvat.check_job --job 12 --out data\job12.csv      # báo cáo + CSV (mỗi dòng có link nhảy tới frame)
```
Chỉ gửi yêu cầu `GET`, không ghi gì vào CVAT. Thêm `--meta <meta.json>` nếu có ego pose để bật kiểm tra hướng ngược.

### 3.4 Dùng
Mở một job 3D (ví dụ `http://localhost:8080/tasks/<task>/jobs/<job>`). Góc dưới trái có nút tròn **QC**.
- **Chạy QC**: đọc job, nạp point cloud lần đầu (vài giây), hiện danh sách lỗi. Chỉ đọc, không ghi gì.
- Lỗi được **nhóm theo frame**, mỗi lỗi có huy hiệu **#ID** (ID đối tượng ở danh sách bên phải của CVAT) và vị trí `x, y`.
  Bấm một lỗi: nhảy tới frame đó và **chọn đúng đối tượng** trong CVAT (không tải lại trang).
- **Ghi cờ & gợi ý vào job**: có hộp xác nhận. **Lưu (Ctrl+S) mọi thay đổi trong CVAT trước**.
- **Tự sửa (xem trước)**: tính trước phần tự sửa theo chính sách `conservative`.

## 4. Kiểm tra cài đặt thành công
| Việc | Kết quả đúng |
|---|---|
| Trang Tùy chọn → Kiểm tra kết nối | "Kết nối tốt. Server QC phiên bản …" |
| Mở job CVAT | Có nút tròn **QC** (không có chữ "null") |
| Chạy QC trên job demo | "1142 cuboid, 22 bị cờ" (hoặc 27 nếu chưa chạy `apply`), không có cảnh báo |
| Cửa sổ server | Có dòng `PUT /frames/…` và `POST /qc … 200` |

## 5. Demo đầy đủ trên CVAT với nuScenes

Cần nuScenes Mini (tải từ trang nuScenes, giải nén, xem điều khoản phi thương mại của họ) và CVAT local.

```powershell
# thống kê tham chiếu (đã có sẵn configs\profile.json; chỉ cần chạy lại nếu muốn tính lại)
python -m cuboidqc.core.qcprofile --dataroot <nuScenes> --out configs\profile.json
# dựng dữ liệu demo: 41 frame .pcd + nhãn + 9 lỗi chèn có sổ ghi (demo.ps1 dùng configs\profile_nuscenes.json: kích thước theo thống kê nuScenes)
python -m cuboidqc.cvat.demo --dataroot <nuScenes> --scene scene-0553
# lưu đăng nhập CVAT (mã hóa bằng Windows DPAPI, một lần; bỏ qua thì script sẽ hỏi mỗi lần)
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\save_login.ps1
# tạo project / task / job demo trên CVAT, rồi chạy QC
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\demo.ps1 -Step setup -Recreate
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\demo.ps1 -Step qc
```
Các bước của `demo.ps1`: `setup`, `calib` (task hiệu chỉnh trục), `dryrun`, `qc`, `apply`; gộp được: `-Step qc,apply,qc`.
Log ở `data\logs\`. Thông tin đăng nhập chỉ qua biến môi trường hoặc ô nhập ẩn, **không ghi ra file** (trừ file mã hóa
`.cvat_login.xml` nếu bạn chạy `save_login.ps1`; file này nằm trong `.gitignore`).

`-Recreate` **xóa project `cuboid-qc-demo` rồi tạo lại**; project nào khác của bạn không bị đụng.

## 6. Xử lý sự cố

| Triệu chứng | Nguyên nhân thường gặp và cách xử lý |
|---|---|
| Không thấy nút **QC** | Chưa **Reload** extension / chưa **F5** trang; hoặc không ở trang job (`/tasks/N/jobs/M`). CVAT là ứng dụng một trang nên đợi khoảng một giây |
| Nút hiện chữ `QCnull`, bảng có "nullnull" | Đang dùng bản extension cũ: **Reload** extension rồi **Ctrl+F5** |
| "Không kết nối được server QC" | Chưa chạy `scripts\run_server.py`, hoặc sai cổng trong Tùy chọn |
| "TOKEN SAI" | Token trong Tùy chọn khác nội dung `.qc_token` |
| "Extension vừa được nạp lại…" | Sau khi Reload extension, trang đang mở phải tải lại (F5) |
| Cảnh báo "Khong co ego pose…" | Dữ liệu thô không có ego pose: chạy server với `--meta` hoặc `--coords global`; không thì bỏ qua kiểm tra hướng |
| Cảnh báo thiếu label / attribute | Project chưa có `QC_SUGGESTION` và `qc_issue`/`qc_note`: xem 3.3 |
| Bấm "Ghi…" báo lỗi 403 | CVAT từ chối CSRF hoặc phiên đã hết hạn: đăng nhập lại CVAT, tải lại trang |
| Test báo thiếu `data\demo_data` | Test đó cần dữ liệu demo (mục 5); các test khác vẫn chạy |

## 7. Gỡ cài đặt
- Extension: **Remove** ở trang quản lý extension.
- Dữ liệu sinh ra: xóa thư mục `data\`. File `.qc_token` và `.cvat_login.xml` chứa thông tin riêng của máy bạn, xóa khi không dùng.
- Project demo trên CVAT: xóa `cuboid-qc-demo` trong giao diện CVAT.
