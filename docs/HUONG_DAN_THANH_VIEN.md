# Hướng dẫn làm task pilot trên máy của bạn (thành viên A1–A4)

Bạn rà soát và sửa nhãn cuboid 3D cho một số cảnh nuScenes đã được chèn sẵn lỗi, trên **CVAT chạy ở máy của bạn**.
Mỗi task thuộc một trong hai nhóm:

- **baseline**: tự rà bằng mắt, **không** dùng tool QC.
- **tool**: rà như baseline, rồi dùng panel QC trong CVAT để tìm lỗi trước khi nộp.

Mỗi cảnh bạn chỉ gặp **một lần**. Tên task có dạng `pilot3|scene-0655|A1|baseline`: tên cảnh, mã người làm, nhóm.

Người chạy pilot gửi cho bạn **một file `pilot_<mã của bạn>.zip`** (ví dụ `pilot_A1.zip`). File gồm các cảnh của bạn và file kế hoạch riêng.
Làm theo thứ tự: **Phần A** (cài đặt, một lần) → **Phần B** (làm từng task) → **Phần C** (gửi kết quả).

## Quy định
- Chỉ mở task của mình. Không trao đổi với người khác về vị trí lỗi hay cách sửa cho tới khi cả nhóm làm xong.
- **Không mở các file `injected.key`** trong `data\demo_scene-*`: đó là đáp án mà reviewer dùng để chấm.
- Làm theo [GUIDELINE_PILOT.md](GUIDELINE_PILOT.md) (guideline V1 cộng các điểm riêng của pilot). Đặc biệt: **không xóa và không bật Outside** cho box đúng chỉ vì nó xa hoặc ít điểm, vì reviewer chấm theo nhãn gốc nuScenes.
  Tool chỉ kiểm 4 loại lỗi; các lỗi khác bạn vẫn phải tự tìm.
- Khi làm task baseline thì **tắt extension** (`edge://extensions`, tắt công tắc *Cuboid QC cho CVAT*).
- Mỗi task nên làm liền một lượt. Thời gian được tính từ lúc bấm giờ tới lúc nộp.

## Phần A. Cài đặt (một lần)
Các lệnh dưới đây chạy trong **PowerShell** trên Windows.

### A1. Cài phần mềm
| Phần mềm | Ghi chú |
|---|---|
| [Git](https://git-scm.com/download/win) | Để clone repo |
| [Python 3.11](https://www.python.org/downloads/) | Khi cài, tick **Add python.exe to PATH** |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | Dùng WSL 2. Mở Docker Desktop và chờ tới khi hiện *Engine running* |
| Microsoft Edge hoặc Chrome | Để mở CVAT và chạy extension |

Kiểm tra: `git --version`, `python --version`, `docker --version` đều phải in ra số phiên bản.

### A2. Cài CVAT trên máy
```powershell
cd $HOME
git clone https://github.com/cvat-ai/cvat
cd cvat
docker compose up -d
```
Lần đầu tải image khá lâu. Khi xong, tạo tài khoản quản trị (tự đặt tên và mật khẩu):
```powershell
docker exec -it cvat_server bash -ic "python3 ~/manage.py createsuperuser"
```
Mở `http://localhost:8080` trong Edge và đăng nhập bằng tài khoản vừa tạo. Nhóm đã thử với CVAT 2.81.1.

### A3. Clone repo tool QC
```powershell
cd $HOME
git clone https://github.com/vuomg/cvat-lidar-3d-cuboid-annotation-qc.git cuboid-qc
cd cuboid-qc
pip install -r requirements.txt
```
Clone vào thư mục tên `cuboid-qc` (chữ `cuboid-qc` cuối lệnh), để tên container Docker ở bước A7 khớp với hướng dẫn.
**Từ đây trở đi, mọi lệnh đều chạy trong thư mục `cuboid-qc`.**

### A4. Giải nén gói pilot vào repo
Chép `pilot_A1.zip` vào thư mục repo, rồi (thay `A1` bằng mã của bạn):
```powershell
Expand-Archive pilot_A1.zip -DestinationPath . -Force
dir data -Name
```
Sau bước này, thư mục `data\` phải có các thư mục `demo_scene-XXXX` và file `pilot_plan_A1.csv`.

### A5. Khai tài khoản CVAT cho lệnh tạo task
```powershell
Copy-Item .env.cvat.example .env.cvat
notepad .env.cvat
```
Điền `CVAT_USER` và `CVAT_PASS` là tài khoản CVAT trên máy bạn (bước A2), rồi lưu. File này chỉ nằm trên máy bạn: không gửi cho ai và không commit.

### A6. Tạo task trên CVAT
```powershell
python -m cuboidqc.evaluation.pilot_kit setup --plan data/pilot_plan_A1.csv
```
Cuối lệnh in ra **link của từng task**. Chép các link đó lại. Lệnh chạy lại được an toàn: task đã có thì bỏ qua.

### A7. Chạy server QC
Chạy **sau** bước A6, vì `setup` tạo file `data\pilot\meta.json` mà server cần đọc:
```powershell
docker compose -f docker-compose.yml -f docker-compose.pilot.yml up -d --build --force-recreate
```
Kiểm tra: `docker ps` có dòng `cuboid-qc-qc-server-1`. Nếu lệnh báo lỗi `additional privileges requested`, chạy
`docker build -t cuboid-qc-qc-server .` rồi chạy lại lệnh trên nhưng bỏ `--build`.

### A8. Cài extension
`edge://extensions` → bật **Developer mode** → **Load unpacked** → chọn thư mục `extension` trong repo.
Không cần dán token: server pilot chạy ở chế độ máy cá nhân.
Để kiểm tra kết nối, bấm **Details** của extension → **Extension options** → **Kiểm tra kết nối**.
**Đừng bấm Chạy QC trước khi bắt đầu task**, vì như vậy là xem trước vị trí lỗi.

## Phần B. Làm từng task
Thứ tự và tên task nằm trong `data\pilot_plan_A1.csv`; link nằm trong kết quả của bước A6.

### Task baseline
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

### Task tool
1. Bật lại extension. Mở link task và **bấm giờ** bằng `start` như task baseline.
2. Rà và sửa bằng mắt như task baseline.
3. Bấm nút **QC** ở góc dưới phải để mở panel, lưu (**Ctrl+S**) rồi bấm **Chạy QC**.
4. Xem tab **Kết quả**:
   - Ô **Lỗi cần sửa** cho biết còn bao nhiêu cờ mức Lỗi. Bấm vào ô đó để chỉ xem mức Lỗi.
   - Bấm vào một dòng để CVAT nhảy tới đúng frame và chọn đúng box.
   - Nút **‹ Trước** / **Sau ›**, hoặc phím **K** / **J**, để đi qua từng cờ.
5. Với mỗi cờ:
   - **Lỗi thật**: tự sửa hoặc xóa box trong CVAT. Tool **không sửa hộ**. Muốn xóa box đang chọn: đóng panel, nhấn **Delete**, chọn **Yes**.
   - **Cờ sai**: bấm **Báo nhầm** và ghi ngắn lý do vào ô ghi chú.
6. Lưu (**Ctrl+S**), bấm **Chạy lại QC**. Lặp lại tới khi không còn cờ mức Lỗi, trừ các cờ đã Báo nhầm.
   Cờ mức Cảnh báo nên xem, không bắt buộc phải hết.
7. Nộp bằng `review` như task baseline.
8. Nếu có Báo nhầm hoặc ghi chú: bấm **Gửi lead** (mở tab **Báo cáo**) → **Lưu log (.csv)**.
   Giữ file CSV vừa tải về để gửi ở Phần C.

Không bấm **Xóa đánh dấu** trong tab Báo cáo: nút này xóa hết Báo nhầm và ghi chú của job.
Tab **Luật** để nguyên, không chỉnh.

### Khi nộp
Lệnh `review` in ra một trong hai kết quả:

- **NHAN**: task xong. Không cần làm gì thêm.
- **TRA LAI | con N box sai**: reviewer chỉ cho biết số box còn sai, không chỉ ra box nào. Tool không bắt mọi loại lỗi
  (ví dụ box bị dịch), nên hãy tự rà lại bằng mắt. Sửa, Ctrl+S, rồi nộp lại bằng `review`.

Không giới hạn số lần nộp, nhưng mọi lần nộp đều được ghi lại, nên **chỉ nộp khi bạn nghĩ đã xong**, không nộp để thử.

## Phần C. Gửi kết quả (khi xong mọi task)
```powershell
python -m cuboidqc.evaluation.pilot_kit pack --out data/ketqua_A1.zip
```
Gửi cho người chạy pilot:
- file `data\ketqua_A1.zip` (giờ bắt đầu và các lần nộp);
- các file log CSV đã lưu ở bước B8 (nếu có), kèm tên task.

## Khi gặp sự cố
| Hiện tượng | Cách xử lý |
|---|---|
| `setup` báo lỗi đăng nhập CVAT | Kiểm tra `CVAT_USER` và `CVAT_PASS` trong `.env.cvat`, và CVAT có mở được ở `http://localhost:8080` không. |
| `setup` báo "Thieu du lieu canh" | Chưa giải nén gói pilot vào đúng thư mục repo (bước A4). |
| Panel báo "Server QC chưa chạy" | Mở Docker Desktop, chạy lại lệnh ở bước A7. |
| Panel báo "Token sai hoặc chưa dán" | Server đang chạy sai cấu hình: chạy lại đúng lệnh ở bước A7 (có `docker-compose.pilot.yml`). |
| Bấm dòng mà CVAT không nhảy tới box | Tự tìm theo frame và ID ghi trên dòng đó. |
| Lỡ làm hỏng nhãn, muốn làm lại từ đầu | Hỏi người chạy pilot trước. Lệnh `pilot_kit reset --task "<tên task>"` đưa nhãn về ban đầu nhưng **xóa cả giờ bắt đầu và các lần nộp** của task đó. |
| Quên bấm giờ | Bấm `start` ngay khi nhớ ra và báo người chạy pilot giờ bạn thật sự bắt đầu. |
