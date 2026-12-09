# Hướng dẫn làm task pilot (dành cho thành viên A1–A4)

Bạn rà soát và sửa nhãn cuboid 3D trên CVAT cho một số cảnh nuScenes đã được chèn sẵn lỗi.
Mỗi task thuộc một trong hai nhóm:

- **baseline**: tự rà bằng mắt, **không** dùng tool QC.
- **tool**: rà như baseline, rồi dùng panel QC trong CVAT để tìm lỗi trước khi nộp.

Mỗi cảnh bạn chỉ gặp **một lần**. Người chạy pilot gửi cho bạn danh sách task kèm link. Tên task có dạng
`pilot3|scene-0655|A1|baseline`: tên cảnh, mã người làm, nhóm.

## Quy định
- Chỉ mở task của mình. Không trao đổi với người khác về vị trí lỗi hay cách sửa cho tới khi cả nhóm làm xong.
- Làm theo guideline V1. Tool chỉ kiểm 4 loại lỗi; các lỗi khác bạn vẫn phải tự tìm.
- Khi làm task baseline thì **tắt extension** (`edge://extensions`, tắt công tắc *Cuboid QC cho CVAT*).
- Mỗi task nên làm liền một lượt. Thời gian được tính từ lúc bấm giờ tới lúc nộp.

## Chuẩn bị (một lần)
1. Đăng nhập CVAT `http://localhost:8080` trong Edge.
2. Cài extension: `edge://extensions` → bật **Developer mode** → **Load unpacked** → chọn thư mục `extension\` của repo.
   Nếu panel báo thiếu token, nhờ người chạy pilot dán giúp.
3. Mở PowerShell ở thư mục repo. Các lệnh bên dưới đều chạy ở đây.

## Làm một task baseline
1. Mở link task. **Bấm giờ ngay**:
   ```powershell
   python -m cuboidqc.evaluation.pilot_kit start --task "<tên task>"
   ```
   Nếu quên bước này, task sẽ không có số thời gian.
2. Rà từng frame, sửa hoặc xóa box sai bằng mắt.
3. Lưu trong CVAT (**Ctrl+S**), rồi nộp:
   ```powershell
   python -m cuboidqc.evaluation.pilot_kit review --task "<tên task>"
   ```
4. Đọc kết quả nộp (xem mục [Khi nộp](#khi-nộp)).

## Làm một task tool
1. Bật lại extension. Mở link task và **bấm giờ** bằng `start` như task baseline.
2. Rà và sửa bằng mắt như task baseline.
3. Bấm nút **QC** ở góc dưới phải để mở panel, rồi bấm **Chạy QC**.
4. Xem tab **Kết quả**:
   - Ô **Lỗi cần sửa** cho biết còn bao nhiêu cờ mức Lỗi. Bấm vào ô đó để chỉ xem mức Lỗi.
   - Bấm vào một dòng để CVAT nhảy tới đúng frame và chọn đúng box.
   - Nút **‹ Trước** / **Sau ›**, hoặc phím **K** / **J**, để đi qua từng cờ.
5. Với mỗi cờ:
   - **Lỗi thật**: tự sửa hoặc xóa box trong CVAT. Tool **không sửa hộ**.
   - **Cờ sai**: bấm **Báo nhầm** và ghi ngắn lý do vào ô ghi chú.
6. Lưu (**Ctrl+S**), bấm **Chạy lại QC**. Lặp lại tới khi không còn cờ mức Lỗi, trừ các cờ đã Báo nhầm.
   Cờ mức Cảnh báo nên xem, không bắt buộc phải hết.
7. Nộp bằng `review` như task baseline.
8. Nếu có Báo nhầm hoặc ghi chú: bấm **Gửi lead** (mở tab **Báo cáo**) → **Lưu log (.csv)**.
   Gửi file CSV vừa tải về cho người chạy pilot, kèm tên task.

Không bấm **Xóa đánh dấu** trong tab Báo cáo: nút này xóa hết Báo nhầm và ghi chú của job.
Tab **Luật** để nguyên, không chỉnh.

## Khi nộp
Lệnh `review` in ra một trong hai kết quả:

- **NHẬN**: task xong. Không cần làm gì thêm.
- **TRẢ LẠI, còn N box sai**: reviewer chỉ cho biết số box còn sai, không chỉ ra box nào. Tìm và sửa tiếp, Ctrl+S, rồi nộp lại bằng `review`.

Mọi lần nộp đều được ghi lại, nên **chỉ nộp khi bạn nghĩ đã xong**, không nộp để thử.

## Khi gặp sự cố
| Hiện tượng | Cách xử lý |
|---|---|
| Panel báo "Server QC chưa chạy" | Báo người chạy pilot bật server. |
| Panel báo "Token sai hoặc chưa dán" | Nhờ người chạy pilot dán token vào Tùy chọn của extension. |
| Bấm dòng mà CVAT không nhảy tới box | Tự tìm theo frame và ID ghi trên dòng đó. |
| Lỡ làm hỏng nhãn, muốn làm lại từ đầu | Báo người chạy pilot. Đừng tự chạy `reset`: lệnh này xóa hết chỉnh sửa và thời gian của task. |
| Quên bấm giờ | Bấm `start` ngay khi nhớ ra và báo người chạy pilot giờ bạn thật sự bắt đầu. |
