# Kịch bản thuyết trình và demo: Demo Day N2-04C

Đi kèm `slides_N2-04C_demoday.pptx` (9 slide). Tổng thời lượng gợi ý **khoảng 9 phút**: 6 phút nói + 3 phút demo trực tiếp,
chưa tính hỏi đáp. Nếu ban tổ chức cho ít thời gian hơn, xem mục "Bản rút gọn" ở cuối.

Quy ước: **[Slide N]** là lúc chuyển slide, *(nghiêng)* là thao tác, còn lại là lời nói. Không cần đọc thuộc lòng,
chỉ cần giữ đúng ý chính và **đúng con số**.

---

## 0. Chuẩn bị trước giờ lên (làm xong trước 30 phút)

| Việc | Cách kiểm |
|---|---|
| CVAT chạy ở `http://localhost:8080`, đã đăng nhập sẵn trong Chrome | Mở được trang Jobs, không bị đòi đăng nhập |
| Job demo `cuboid-qc-demo` (scene-0103, 40 frame, 1558 cuboid, 7 lỗi cài sẵn), hiện là job 51 | `python -m cuboidqc.cvat.setup --demo demo/scene-0103` nếu chưa có |
| Server QC kèm ego pose của demo | `docker compose -f docker-compose.yml -f docker-compose.scene0103.yml up -d --no-build` |
| Extension đã nạp, Tùy chọn → **Kiểm tra kết nối** | "Kết nối tốt. Server QC phiên bản …" |
| **Chạy QC một lần trước** để point cloud vào cache | Lần đầu mất vài giây chuyển 22 MB; lúc demo sẽ nhanh |
| Ghi lại con số thật của lần chạy thử | `demo/README.md` ghi "1558 cuboid, 43 bị cờ"; nói đúng con số máy bạn hiện ra |
| Chọn sẵn 4 cờ để bấm (frame 7, 2, 38, 28) và 1 cờ để Báo nhầm | Ghi số frame và #ID ra giấy |
| Tab sẵn: (1) slide, (2) job CVAT, panel QC đang **đóng** | Phóng to trình duyệt 125–150% cho khán giả dễ đọc |
| Phương án dự phòng: video quay màn hình demo (hoặc ảnh chụp panel) | Để trong `data/browser_test/`, mở được không cần mạng |
| Tắt thông báo hệ thống, sạc pin, tắt Wi-Fi nếu không cần | CVAT và server đều chạy local, không cần internet |

Lưu job trong CVAT (Ctrl+S) trước khi bấm Chạy QC: tool chỉ đọc phần đã lưu.

---

## 1. Kịch bản nói theo từng slide

### [Slide 1] Mở đầu: QC cuboid 3D cho CVAT (~20 giây)

> Chào thầy cô và các bạn. Nhóm T70, đề tài N2-04C.
> Nhóm làm một extension kiểm tra box 3D trên point cloud LiDAR **ngay trong CVAT**,
> để người gán nhãn tự sửa lỗi **trước khi** bài tới tay reviewer.

### [Slide 2] Box 3D sai theo những cách khó thấy bằng mắt (~50 giây)

> Đây là bốn loại lỗi mà đề bài nêu, vẽ từ point cloud thật của một cảnh nuScenes. Đỏ là box sai, xanh là box đúng.
> - **Quay ngược**: đầu xe chỉ về phía đuôi. Nhìn từ trên xuống, box vẫn nằm đúng chỗ, rất khó thấy.
> - **Sai kích thước**: ô tô bị kéo dài gấp 1,9 lần.
> - **Vẽ trùng**: hai box cho cùng một xe.
> - **Box rỗng**: không có điểm LiDAR nào bên trong.
>
> Các lỗi này do nhóm chèn vào để đo. Một cảnh này có hơn **1.500 box**. Soát từng cái bằng mắt thì rất dễ lọt.

### [Slide 3] Lỗi lọt tới reviewer thì bài quay lại (~40 giây)

> Quy trình hiện nay: gán nhãn, nộp, reviewer soát. Còn lỗi thì trả lại, thêm một vòng.
> Đề tài đo bằng hai thứ: **số vòng trả lại** và **IoU 3D** so với nhãn chuẩn.
> Và theo tài liệu của CVAT, chế độ Review không áp dụng cho task 3D, còn chấm chất lượng tự động bằng ground truth chỉ hỗ trợ 2D.
> Tức là ở bước này, với 3D, người làm đang không có công cụ nào.

### [Slide 4] Bấm Chạy QC, nhận danh sách box cần xem lại (~40 giây)

> Giải pháp của nhóm: extension thêm một nút QC vào trang job. Bấm **Chạy QC**, vài giây sau panel liệt kê các box bị cờ, kèm lý do.
> Ba điểm chính:
> 1. Kiểm đúng **4 lỗi của đề**: ít điểm LiDAR, kích thước theo class, box chồng nhau, hướng ngược chiều chạy.
> 2. **Chỉ tới đúng chỗ**: bấm một cờ, CVAT mở đúng frame và chọn đúng box.
> 3. **Người quyết định**: sửa trong CVAT, hoặc bấm Báo nhầm kèm ghi chú cho lead. Tool không tự sửa hay xoá box.
>    Nhóm từng thử cho tool tự áp gợi ý và thấy nó làm hỏng cả box đúng, nên đã bỏ.
>
> Giờ nhóm demo trực tiếp.

*(Chuyển sang tab CVAT. Xem mục 2.)*

### [Slide 5] Chạy ngay trên máy của người dùng (~40 giây)

*(Quay lại slide sau demo.)*

> Vừa rồi là ba phần ghép lại: CVAT giữ nhãn và point cloud; extension trên Chrome hoặc Edge đọc job **bằng phiên đăng nhập sẵn có**;
> server QC viết bằng Python chạy trong Docker, chỉ mở ở `127.0.0.1`, cổng 1836.
> Ba cam kết: point cloud và nhãn **không gửi ra dịch vụ ngoài**; extension **không lưu mật khẩu hay token** CVAT;
> server QC **không có quyền** vào CVAT, chỉ nhận nhãn và trả về cờ.

### [Slide 6] Bắt 49/49 lỗi chèn thuộc 4 loại của đề (~50 giây)

> Để đo, nhóm chèn lỗi có đáp án vào **8 cảnh nuScenes, 323 frame**, rồi cho tool quét.
> Bốn loại của đề bắt đủ **49 trên 49**: hướng ngược 18/18, kích thước sai 15/15, box trùng 8/8, box rỗng 8/8.
> Trên hơn mười nghìn box gốc, **2%** bị cờ, tức 162 box. Đây là mức trần của báo nhầm.
> Một cảnh khoảng 40 frame quét mất **khoảng 5 giây** trên máy cá nhân.
>
> Nhóm nói rõ: lỗi chèn ở mức rõ, và ngưỡng ít điểm được chỉnh trên chính các cảnh này, nên con số có thể **lạc quan**.

### [Slide 7] Chỗ tool còn sót (~50 giây)

> Và đây là chỗ tool chưa làm được.
> - Kích thước sai càng nhẹ càng khó bắt: lệch 15% thì không bắt được, lệch 30% chỉ bắt 19%.
> - Box lệch vị trí nằm ngoài 4 kiểm tra của đề, kiểm tra riêng cho nó đang tắt, nên **sót 9 trên 15**.
> - Hướng lệch 120 độ chỉ bắt **37%**; lệch 90 độ không bắt được; từ 135 độ trở lên thì bắt hết.
> - Quan trọng nhất: **chưa có người gán nhãn thật nào dùng thử**. Nên nhóm chưa biết tool giảm được bao nhiêu vòng trả lại.

### [Slide 8] Việc tiếp theo là đo với người thật (~50 giây)

> Vì vậy bước tiếp theo là đo với người thật, theo thứ tự:
> 1. **Pilot 4 người, 8 cảnh**: mỗi cảnh làm tay và làm có tool, đo số vòng trả lại và IoU 3D. Bộ công cụ pilot đã sẵn, chưa chạy.
> 2. **Duyệt tay 80 đến 100 cờ** để biết precision của từng kiểm tra, rồi chỉnh ngưỡng những kiểm tra hay báo nhầm.
> 3. **Tự chạy QC khi nộp bài**, nhưng chỉ tự trả bài với kiểm tra đã đủ tin cậy.
> 4. Chuyển sang **dữ liệu và guideline khác**, ví dụ VinFast với hệ trục và bảng kích thước riêng, và đo lại trên dữ liệu đó.

### [Slide 9] Hỏi đáp (~15 giây)

> Tóm lại: **tool chỉ ra box cần xem lại, người gán nhãn quyết định sửa hay không.**
> Mã nguồn và tài liệu ở GitHub trên màn hình. Nhóm xin nhận câu hỏi.

---

## 2. Kịch bản demo trực tiếp (tối đa 3 phút, chèn giữa slide 4 và slide 5)

Job demo: **scene-0103** (`demo/scene-0103`), 40 frame, **1558 cuboid**, 7 lỗi cài sẵn thuộc 4 kiểm tra của đề.
Link job: `http://localhost:8080/tasks/43/jobs/51`. Kết quả đúng khi chạy luật mặc định: **43 bị cờ**.

Demo phải cho khán giả thấy đủ 6 điểm cốt lõi, theo đúng thứ tự:

1. Nằm ngay trong CVAT, chỉ cần **một nút**.
2. Dữ liệu **ở lại trên máy**: đọc bằng phiên đăng nhập sẵn có, server chạy local.
3. Bắt đủ **4 loại lỗi của đề**.
4. Bấm cờ thì **nhảy đúng frame, chọn đúng box**.
5. **Người quyết định**: tool không sửa hay xoá box, người làm có thể Báo nhầm.
6. **Lead nhận lại** danh sách cờ và các lần báo nhầm.

| Thời điểm | Thao tác | Lời nói (điểm cốt lõi) |
|---|---|---|
| 0:00–0:15 | Ở tab job, chỉ nút tròn **QC** | "Đây là một job 3D trong CVAT: cảnh nuScenes 40 frame, hơn 1.500 cuboid, nhóm đã cài sẵn 7 lỗi. Extension chỉ thêm đúng nút này." **(1)** |
| 0:15–0:35 | Bấm **QC** → **Chạy QC** | "Extension đọc nhãn và point cloud bằng phiên đăng nhập của tôi, gửi sang server QC chạy ngay trên máy này. Không có dữ liệu nào ra ngoài." **(2)** |
| 0:35–0:50 | Chỉ dòng tóm tắt và 4 ô số liệu | "Vài giây: 1558 cuboid, 43 bị cờ *(đọc số thật trên màn hình)*. Bốn ô: lỗi cần sửa, cảnh báo, báo nhầm, phần trăm box có cờ." |
| 0:50–1:10 | Bấm cờ **hướng ngược** ở frame 7 | "Bấm một cờ: CVAT nhảy tới đúng frame, chọn đúng box, không tải lại trang. Đầu xe này đang chỉ ngược chiều xe chạy. Nhìn từ trên xuống thì gần như không thấy." **(3)(4)** |
| 1:10–1:25 | Bấm cờ **kích thước** ô tô ở frame 2 | "Ô tô này bị kéo dài gần gấp đôi so với kích thước thường của class." **(3)** |
| 1:25–1:40 | Bấm cờ **box trùng** ở frame 38 | "Hai box cho cùng một vật." **(3)** |
| 1:40–1:55 | Bấm cờ **ít điểm LiDAR** ở frame 28 | "Box này không có vật: không có điểm LiDAR nào bên trong. Như vậy đủ 4 loại lỗi của đề." **(3)** |
| 1:55–2:25 | Chọn một cờ trên nhãn gốc nuScenes, bấm **Báo nhầm**, gõ "xe tải nhỏ, kích thước đúng" | "Tool không sửa hay xoá box. Người làm thấy cờ sai thì bấm Báo nhầm, ghi lý do. Dòng bị gạch, không chặn bước nộp." **(5)** |
| 2:25–2:45 | Mở tab **Báo cáo**, chỉ nút **Lưu log .csv** | "Lead nhận lại danh sách cờ và các lần báo nhầm, để biết kiểm tra nào hay báo sai mà chỉnh ngưỡng." **(6)** |
| 2:45–3:00 | Đóng panel, quay lại slide | "Tóm lại: một nút, dữ liệu không rời máy, đủ 4 lỗi của đề, bấm là tới đúng box, người làm quyết định." |

Ghi chú khi demo:
- Khi tập, **ghi #ID của 4 cờ cần bấm ra giấy** (frame 7, 2, 38, 28) và chọn sẵn một cờ trên nhãn gốc để Báo nhầm.
  Khi demo, bấm chip lọc nếu khó tìm, nhưng không giải thích bộ lọc để tiết kiệm thời gian.
- Không demo phần sửa box rồi chạy lại: xoay hay chỉnh box mất nhiều thời gian trên sân khấu. Có người hỏi thì trả lời bằng lời.
- Không mở mục **Thiếu box** (đang thử nghiệm, ngoài 4 lỗi của đề) và tab **Luật**, trừ khi có người hỏi.
- Bị chậm thì bỏ bước 1:25–1:40 (box trùng), chỉ nói "box trùng và box rỗng cũng có cờ tương tự".

### Nếu demo trục trặc

| Sự cố | Xử lý tại chỗ |
|---|---|
| Không thấy nút QC | F5 trang job (extension vừa nạp lại thì phải tải lại trang) |
| Panel báo không kết nối server | `docker compose ps`; nếu tắt thì chạy lại lệnh server ở mục 0. Đừng sửa quá 30 giây trên sân khấu |
| Có cảnh báo "bỏ qua kiểm tra hướng ngược" | Server đang chạy thiếu `docker-compose.scene0103.yml` (không có ego pose) |
| Chạy QC chậm | Lần đầu phải nạp point cloud; nói "lần đầu nạp 22 MB point cloud, các lần sau dùng cache" |
| Mọi thứ khác | Chuyển sang video dự phòng: "Để tiết kiệm thời gian, nhóm chiếu bản quay sẵn của đúng các bước này." |

---

## 3. Chuẩn bị hỏi đáp

| Câu hỏi có thể gặp | Ý trả lời (dựa trên số liệu trong repo) |
|---|---|
| Sao không để tool tự sửa luôn? | Nhóm đã thử tự áp gợi ý; nó làm hỏng cả box đúng. Báo nhầm 2% nghĩa là tự sửa sẽ phá box đúng ở mức đó. Nên người quyết định. |
| 49/49 có phải quá đẹp? | Đúng, nhóm tự nói là có thể lạc quan: lỗi chèn ở mức rõ, ngưỡng ít điểm chỉnh trên chính các cảnh này. Lỗi nhẹ thì sót (slide 7). Cần pilot và duyệt tay cờ để có precision thật. |
| Báo nhầm 2% là nhiều hay ít? | 162/10.464 box gốc bị cờ; đó là **mức trần**, vì một số box gốc nuScenes có thể thật sự đáng xem lại. Chưa duyệt tay nên chưa có precision từng kiểm tra; đó là bước 2 của slide 8. |
| Kiểm tra hướng ngược làm thế nào? | So hướng box với chiều chạy của vật qua các frame, cần ego pose. Dữ liệu thô trong CVAT không có ego pose, nên cần file `meta.json` hoặc nhãn ở toạ độ global; thiếu thì tool bỏ qua kiểm tra này và báo rõ. |
| Ngưỡng kích thước lấy ở đâu? Dùng cho dữ liệu khác được không? | Profile kích thước và số điểm theo class lấy từ nuScenes. Dữ liệu khác (ví dụ VinFast) phải tính lại từ nhãn đã duyệt và đo lại; đã ghi trong định hướng. |
| Dữ liệu có bị gửi ra ngoài không? | Không. Server QC chỉ mở ở 127.0.0.1, không có quyền vào CVAT; extension đọc bằng phiên đăng nhập sẵn có, không lưu mật khẩu/token. |
| Chạy với CVAT bản khác / CVAT cloud được không? | Đã kiểm trên CVAT 2.81.1. Bản khác đổi giao diện thì nhảy frame tự chuyển sang link `?frame=`, còn tự chọn đối tượng có thể không chạy (huy hiệu #ID vẫn dùng để tìm tay). |
| Sao chưa có số với người thật? | Bộ công cụ pilot đã sẵn (hướng dẫn, mẫu log, gộp kết quả), chưa chạy. Đây là việc đầu tiên tiếp theo. |
| Box lệch vị trí thì sao? | Ngoài 4 lỗi của đề; kiểm tra riêng đang tắt nên sót 9/15. Reviewer vẫn phải soát vị trí. |
| Nhanh cỡ nào? | ~5 giây cho một cảnh ~40 frame trên máy cá nhân, sau lần nạp point cloud đầu tiên. |
| Cài đặt có khó không? | Ba việc: chạy server QC bằng một lệnh Docker, nạp extension (Load unpacked), bấm Kiểm tra kết nối. Không cần token, không sửa cấu hình project CVAT. Hướng dẫn: [SETUP.md](../SETUP.md) mục 3. |

Nguyên tắc khi trả lời: **không hứa con số chưa đo.** Chưa biết thì nói "nhóm chưa đo, đó nằm trong kế hoạch pilot".

---

## 4. Bản rút gọn (nếu chỉ có ~5 phút)

- Slide 1 → 2 → 4 (gộp ý slide 3 vào một câu: "CVAT chưa có review và chấm tự động cho 3D").
- Demo 90 giây theo mục 2: chạy QC (0:15–0:50), cờ hướng ngược (0:50–1:10), Báo nhầm (1:55–2:25).
- Slide 6 (chỉ đọc 49/49, 2%, ~5 giây, câu "có thể lạc quan") → slide 7 (chỉ câu "chưa có người dùng thật") → slide 8 (chỉ bước pilot) → slide 9.
- Bỏ slide 5; nếu có người hỏi về dữ liệu thì trả lời bằng ý của slide 5.

## 5. Phân vai gợi ý (nếu nhiều người lên)

| Người | Phần |
|---|---|
| Người 1 | Slide 1–3 (bài toán) |
| Người 2 | Slide 4 + demo (một người vừa nói vừa thao tác, người khác không chạm máy) |
| Người 3 | Slide 5–8 (kiến trúc, kết quả, giới hạn, định hướng) |
| Cả nhóm | Hỏi đáp; người 2 trả lời câu kỹ thuật về extension, người 3 về số liệu |

## 6. Quay video demo (cũng là video dự phòng)

Quay đúng kịch bản 3 phút ở mục 2, một lượt liền, có tiếng nói. Video lưu vào `data/browser_test/` (đã nằm trong `.gitignore`, không commit).

**Chuẩn bị (5 phút)**
- Server QC đang chạy, extension đã nạp, **đã Chạy QC một lần** để point cloud vào cache; lúc quay sẽ không phải chờ.
- Bấm **Xóa đánh dấu** ở tab Báo cáo để xoá lần Báo nhầm lúc tập, rồi **đóng panel QC**.
- Mở job ở frame 0, Chrome toàn màn hình (F11), phóng to 125%. Chỉ để một tab, tắt thông báo (Focus assist / Do not disturb).
- Ghi #ID của 4 cờ (frame 7, 2, 38, 28) và cờ định Báo nhầm ra giấy để cạnh máy.
- Cắm mic hoặc tai nghe có mic, thử nói một câu và nghe lại.

**Công cụ quay trên Windows 11** (chọn một)

| Công cụ | Cách quay | Ghi chú |
|---|---|---|
| Snipping Tool | `Win+Shift+R`, kéo chọn vùng cửa sổ Chrome, bật mic, bấm **Start** | Gọn nhất. Lưu bằng `Ctrl+S` thành `.mp4` |
| Xbox Game Bar | Bấm vào Chrome, `Win+Alt+R` để bắt đầu/dừng, `Win+Alt+M` bật/tắt mic | Chỉ quay một cửa sổ; file nằm ở `Videos\Captures` |
| OBS Studio | Nguồn *Window Capture* (Chrome) + *Audio Input* (mic), 1920×1080, 30 fps | Muốn chèn slide hoặc cắt ghép sau thì dùng cái này |

**Khi quay**
- Đếm thầm 2 giây rồi mới nói câu đầu; cuối video giữ màn hình 2 giây rồi mới dừng, để dễ cắt.
- Rê chuột chậm và dừng con trỏ trên chỗ đang nói (nút QC, ô số liệu, box được chọn) khoảng 1 giây.
- Nói đúng con số đang hiện trên màn hình, không đọc thuộc số trong tài liệu.
- Lỡ nói vấp thì dừng 2 giây rồi nói lại câu đó, cắt sau. Quá 3 phút 15 giây thì quay lại và bỏ bước box trùng.

**Xem lại trước khi dùng**: chữ trong panel đọc được khi xem toàn màn hình, nghe rõ tiếng, thấy rõ CVAT nhảy frame và chọn box,
không lộ thông tin riêng (thanh dấu trang, tên tài khoản khác, thông báo hệ thống).
