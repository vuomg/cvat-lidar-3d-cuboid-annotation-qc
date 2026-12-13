# Extension "Cuboid QC cho CVAT"

Nút **QC** ngay trong trang job CVAT 3D: kiểm tra chất lượng cuboid, xem danh sách lỗi, nhảy tới đối tượng, đánh dấu cờ báo nhầm kèm ghi chú cho lead. **Không sửa hay xoá box nào**; ghi duy nhất là nút **Thêm box vào CVAT** ở mục thiếu box (thêm track mới sau khi xác nhận). Gồm hai phần:

```
Trang CVAT (extension)  ──nhãn + point cloud──►  server QC (máy bạn, 127.0.0.1)
   đọc bằng phiên đăng nhập của bạn      ◄── danh sách lỗi ──  chạy các checker
```

- **Extension** đọc nhãn và point cloud của job bằng **phiên đăng nhập sẵn có trong trình duyệt** (không cần mật khẩu hay
  token CVAT), và gửi sang server local. Chỉ ghi vào CVAT khi bạn bấm **Thêm box vào CVAT**.
- **Server** (`cuboidqc/server/app.py`, chạy bằng `scripts/run_server.py`) chỉ tính toán. Không có thông tin đăng nhập CVAT.

## Cài đặt
1. Chạy server (trong thư mục dự án):
   ```powershell
   docker compose up -d --build
   ```
   Bản Docker mặc định chạy **không token** (`--no-auth`) và **không có ego pose**, nên bỏ qua kiểm tra hướng ngược (xem "Giới hạn").
   Cách chạy có ego pose hoặc không qua Docker: [SETUP.md](../SETUP.md) mục 3.1.
2. Mở `chrome://extensions` (hoặc `edge://extensions`), bật **Developer mode**, bấm **Load unpacked**, chọn thư mục `extension`.
3. Mở **Tùy chọn** của extension, (chỉ khi server yêu cầu token thì dán token), bấm **Kiểm tra kết nối**.
4. Mở một job CVAT 3D: góc dưới phải có nút **QC** (kéo được). Khi panel đóng, số đỏ trên nút là số lỗi còn phải sửa.

Extension chạy trên `http://localhost/*`, `http://127.0.0.1/*`, `https://cvat.edufun.ai/*`, `https://app.cvat.ai/*`
(giống `cvat-pointcloud-tweaker`). Muốn thêm domain, sửa `content_scripts.matches` trong `manifest.json`.

## Sử dụng
Panel có 3 tab: **Kết quả**, **Báo cáo**, **Luật**.

| Khu vực | Việc làm |
|---|---|
| **Chạy QC** (nút chính) | Đọc job, nạp point cloud (lần đầu; sau đó dùng cache của server), chạy kiểm tra, hiện danh sách lỗi. Chỉ đọc, không ghi gì. Nút phụ **Gửi lead** mở tab Báo cáo |
| Dải hướng dẫn | Bước 1: còn N lỗi phải sửa hoặc Báo nhầm. Bước 2: hết lỗi, soát box thiếu rồi nộp. Rê chuột để xem đủ quy trình |
| 4 ô số liệu | Lỗi cần sửa, Cảnh báo, Báo nhầm, % box có cờ. Bấm ô Lỗi / Cảnh báo để lọc, ô Báo nhầm để mở Báo cáo |
| Hàng lọc | Chip theo loại cờ (kèm số). Lọc theo mức độ bằng ô **Lỗi cần sửa** / **Cảnh báo** ở trên. Khi đang lọc có dòng "Đang lọc" và nút **Bỏ lọc** |
| Danh sách lỗi | Gom theo **Đối tượng** (mặc định) hoặc **Frame**. Huy hiệu **#23** là **ID đối tượng ở danh sách bên phải của CVAT**. Vạch trái: đỏ = lỗi, vàng = cảnh báo, tím = đã báo nhầm hết |
| Bấm vào một lỗi | Nhảy tới **frame** đó, rồi **cuộn danh sách bên phải của CVAT tới đúng đối tượng và chọn nó**. Không tải lại trang. Bấm tiêu đề "Frame N" để chỉ nhảy frame. **Trước / Sau** hoặc phím **J / K** (khi con trỏ ở trong panel) |
| **Báo nhầm** | Đánh dấu cờ sai, ghi lý do cho lead. Dòng bị gạch, không còn chặn bước nộp |
| Mục **Thiếu box** (huy hiệu **+**, nhãn **Thử nghiệm**) | Tính năng thử nghiệm. Nhiều detector cùng thấy một vật nhưng chưa có box. Bấm: nhảy tới frame, báo vị trí (x; y) và hiện khung nhìn từ trên xuống 24×24 m quanh chỗ đó (điểm LiDAR tô theo độ cao, box model đề xuất nét đứt, box đã gán màu xám, xe màu xanh lá). Có vật thì bấm **Thêm box … vào CVAT** (server dựng track cho cả nhóm và chạy QC trên nó, luôn gồm 4 kiểm tra của đề dù đang tắt trong thẻ Luật; có Lỗi thì không cho thêm; xác nhận thì thêm track rồi tải lại trang, **lưu job trước**) hoặc tự vẽ, rồi chạy lại QC; không có vật thì **Báo nhầm**. Chỉ có khi server chạy kèm `--detections` |
| Tab **Báo cáo** | Gửi lead (**Lưu log .csv**, Sao chép JSON, Lưu nhật ký, Xóa đánh dấu), bảng theo loại cờ (số lượng và tỉ lệ báo nhầm), lịch sử các lần chạy QC lấy từ nhật ký của trình duyệt |
| Tab **Luật** | Bộ luật, bật/tắt từng kiểm tra, ngưỡng. Lưu trên server, dùng chung |

Panel kéo được ở thanh tiêu đề, đổi cỡ ở góc dưới phải (rộng 300–760 px), nhấp đúp tiêu đề để về mặc định.
Phím trong panel không kích hoạt phím tắt của CVAT, trừ Ctrl/Cmd + phím (ví dụ Ctrl+S) và Delete khi không ở trong ô nhập.

**Hãy lưu (Ctrl+S) mọi thay đổi chưa lưu trước khi chạy QC**: extension đọc nhãn từ server CVAT, không thấy phần chưa lưu.

## Yêu cầu về project CVAT
Không cần cấu hình thêm: extension đọc nhãn và point cloud (ghi duy nhất: thêm track mới khi bấm Thêm box), không cần label `QC_SUGGESTION` hay thuộc tính `qc_issue` / `qc_note`.
Extension **không** sửa box và không sửa cấu hình label của project: chỉ liệt kê lỗi, người gán quyết định.

## Bảo mật
- Server chỉ lắng nghe `127.0.0.1`. Có token (`X-QC-Token`) hoặc chế độ máy cá nhân `--no-auth` (header riêng của extension + kiểm `Host` + từ chối `Origin` của trang web; không chặn được chương trình khác trên cùng máy). Không bật CORS nên trang web khác không đọc được phản hồi.
- Service worker chỉ cho phép gọi `/health`, `/rules`, `/frames`, `/qc`, `/propose`, `/view` của server QC; content script không gọi được URL tùy ý.
- Extension không lưu hay gửi mật khẩu/token CVAT. Token của server QC lưu trong `chrome.storage.local`.
- `--allow-origin` của server chỉ dành cho thử nghiệm; extension không cần.

## Giới hạn đã biết
- **Kiểm tra hướng ngược cần ego pose.** Dữ liệu thô trong CVAT không có. Cách có: `--meta <meta.json>` (theo tên frame; demo có sẵn),
  hoặc `--coords global` nếu nhãn và point cloud đã ở hệ tọa độ global (kèm `--frame-dt` giây giữa hai frame).
  Không có thì bỏ qua checker này và hiện cảnh báo.
- **Profile tham chiếu lấy từ nuScenes** (`profile.json`): kích thước và số điểm kỳ vọng theo class. Với dữ liệu của nhóm
  nên tính lại từ nhãn đã duyệt, nếu không có thể lệch (ví dụ barrier).
- **Job bắt đầu từ frame > 0** được xử lý bằng cách đệm tên frame, nhưng **chưa thử trên CVAT thật** (job demo bắt đầu từ 0).
- **ID #N** là số CVAT tự đánh khi tải job: `1 + vị trí` trong danh sách [tags, shapes, tracks] theo thứ tự API trả về (đã kiểm chứng
  CVAT 2.81.1: khớp 36/36 mục). Vì shapes đứng trước tracks, **thêm/xóa cuboid gợi ý làm đổi ID của các track**; extension tính lại ID từ
  annotation hiện tại mỗi lần tải trang hoặc chạy QC, nên chỉ lệch nếu bạn thêm/xóa đối tượng *sau khi tải trang* (khi đó tải lại trang).
- **Nhảy frame** đặt giá trị vào ô chọn frame của CVAT (`.cvat-player-frame-selector`); **chọn đối tượng** cuộn danh sách ảo bên phải
  (tìm nhị phân theo ID) rồi mô phỏng rê chuột lên mục đó. Cả hai dựa vào cấu trúc giao diện CVAT 2.81.1; nếu bản CVAT khác đổi cấu trúc,
  nhảy frame tự chuyển sang liên kết `?frame=…` (tải lại trang), còn chọn đối tượng sẽ không có tác dụng (huy hiệu ID vẫn dùng được để tìm tay).
- Kết quả QC lưu trong `sessionStorage` của tab (chỉ danh sách lỗi, khoảng vài KB). Sau khi tải lại trang, kết quả cũ được khôi phục; bấm "Chạy lại QC" để cập nhật.
- Sau khi **nạp lại hoặc cập nhật extension**, trang CVAT đang mở phải tải lại (F5); nếu không bảng sẽ báo "Extension vừa được nạp lại".
- Mỗi lần nạp lần đầu phải chuyển toàn bộ point cloud (demo: 41 frame, 22 MB) qua máy; các lần sau dùng cache.
- Số điểm LiDAR được tính lại từ point cloud, nên **không phụ thuộc** `num_lidar_pts` của nuScenes.
- **Thiếu box** cần kết quả detector tính sẵn (`scripts/run_detectors.ps1`, chạy trên nuScenes thô) và `meta.json` có `sample_token`
  của từng frame. Job không khớp frame nào thì panel báo bỏ qua kiểm tra này. Mục thiếu box không có đối tượng CVAT nên không tự chọn được và CVAT không căn camera tới đó (khung nhìn trong panel thay cho việc này);
  khi đồng bộ (box bị xóa) mục này không bị bỏ, chạy lại QC mới biết đã thêm box chưa.

## Kiểm thử
```powershell
node --test extension/test/lib.test.js extension/test/syntax.test.js   # logic thuần (URL, base64, nạp frame, ID đối tượng, log, số liệu tổng quan) + cú pháp
python -W error::ResourceWarning -m unittest discover -s tests          # gồm test cho server QC
python tests\mutation_check.py                                          # đột biến cả Python và JS, test phải bắt hết
```
Số test hiện tại ghi trong `CLAUDE.md`. Giao diện panel không có test tự động trong ba bộ trên; kiểm bằng trình duyệt (xem mục dưới).

### Đã kiểm chứng đầu-cuối (trong trang CVAT thật, ở chế độ thử nghiệm: không qua service worker)
Nạp `lib.js` + `content.js` vào trang job 38 của CVAT 2.81.1, gọi server thật: đọc 1.142 cuboid, **tự lấy 41 frame `.pcd` từ CVAT**
(`/api/jobs/{id}/data?type=frame&quality=original&number=N`), server trả 22 cờ (đúng với kết quả CLI trên cùng job), 5,5 giây, không cảnh báo.

### Chưa kiểm chứng: cần bạn thử thủ công khi đã nạp extension thật
Các phần dưới đây phụ thuộc môi trường trình duyệt mà tôi không điều khiển được (nạp extension vào Chrome/Edge của bạn):
- [ ] Nạp extension (Load unpacked) không báo lỗi; nút **QC** xuất hiện ở trang job, **không** xuất hiện ở trang danh sách task.
- [ ] Trang Tùy chọn: **Kiểm tra kết nối** báo "Kết nối tốt"; nhập sai token thì báo "TOKEN SAI".
- [ ] **Chạy QC** qua service worker (không phải chế độ thử nghiệm) cho cùng kết quả như CLI.
- [ ] Trên CVAT dùng HTTPS (ví dụ `cvat.edufun.ai`): service worker gọi được `http://127.0.0.1:1836` (không bị chặn).
- [x] Bấm một lỗi trong danh sách: nhảy đúng frame và chọn đúng đối tượng (đã thử trong Chrome với 3 lỗi: #23, #46, #32).
- [ ] Mục **Thiếu box** hiện huy hiệu **+**, bấm vào nhảy đúng frame, hiện vị trí và khung nhìn (box nét đứt nằm giữa, trùng cụm điểm); sau khi thêm box và chạy lại QC thì mục biến mất.
- [ ] **Thêm box vào CVAT** (chỉ trên project `cuboid-qc-demo`): QC box đề xuất hiện đúng; xác nhận thì CVAT nhận lệnh ghi (không lỗi 403 CSRF),
  trang tải lại và track mới hiện đúng chỗ, đúng label, kích thước cố định, kết thúc sau frame cuối của nhóm; Chạy QC lại thì nhóm đó biến mất.
