# Guideline cho pilot N2-04C (QC cuboid 3D)

Pilot dùng **3D Cuboid Annotation Guideline V1** (file `3D_Cuboid_Annotation_Guideline_V1.docx`), cộng với các điểm riêng dưới đây.
Hai điều khác với công việc gán nhãn thường:

- Task pilot là **rà soát và sửa** nhãn có sẵn, không vẽ từ đầu.
- Reviewer tự động chấm bằng cách **so với nhãn gốc của nuScenes**.

Chỗ nào file này nói khác guideline V1, làm theo file này.

## 1. Task pilot là gì
- Mỗi task là một cảnh nuScenes, khoảng 40 frame (cách nhau 0,5 s), có 26–128 track thuộc 8 class của guideline.
- Nhãn đã có sẵn và **phần lớn là đúng**. Một số box đã bị chèn lỗi. Việc của bạn là tìm và sửa các box đó mà không làm hỏng box đúng.
- Các loại lỗi có thể gặp:

| Lỗi | Dấu hiệu | Cách sửa |
|---|---|---|
| Hướng ngược | Mũi tên đỏ chỉ ngược đầu xe hoặc ngược hướng chạy, thường chỉ ở vài frame của một track | Xoay box 180° ở các frame đó |
| Sai kích thước | Box to hoặc nhỏ hơn hẳn vật, hoặc khác hẳn các frame khác của cùng track | Chỉnh L/W/H cho khớp điểm và khớp các frame còn lại của track |
| Lệch vị trí | Box lệch khỏi đám điểm của vật | Kéo box về bao trọn điểm, đáy chạm đất |
| Box trùng | Hai box chồng lên cùng một vật, một box hơi lệch khỏi đám điểm | Xóa box thừa: box không thuộc track liền mạch (chọn box rồi tua frame trước và sau: box thừa không đi theo vật). Xóa nhầm box gốc thì cả hai đều bị tính sai |
| Box ma | Box ở chỗ trống: không có điểm, không có vật nào ở frame trước và sau | Xóa cả track |

**Tool QC không kiểm lỗi lệch vị trí.** Cả hai nhóm đều phải tự tìm lỗi này bằng mắt.

## 2. Điểm khác guideline V1 (quan trọng)
Nhãn gốc nuScenes theo quy ước khác guideline V1 ở vài chỗ. Nếu "sửa cho đúng guideline" những box này, reviewer sẽ tính là **làm hỏng box đúng** và trả task về.

- **Không xóa box chỉ vì nằm ngoài phạm vi khoảng cách.** nuScenes gán nhãn xa hơn 50 m, 40 m, 30 m.
- **Không bật Outside cho box đúng.** Reviewer coi box Outside như box đã bị xóa.
- **Không xóa box chỉ vì ít điểm hoặc không có điểm LiDAR,** nếu box nằm trên quỹ đạo của một vật thật ở frame trước hoặc sau (ví dụ bị che). Chỉ xóa box ma.
- **Xe đạp, xe máy có người:** nuScenes có thể để người và xe thành hai box riêng. Giữ nguyên, không gộp, không xóa box người.
- **Không chỉnh kích thước cho khớp bảng tham chiếu** nếu box đã khớp điểm. Kích thước thật của nuScenes có thể nằm ngoài bảng.
- **Reviewer không chấm** các mục sau, nên không cần tốn thời gian:
  - vẽ thêm object bị sót;
  - đổi class;
  - sửa thuộc tính Occluded.

  Box vẽ thêm không bị trừ điểm, nhưng cũng không được tính.

## 3. Reviewer chấm thế nào
Lệnh `review` so từng box với nhãn đúng bằng **IoU 3D có hướng**. Box lệch hướng quá 90° bị tính IoU bằng 0.

| Box | Đạt khi |
|---|---|
| Box bị chèn lỗi (hướng, kích thước, vị trí) | IoU với nhãn đúng ≥ 0,7 |
| Box vốn đúng | Không bị làm hỏng: IoU ≥ 0,5 |
| Box trùng, box ma | Đã bị xóa |

Kết quả chỉ báo **còn bao nhiêu box sai**, không chỉ ra box nào.

## 4. Case không chắc
- Guideline V1 bảo đưa case khó cho mentor. Trong pilot thì **giữ nguyên box** và ghi lại task, frame, ID kèm lý do.
- Nhóm tool ghi vào ô ghi chú của panel. Nhóm baseline ghi ra giấy.
- Gửi các ghi chú này cho người chạy pilot sau khi làm xong. Không hỏi người khác trong lúc làm.

## 5. Checklist trước khi nộp
- [ ] Đã tua hết mọi frame, xem ở các view Top, Side, Front.
- [ ] Mũi tên đỏ đúng hướng ở mọi frame của mỗi xe.
- [ ] Không còn hai box chồng lên một vật, không còn box ở chỗ trống.
- [ ] Kích thước của một track không nhảy giữa các frame.
- [ ] Không xóa hoặc bật Outside cho box nào chỉ vì nó xa hoặc ít điểm.
- [ ] Đã lưu bằng **Ctrl+S** trước khi chạy `review`.
