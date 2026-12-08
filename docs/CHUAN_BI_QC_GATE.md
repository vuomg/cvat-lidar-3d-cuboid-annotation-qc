# Đối chiếu bản "Định hướng lại N2-04C" với code, và việc cần chuẩn bị

Nguồn: `REORIENTATION_N2_04C.html` (bản nháp 03/12/2026, do AI viết theo ý một thành viên, tác giả chưa kiểm hết). Đối chiếu ngày 05/12/2026.

## 1. Đề xuất chính
Chuyển trọng tâm từ extension sang **QC Gate phía backend**: chạy sau khi annotator nộp, trước reviewer; ra quyết định `AUTO_RETURN` / `NEED_REVIEW` / `PASS` và báo cáo HTML.
Phù hợp với góp ý của mentor và sơ đồ ở [`QUY_TRINH.md`](QUY_TRINH.md), [`KE_HOACH.md`](KE_HOACH.md). **Mentor chưa duyệt.**

## 2. Những chỗ cần sửa trong bản nháp trước khi gửi mentor
| Bản nháp viết | Thực tế |
|---|---|
| "Quy trình chuẩn 6 bước" | Không ghi nguồn. Nên dẫn nguồn trong `KE_HOACH.md` và gọi là quy trình đề xuất |
| Cờ ERROR "độ chính xác cao", tự động trả về | **Chưa đo precision.** Mới xem tay 3 cờ. Giai đoạn đầu chỉ nên `NEED_REVIEW`; bật `AUTO_RETURN` theo từng rule sau khi đo |
| "~85% mã giữ nguyên" | Con số không có cách tính |
| Extension bám DOM của CVAT | Đúng một phần: dữ liệu đọc qua REST API; chỉ phần nhảy frame / chọn đối tượng dùng DOM |
| Chỉ số 2: "bắt buộc" Oriented IoU | Là lựa chọn của nhóm, đề chỉ ghi "IoU 3D" |

## 3. Năm lỗi kỹ thuật bản nháp nêu
| # | Lỗi | Kết quả đối chiếu |
|---|---|---|
| 1 | `qc.analyze()` không lọc checker bị tắt; CLI chạy mặc định | **Đúng một phần.** Server, extension và đường CVAT có lọc (`cvat/runner.py`). CLI `core/qc.py` không nạp bộ luật nên chạy mọi checker. Chưa sửa: đổi mặc định sẽ đổi số đã công bố |
| 2 | `ego_pose` khóa theo tên frame | **Đúng, nặng.** 6 cảnh demo đều đặt tên `000000.pcd`...; server demo chỉ nạp một `meta.json`. Job của cảnh khác nhận sai ego pose, cờ hướng ngược không tin được. Chưa sửa |
| 3 | Lỗi cấy không khớp bộ luật `n2_04c` | **Đúng, nặng hơn bản nháp ghi.** 6 cảnh có 11 lỗi dịch box (`offset_car` 6, `offset_pedestrian` 5) trên 46, trong khi `n2_04c` tắt `BOX_OFFSET`. Reviewer của pilot vẫn đòi sửa. Chưa sửa: cần chọn cách |
| 4 | Viewer tìm "voi" thay vì "với" | **Đúng. Đã sửa**, có test |
| 5a | Gợi ý xóa box trùng bị ghi đè | **Đúng. Đã sửa**, có test |
| 5b | Job có `start_frame > 0` mất ego pose | **Chưa tái hiện được.** Server và `check_job` đã đệm tên frame theo `start_frame` |

## 4. Việc phải xong trước khi chạy pilot
1. Ego pose theo từng cảnh (lỗi 2): gắn `meta.json` theo job/task thay vì một file chung.
2. Lỗi dịch box (lỗi 3), chọn một: (a) bỏ lỗi dịch box khỏi cảnh pilot, giữ đúng 4 rule; (b) bật `BOX_OFFSET` cho pilot và nói rõ là mở rộng ngoài đề.
3. Tạo lại task pilot sau hai bước trên. Task đã tạo trước đây không dùng để lấy số.

## 5. QC Gate tối thiểu (làm sau khi mentor đồng ý)
- Đầu vào: job CVAT (REST, như `cvat/check_job.py`) + `meta.json` của đúng cảnh.
- Đầu ra: quyết định + bảng cờ theo rule + báo cáo HTML.
- Kích hoạt: chạy tay bằng một lệnh trước; webhook `update:job` sau.
- Không tự đổi stage hay sửa nhãn trong bản đầu.

## 6. Câu hỏi gửi mentor
> Anh ơi, nhóm định đặt QC thành một bước tự động phía backend sau khi nộp bài, trước reviewer; extension chỉ là phụ. Giai đoạn đầu tool chỉ gắn cờ cho reviewer, chưa tự trả bài. Hướng này đúng ý anh chưa ạ?

## 7. Đã làm sau bản đối chiếu (05/12/2026)
Lỗi 2 và 3 đã xử lý cho pilot (meta gộp, tên frame có tiền tố cảnh; chọn phương án a). Gate tối thiểu: `cuboidqc/cvat/gate.py`. Xem [`DEMO.md`](DEMO.md).
