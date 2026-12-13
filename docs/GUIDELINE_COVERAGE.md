# Đối chiếu tool với "3D Cuboid Annotation Guideline V1"

Nguồn: `3D_Cuboid_Annotation_Guideline_V1.docx` (CVAT 3D, 8 class, chuỗi 20/40 frame cách 0,5 s). Bảng dưới đối chiếu từng hạng mục
**reviewer kiểm** (mục 7 của guideline) với checker của tool. "Đã kiểm chứng" nghĩa là có test; **chưa có số liệu nào đo trên nhãn thật
của nhóm**, nên đây là độ phủ luật chứ không phải độ chính xác.

| Hạng mục reviewer (mục 7) | Luật trong guideline | Checker | Trạng thái |
|---|---|---|---|
| Taxonomy & Completeness | Đúng 8 class, đúng tên | Adapter chỉ nhận 8 label của guideline, label khác (trừ `QC_SUGGESTION`) bị bỏ qua | Một phần: không cảnh báo label lạ |
| | Không bỏ sót object trong phạm vi (Vehicle ≤50 m, Pedestrian/Two_wheels ≤40 m, Barrier ≤30 m) | `OUT_OF_SCOPE` chỉ bắt **ngược lại** (box nằm ngoài phạm vi, lẽ ra phải Outside). **Box bị bỏ sót thì tool không biết** | Không phủ (box thiếu) |
| Cuboid Accuracy | Bao trọn điểm LiDAR, không quá rộng | `BOX_OFFSET`, `LOW_LIDAR_PTS` | Có, precision thấp (cần người duyệt) |
| | Đáy box chạm đường, không lơ lửng / chìm | `BOX_GROUND`: độ cao mặt đất của từng frame **tự ước lượng từ point cloud** (không tin z thiết lập), rồi so với đáy box qua các điểm đất quanh box; lệch > 0,3 m cảnh báo, > 1,0 m lỗi | Mới. Ngưỡng là của tool, chưa kiểm chứng. Bỏ qua (và nói rõ) khi thiếu điểm đất, mặt đất không phẳng, hoặc mặt đất thật nằm ngoài khung nhìn |
| | Khớp Top / Side / Front, sai số ±5% (Vehicle), ±10% (Pedestrian, Two_wheels, Barrier) | Sai số này chỉ dùng làm biên của `BAD_SIZE`; không đo được lệch so với box "đúng" khi không có GT | Một phần |
| Heading & Yaw | Mũi tên đỏ chỉ đầu xe / hướng chuyển động; không ngược 180° | `HEADING_REVERSED` (cần ego pose, xe chạy ≥1,5 m/s) | Có |
| | Yaw đổi mượt, không nhảy giữa các keyframe | `YAW_JUMP` (≥60° cảnh báo, ≥150° lỗi; kiểm được cả xe đứng yên) | Mới, ngưỡng 60°/150° là của tool |
| Size Consistency | L, W, H giữ nguyên trong track, ±5% mỗi chiều, lấy từ keyframe chuẩn (ít bị che, dày điểm, gần LiDAR nhất) | `TRACK_SIZE_DRIFT`: **keyframe chuẩn là mốc**, các frame còn lại phải khớp nó (lệch >10% là ERROR). Nếu đa số frame lệch thì chỉ cảnh báo WARNING kèm nhắc kiểm lại mốc, không báo chính mốc là sai | Mới. Ngoại lệ (mở cửa, bốc dỡ hàng...) tool không nhận ra, người quyết |
| | Kích thước nằm trong bảng tham chiếu 4.3 | `BAD_SIZE` chỉ xét **keyframe chuẩn** của track (cấu hình `BAD_SIZE_REFERENCE_ONLY`); frame khác lệch thì đã có `TRACK_SIZE_DRIFT`. Track chỉ có 1 keyframe hoặc không có số điểm vẫn xét từng box | Mới |
| Track ID & Nội suy | Che ≤6 keyframe giữ ID; >6 thì kết thúc track, tạo track mới | `LONG_OCCLUSION` (chỉ chạy khi có thuộc tính `occluded`) | Mới |
| | Nội suy không lệch khỏi điểm; quỹ đạo hợp lý theo vận tốc 0,5 s | `BOX_OFFSET` cho phần lệch điểm. Kiểm tra vận tốc (`IMPLAUSIBLE_MOTION`) **đã bỏ**: 0 cờ trên 10.464 box của 8 cảnh pilot khi bật mọi luật | Có (lệch điểm) / bỏ (vận tốc) |
| | Không tái sử dụng track_id | — | **Chưa làm** |
| Consistency | Các annotator thống nhất | Không thuộc phạm vi tool (cần đồng thuận giữa người) | Không phủ |
| Escalation | Case chưa có luật đưa mentor | Không thuộc phạm vi tool | Không phủ |

Ngoài ra, mục 2.1 nói người ngồi trên xe nằm **trong** box `Two_wheels`: `OVERLAP` coi cặp `Pedestrian` chồng `Two_wheels` là lỗi
(đặt `RIDER_INSIDE_BOX = false` để quay lại quy ước nuScenes, nơi xe và người là hai box).

## Quy ước đã suy ra (cần mentor hoặc dữ liệu CVAT thật xác nhận)
1. **Barrier:** guideline ghi "hướng của Barrier lấy theo bề ngang". Tôi hiểu là yaw chạy theo cạnh **ngắn**, nên cạnh dài (Length 1,0–3,0 trong bảng)
   là chiều ngang hướng (`w` của tool, `sy` của CVAT). Khớp nuScenes (barrier `w`≈2,07 m, `l`≈0,64 m). Nếu nhóm vẽ ngược, mọi barrier sẽ bị cờ `BAD_SIZE`.
2. **Mũi tên đỏ = +x của cuboid CVAT:** vẫn là giả định (xem `CVAT_CALIBRATION.md`).
3. **Bus:** gộp buýt thường và buýt nối toa thành một khoảng (L 10,0–18,5 m), vì guideline chỉ có một class `Bus`.
4. **Bảng 4.3 là khoảng tham chiếu**, tool dùng nó làm khoảng chấp nhận (cộng ±5%/±10%). Xe hợp lệ nhưng ngoài bảng sẽ bị cờ; người quyết định.

## Ảnh hưởng của việc chuyển sang bảng guideline
- Kích thước nuScenes **không theo** bảng này (ví dụ buýt rộng ~2,9 m so với 2,5–2,6 m, box của nuScenes rộng hơn vật thật). Trên nuScenes Mini, `BAD_SIZE`
  tăng từ 693 lên 2598 dòng. Số này **không** nói nhãn nuScenes sai, chỉ nói nhãn nuScenes khác quy ước guideline.
- `OUT_OF_SCOPE` cờ 4133 box nuScenes vì nuScenes gán nhãn xa hơn phạm vi guideline; `LONG_OCCLUSION` cờ 7 track trên demo.
- Vì vậy: `configs/profile.json` và `configs/config.json` (mặc định) là **theo guideline**, dùng cho dữ liệu của nhóm. Demo và đánh giá trên nuScenes dùng
  `configs/profile_nuscenes.json` và `configs/config_nuscenes.json` (kích thước theo thống kê nuScenes, người và xe là hai box) để tái lập các số đã đo.

## Bộ luật mặc định = chỉ luật của guideline (29/11/2026)
Bộ luật `vinfast_test` ("Test data VinFast", trước đây `guideline_v1`) chỉ bật các checker mà guideline nêu rõ và tool kiểm được bằng số liệu của guideline:
`BAD_SIZE` (bảng 4.3), `TRACK_SIZE_DRIFT` (khóa ±5%), `OUT_OF_SCOPE` (50/40/30 m), `LONG_OCCLUSION` (> 6 keyframe), `HEADING_REVERSED`
(không ngược 180°, cần ego pose). Bốn checker còn lại **tắt sẵn** vì ngưỡng do tool tự đặt hoặc không có trong guideline:
`YAW_JUMP`, `OVERLAP`, `BOX_OFFSET` (guideline nêu nguyên tắc, không cho số) và `LOW_LIDAR_PTS` (không có trong guideline); kiểm tra thiếu box
(`MISSING_BOX`) cũng tắt. Bật lại từng cái trong form "Luật đang áp dụng".
Trạng thái tắt sẵn không tính là "đã chỉnh"; mã luật khác nhau giữa hai bộ.

**Khóa kích thước theo class:** guideline 4.1 khóa ±5% cho mọi track và chừa ngoại lệ theo tình huống (người ngồi/cúi, xe mở cửa...), nên mặc định
khóa **mọi class**; cờ chỉ là tham khảo, người duyệt bỏ qua khi rơi vào ngoại lệ. Công tắc "Chỉ khóa kích thước cho vật cứng" (tắt sẵn) bỏ qua
người và xe 2 bánh nếu cờ ở người đi bộ quá nhiều.

## Rà lại với docx (29/11/2026)
**Đã kiểm bằng script:** 16 dòng bảng 4.3 trong docx, lấy hợp theo class, khớp 100% với `configs/guideline.json` (8/8 class, cả L, W, H).

**Guideline tự mâu thuẫn, cần mentor chốt:**
- Mục 4.2 (bảng "Kết thúc") ghi che **>= 6 frames** thì kết thúc track, nhưng mục 3.1, 4.2 (đoạn văn) và 7 ghi che **≤ 6 keyframe giữ ID, > 6 thì kết thúc**. Tool theo "> 6" (`MAX_OCCLUDED_FRAMES = 6`). Nếu mentor chọn ">= 6" thì đổi thành 5 trong form luật.
- Bảng 4.3 ghi là "để tham chiếu khi không biết vẽ kích thước", point cloud và camera là bằng chứng chính, nhưng mục 7 lại bảo reviewer kiểm kích thước "nằm trong bảng". Tool coi bảng là khoảng chấp nhận (cảnh báo khi ngoài, lỗi khi ngoài hơn 1,5 lần).

**Chưa phủ (tool không kiểm):**
- `occluded` và `outside` không cùng bật (mục 6).
- Quy tắc 15–20% thể tích cuboid quan sát được thì phải vẽ (mục 3).
- Label lạ ngoài 8 class (adapter chỉ bỏ qua, không cảnh báo).
- Đáy box chạm đất, `track_id` không tái sử dụng (đã ghi ở bảng trên).

**Giới hạn khi dùng trên CVAT thật:** job CVAT không có ego pose, nên `HEADING_REVERSED` **không chạy được** (cần vận tốc theo tọa độ global). Hướng lỗi trước đây: tool vẫn chạy hai checker này trên tọa độ ego, khiến xe đứng yên bị báo "chạy ngược" (job 2876 báo 56 lỗi giả). Đã sửa: không có ego pose thì bỏ qua checker này và nói rõ trong cảnh báo. `YAW_JUMP` vẫn chạy (xoay xe thu giữa hai keyframe thường nhỏ hơn ngưỡng 60°).

## Đã xác minh từ ảnh trong docx (29/11/2026)
- **Ảnh "Kích thước khóa theo track":** frame thưa điểm lấy kích thước từ frame dày điểm (trước/sau). Vì vậy tool coi keyframe chuẩn là mốc.
- **Ảnh "Heading đúng/ngược 180°":** mũi tên đỏ nằm dọc cạnh dài (Length) và chỉ theo hướng xe chạy. Khớp giả định cạnh `sx` (Length) dọc theo +x của cuboid CVAT.
- **Ảnh Barrier trên CVAT:** mũi tên đỏ vuông góc với cạnh dài của rào, nên cạnh dài nằm ngang hướng. Khớp quy ước đã suy ra (hoán đổi w/l cho Barrier). Đã khớp ảnh, nhưng vẫn nên để mentor xác nhận.
- **Sơ đồ trục cảm biến (ảnh 1):** là sơ đồ kiểu nuScenes (LiDAR: x sang phải xe, y về phía trước). Dữ liệu VinFast của nhóm có thể quy ước trục khác. Tool chỉ dùng tâm/kích thước/yaw của cuboid CVAT và khoảng cách đến xe, **không** dựa vào trục LiDAR, nên không bị ảnh hưởng, **trừ khi** nạp ego pose (`--meta`): khi đó cần khai báo đúng quy ước trục (`yaw_offset`, `yaw_sign` trong `CVAT_CALIBRATION.md`). Chưa có ego pose VinFast để kiểm.
- Dữ liệu và số đo nuScenes (bộ luật `n2_04c`) chỉ để tái lập kết quả đã công bố và để thử tool, **không** dùng để suy ra chất lượng của dữ liệu VinFast.

## Hệ tọa độ cảm biến (có thiết lập)
Mỗi bộ luật mang một hệ tọa độ mặc định, chỉnh được trong form "Luật đang áp dụng": **VF LiDAR** (`vinfast_test`: gốc ở tâm LiDAR 40 tia trên nóc,
x trái, y sau, z lên, mũi xe hướng **-y**, mặt đất z ≈ -1,72 m, theo slide "Mỗi bộ dữ liệu chọn gốc và trục riêng", guideline Bài 5) và **nuScenes ego** (`n2_04c`).
Thiết lập "mũi xe hướng về trục" chỉ dùng để xoay vị trí và hướng về hệ xe (x về phía trước) **trước khi ghép ego pose**; vì vậy nó chỉ ảnh hưởng
`HEADING_REVERSED` khi job có ego pose. Nếu đặt sai, xe đỗ ven đường có thể bị báo "hướng ngược" (đã có test tái hiện). Điểm LiDAR, `BOX_OFFSET`,
khoảng cách, kích thước và yaw nhảy giữ nguyên hệ cảm biến. Độ cao mặt đất (z) chỉ là mốc dự phòng cho `BOX_GROUND` (mặc định tự ước lượng từ point cloud). Trên job 2876, mốc VF -1,72 m trong slide không khớp: đáy box nằm ở z≈-2,9; tool báo z ước lượng khác thiết lập để bạn sửa.
**Chưa kiểm** trên dữ liệu VinFast thật (cần ego pose thật và một xe có đầu xe rõ).

## Bằng chứng thật đầu tiên (job 2876)
Cờ `BAD_SIZE` trên đối tượng #13 ("Bus" dài 4,53 m, rộng 1,92 m, cao 1,44 m) **đúng**: người gán nhãn xác nhận đã gán nhầm class (đó là Car).
Đây mới là **một mẫu**, chưa đủ để nói độ chính xác chung. Gợi ý sửa cho trường hợp này là "kiểm tra lại class" (không kéo box về kích thước xe buýt).

## Cờ báo nhầm đã biết (job 2876)
- **`BOX_OFFSET` trên xe đậu sát tường (#7 Truck, frame 86):** tool đề nghị dịch box 1,8 m vì vị trí đó "chứa 514 điểm thay vì 242", nhưng thêm vào là điểm của tường. Người gán nhãn đã kiểm bằng mắt: box không lệch. Đã sửa: bỏ qua đề nghị dịch khi vị trí đề nghị nằm dưới một kết cấu cao hơn nóc box (từ 15 điểm trở lên) mà vị trí hiện tại thì không.
- **`BOX_GROUND` báo "chìm 0,5 m" cho box nằm đúng đất:** mốc z thiết lập (-1,72 m theo slide) sai với dữ liệu thật (mặt đất ≈ -2,9 m), nên điểm tạp bị nhận là mặt đất. Đã sửa: tự ước lượng z mặt đất từ point cloud và bỏ qua khi mặt đất thật nằm ngoài khung nhìn.
- **Cờ đúng:** `BAD_SIZE` trên #13 (gán nhầm Car thành Bus).
