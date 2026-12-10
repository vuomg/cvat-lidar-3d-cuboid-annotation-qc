# Demo: tool QC quét so với đáp án (GT)

Sinh bởi `python -m cuboidqc.evaluation.scan_vs_gt`. Dữ liệu: 8 cảnh nuScenes v1.0-mini dùng cho pilot (323 frame, 10464 box), đã chèn lỗi có đáp án. Tool chạy đúng đường phân tích của extension (server QC, bộ luật `n2_04c`, point cloud thật), không cần CVAT.

## Kết quả chính

| Chỉ số | Giá trị |
|---|---|
| Lỗi chèn thuộc 4 kiểm tra của đề, tool bắt được | **49/49 (100%)** |
| Tất cả lỗi chèn (kể cả box lệch vị trí) | 49/64 (77%) |
| Lỗi có cờ nhưng khác loại kỳ vọng | 6 |
| Lỗi bỏ sót | 9 |
| Cờ trên box nuScenes gốc (không chèn lỗi) | 162 / 10464 box (2%) |
| Thời gian quét (máy này) | 41.1 s cho 8 cảnh, ~5.1 s/cảnh |

## Theo loại lỗi chèn

| Loại lỗi | Kiểm tra kỳ vọng | Số lỗi | Bắt đúng | Có cờ, khác loại | Bỏ sót |
|---|---|---|---|---|---|
| Hướng ngược 180° | HEADING_REVERSED | 18 | 18 | 0 | 0 |
| Kích thước sai (xe) | BAD_SIZE | 8 | 8 | 0 | 0 |
| Kích thước sai (người) | BAD_SIZE | 7 | 7 | 0 | 0 |
| Box lệch vị trí (xe) | BOX_OFFSET | 8 | 0 | 2 | 6 |
| Box lệch vị trí (người) | BOX_OFFSET | 7 | 0 | 4 | 3 |
| Box trùng | OVERLAP | 8 | 8 | 0 | 0 |
| Box ma (không có điểm) | LOW_LIDAR_PTS | 8 | 8 | 0 | 0 |

Box lệch vị trí kỳ vọng `BOX_OFFSET`, kiểm tra này **tắt** trong bộ luật `n2_04c` (ngoài 4 kiểm tra của đề), nên tool không hứa bắt loại này; nếu có cờ là nhờ kiểm tra khác (thường là ít điểm LiDAR). Người duyệt vẫn phải tự soát vị trí box.

## Theo cảnh

| Cảnh | Frame | Track | Box | Lỗi chèn | Bắt đúng | Bỏ sót | Cờ trên box gốc | Thời gian |
|---|---|---|---|---|---|---|---|---|
| scene-0061 | 39 | 128 | 2249 | 6 | 4 | 2 | 49 | 1.7 s |
| scene-0103 | 40 | 111 | 1558 | 9 | 7 | 2 | 35 | 2.8 s |
| scene-0553 | 41 | 36 | 1142 | 9 | 7 | 0 | 4 | 5.8 s |
| scene-0655 | 41 | 115 | 1631 | 9 | 7 | 2 | 10 | 8.7 s |
| scene-0757 | 41 | 26 | 464 | 7 | 6 | 1 | 25 | 3.5 s |
| scene-0796 | 40 | 47 | 443 | 9 | 7 | 1 | 6 | 2.0 s |
| scene-0916 | 41 | 96 | 2194 | 6 | 4 | 1 | 31 | 12.3 s |
| scene-1100 | 40 | 32 | 783 | 9 | 7 | 0 | 2 | 4.2 s |

## Từng lỗi chèn

| Cảnh | Loại lỗi | Track | Frame | Class | Chèn gì | Kỳ vọng | Tool gắn cờ | Kết quả |
|---|---|---|---|---|---|---|---|---|
| scene-0061 | Kích thước sai (người) | bbd6c47a | 15 | Pedestrian | kich thuoc x1.7 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0061 | Kích thước sai (xe) | 56a71c20 | 31 | Car | chieu dai x1.9 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0061 | Box lệch vị trí (xe) | c1958768 | 16 | Car | dich ngang 1.6 m | BOX_OFFSET | – | ❌ bỏ sót |
| scene-0061 | Box lệch vị trí (người) | 71603dd1 | 18 | Pedestrian | dich ngang 1.3 m | BOX_OFFSET | – | ❌ bỏ sót |
| scene-0061 | Box trùng | dup04 | 29 | Car | box trung, dich 0.4 chieu dai | OVERLAP | OVERLAP | ✅ bắt đúng |
| scene-0061 | Box ma (không có điểm) | ghost05 | 28 | Car | box dat noi khong co diem | LOW_LIDAR_PTS | LOW_LIDAR_PTS | ✅ bắt đúng |
| scene-0103 | Hướng ngược 180° | f3995943 | 7 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0103 | Hướng ngược 180° | f3995943 | 8 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0103 | Hướng ngược 180° | f3995943 | 9 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0103 | Kích thước sai (người) | e147a4c0 | 14 | Pedestrian | kich thuoc x1.7 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0103 | Kích thước sai (xe) | 200c440c | 2 | Car | chieu dai x1.9 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0103 | Box lệch vị trí (xe) | eaaf6076 | 34 | Car | dich ngang 1.6 m | BOX_OFFSET | – | ❌ bỏ sót |
| scene-0103 | Box lệch vị trí (người) | fa107c6d | 6 | Pedestrian | dich ngang 1.3 m | BOX_OFFSET | – | ❌ bỏ sót |
| scene-0103 | Box trùng | dup07 | 38 | Car | box trung, dich 0.4 chieu dai | OVERLAP | OVERLAP | ✅ bắt đúng |
| scene-0103 | Box ma (không có điểm) | ghost08 | 28 | Car | box dat noi khong co diem | LOW_LIDAR_PTS | LOW_LIDAR_PTS | ✅ bắt đúng |
| scene-0553 | Hướng ngược 180° | f442a98a | 14 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0553 | Hướng ngược 180° | f442a98a | 15 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0553 | Hướng ngược 180° | f442a98a | 16 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0553 | Kích thước sai (người) | afd09737 | 15 | Pedestrian | kich thuoc x1.7 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0553 | Kích thước sai (xe) | d2583621 | 23 | Car | chieu dai x1.9 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0553 | Box lệch vị trí (xe) | 6ae762f1 | 2 | Car | dich ngang 1.6 m | BOX_OFFSET | OVERLAP | ⚠️ có cờ, khác loại |
| scene-0553 | Box lệch vị trí (người) | b61b72a5 | 39 | Pedestrian | dich ngang 1.3 m | BOX_OFFSET | LOW_LIDAR_PTS | ⚠️ có cờ, khác loại |
| scene-0553 | Box trùng | dup07 | 24 | Car | box trung, dich 0.4 chieu dai | OVERLAP | OVERLAP | ✅ bắt đúng |
| scene-0553 | Box ma (không có điểm) | ghost08 | 7 | Car | box dat noi khong co diem | LOW_LIDAR_PTS | LOW_LIDAR_PTS | ✅ bắt đúng |
| scene-0655 | Hướng ngược 180° | 212c5180 | 10 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0655 | Hướng ngược 180° | 212c5180 | 11 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0655 | Hướng ngược 180° | 212c5180 | 12 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0655 | Kích thước sai (người) | 99d539b6 | 23 | Pedestrian | kich thuoc x1.7 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0655 | Kích thước sai (xe) | 94b33ce3 | 25 | Car | chieu dai x1.9 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0655 | Box lệch vị trí (xe) | cbdf0fdd | 17 | Car | dich ngang 1.6 m | BOX_OFFSET | – | ❌ bỏ sót |
| scene-0655 | Box lệch vị trí (người) | fe199544 | 16 | Pedestrian | dich ngang 1.3 m | BOX_OFFSET | – | ❌ bỏ sót |
| scene-0655 | Box trùng | dup07 | 3 | Car | box trung, dich 0.4 chieu dai | OVERLAP | OVERLAP | ✅ bắt đúng |
| scene-0655 | Box ma (không có điểm) | ghost08 | 14 | Car | box dat noi khong co diem | LOW_LIDAR_PTS | LOW_LIDAR_PTS | ✅ bắt đúng |
| scene-0757 | Hướng ngược 180° | dbac6d80 | 13 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0757 | Hướng ngược 180° | dbac6d80 | 14 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0757 | Hướng ngược 180° | dbac6d80 | 15 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0757 | Kích thước sai (xe) | 38798e42 | 29 | Car | chieu dai x1.9 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0757 | Box lệch vị trí (xe) | 11ae2169 | 34 | Car | dich ngang 1.6 m | BOX_OFFSET | – | ❌ bỏ sót |
| scene-0757 | Box trùng | dup05 | 15 | Car | box trung, dich 0.4 chieu dai | OVERLAP | OVERLAP | ✅ bắt đúng |
| scene-0757 | Box ma (không có điểm) | ghost06 | 26 | Car | box dat noi khong co diem | LOW_LIDAR_PTS | LOW_LIDAR_PTS | ✅ bắt đúng |
| scene-0796 | Hướng ngược 180° | 69385845 | 25 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0796 | Hướng ngược 180° | 69385845 | 26 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0796 | Hướng ngược 180° | 69385845 | 27 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-0796 | Kích thước sai (người) | 3684709d | 1 | Pedestrian | kich thuoc x1.7 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0796 | Kích thước sai (xe) | bbee7858 | 30 | Car | chieu dai x1.9 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0796 | Box lệch vị trí (xe) | 3c988d7c | 13 | Car | dich ngang 1.6 m | BOX_OFFSET | – | ❌ bỏ sót |
| scene-0796 | Box lệch vị trí (người) | 56937459 | 3 | Pedestrian | dich ngang 1.3 m | BOX_OFFSET | OVERLAP | ⚠️ có cờ, khác loại |
| scene-0796 | Box trùng | dup07 | 36 | Car | box trung, dich 0.4 chieu dai | OVERLAP | OVERLAP | ✅ bắt đúng |
| scene-0796 | Box ma (không có điểm) | ghost08 | 21 | Car | box dat noi khong co diem | LOW_LIDAR_PTS | LOW_LIDAR_PTS | ✅ bắt đúng |
| scene-0916 | Kích thước sai (người) | 6f6934f0 | 1 | Pedestrian | kich thuoc x1.7 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0916 | Kích thước sai (xe) | 720ca55c | 25 | Car | chieu dai x1.9 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-0916 | Box lệch vị trí (xe) | 63510eb8 | 35 | Car | dich ngang 1.6 m | BOX_OFFSET | – | ❌ bỏ sót |
| scene-0916 | Box lệch vị trí (người) | c8fcea5c | 14 | Pedestrian | dich ngang 1.3 m | BOX_OFFSET | LOW_LIDAR_PTS | ⚠️ có cờ, khác loại |
| scene-0916 | Box trùng | dup04 | 24 | Car | box trung, dich 0.4 chieu dai | OVERLAP | OVERLAP | ✅ bắt đúng |
| scene-0916 | Box ma (không có điểm) | ghost05 | 34 | Car | box dat noi khong co diem | LOW_LIDAR_PTS | LOW_LIDAR_PTS | ✅ bắt đúng |
| scene-1100 | Hướng ngược 180° | 88b7a3d6 | 0 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-1100 | Hướng ngược 180° | 88b7a3d6 | 1 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-1100 | Hướng ngược 180° | 88b7a3d6 | 2 | Car | lat yaw 180 do | HEADING_REVERSED | HEADING_REVERSED | ✅ bắt đúng |
| scene-1100 | Kích thước sai (người) | baa84e90 | 11 | Pedestrian | kich thuoc x1.7 | BAD_SIZE | BAD_SIZE | ✅ bắt đúng |
| scene-1100 | Kích thước sai (xe) | 7028b220 | 17 | Car | chieu dai x1.9 | BAD_SIZE | BAD_SIZE, OVERLAP | ✅ bắt đúng |
| scene-1100 | Box lệch vị trí (xe) | 246622de | 15 | Car | dich ngang 1.6 m | BOX_OFFSET | LOW_LIDAR_PTS | ⚠️ có cờ, khác loại |
| scene-1100 | Box lệch vị trí (người) | 7c7ea451 | 21 | Pedestrian | dich ngang 1.3 m | BOX_OFFSET | LOW_LIDAR_PTS, OVERLAP | ⚠️ có cờ, khác loại |
| scene-1100 | Box trùng | dup07 | 37 | Car | box trung, dich 0.4 chieu dai | OVERLAP | OVERLAP | ✅ bắt đúng |
| scene-1100 | Box ma (không có điểm) | ghost08 | 2 | Car | box dat noi khong co diem | LOW_LIDAR_PTS | LOW_LIDAR_PTS | ✅ bắt đúng |

## Cờ trên box nuScenes gốc

Box không bị chèn lỗi nhưng tool vẫn gắn cờ: 162 box. Theo kiểm tra: LOW_LIDAR_PTS 55, BAD_SIZE 55, OVERLAP 51, HEADING_REVERSED 1.
Không coi hết là báo nhầm: nhãn nuScenes gốc có thể sai thật (ví dụ box ở xa chỉ còn vài điểm LiDAR). Vì vậy tỷ lệ này là **cận trên** của báo nhầm. Người duyệt xem cờ rồi bỏ qua nếu box đúng; pilot không chấm điểm các box gốc mà người làm giữ nguyên.

| Cảnh | LOW_LIDAR_PTS | BAD_SIZE | OVERLAP | HEADING_REVERSED |
|---|---|---|---|---|
| scene-0061 | 5 | 0 | 44 | 0 |
| scene-0103 | 2 | 31 | 1 | 1 |
| scene-0553 | 3 | 0 | 1 | 0 |
| scene-0655 | 10 | 0 | 0 | 0 |
| scene-0757 | 11 | 14 | 0 | 0 |
| scene-0796 | 4 | 1 | 1 | 0 |
| scene-0916 | 20 | 9 | 2 | 0 |
| scene-1100 | 0 | 0 | 2 | 0 |

Danh sách từng box nằm trong file CSV (cột `type` = `original_box_flag`).

## Cách đọc

- **GT** = danh sách lỗi chèn (`injected.json`, hoặc `injected.key` trong gói thành viên) và box gốc nuScenes.
- **Bắt đúng**: box bị chèn lỗi có cờ đúng loại kỳ vọng. Với box trùng, cờ `OVERLAP` có thể nằm ở box gốc bị trùng thay vì box chèn; vẫn tính là bắt vì người duyệt được dẫn tới đúng chỗ.
- **Có cờ, khác loại**: tool có báo box đó nhưng bằng kiểm tra khác; người duyệt vẫn được dẫn tới box lỗi.
- Chỉ đánh giá phát hiện (tool chỉ đọc, không sửa). Chất lượng sửa của người làm được chấm riêng bằng `pilot_kit report` (IoU 3D so với gold).
- Hạn chế: lỗi chèn ở mức rõ (kích thước ×1.7–1.9, lật 180°, box ma không có điểm); lỗi nhẹ hơn khó bắt hơn, xem recall theo mức trong `docs/reports/eval_report.md`. Ngưỡng `LOW_FRAC` của `n2_04c` đã chỉnh trên chính các cảnh này, nên số bắt được có thể lạc quan so với dữ liệu mới.
