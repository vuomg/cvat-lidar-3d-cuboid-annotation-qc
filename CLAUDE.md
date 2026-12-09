# Quy tắc làm việc trong repo

## Kiểm thử (làm đến đâu test đến đó)
Viết test trước khi sửa lỗi. Trước khi báo xong phải chạy cả ba bộ và cả ba phải qua:

```powershell
python -W error::ResourceWarning -m unittest discover -s tests   # 550 test Python
node --test extension/test/lib.test.js extension/test/syntax.test.js   # 52 test JS
python tests/mutation_check.py                                   # 112 đột biến, test phải bắt hết
```

## Setup
Server QC chạy bằng **Docker** (`Dockerfile`, `docker-compose.yml`); xem `SETUP.md` mục 3.1. Cổng mặc định là **1836**, chỉ publish ra `127.0.0.1`,
không được đổi thành `0.0.0.0` ở phía host. Nếu `docker compose build` bị chặn bởi bake, dùng `docker build -t cuboid-qc-qc-server .`.

## Kiểm thử extension trên trình duyệt thật (skill `chrome-browser`)
Ba bộ test trên **không** chạy extension trong trình duyệt. Phần đó kiểm bằng skill `/chrome-browser`
(Claude in Chrome), theo checklist trong [`extension/README.md`](extension/README.md):

1. Điều kiện trước: CVAT chạy ở `http://localhost:8080`, server QC đang chạy bằng Docker (`docker compose up -d --build`), extension
   đã nạp (Load unpacked từ thư mục `extension/`) và đã dán token, người dùng **đã đăng nhập sẵn** CVAT trong Chrome.
2. Đầu phiên gọi `tabs_context_mcp`, rồi mở **tab mới** cho trang job; không dùng lại tab của người dùng
   và không dùng lại ID tab của phiên cũ. Làm xong thì đóng tab đã mở.
3. **Không bao giờ nhập, ghi ra file hay hỏi mật khẩu/token CVAT.** Nếu trang đòi đăng nhập, dừng lại và nhờ người dùng tự đăng nhập.
4. Nút "Ghi cờ & gợi ý vào job" có hộp xác nhận (`confirm`) làm treo trình duyệt tự động. Báo người dùng trước khi bấm;
   nếu treo thì người dùng tự đóng hộp thoại.
5. Chỉ thao tác trên project `cuboid-qc-demo`. Không sửa project khác.
6. Đọc console bằng `read_console_messages` với `pattern` (ví dụ `QC|cuboid`) để lọc nhiễu.
7. Ghi lại kết quả thật: bước nào đã kiểm chứng, bước nào chưa. Nếu công cụ trình duyệt không kết nối thì nói rõ là
   **chưa kiểm**, không suy ra là đạt.
8. Sản phẩm của phiên kiểm (ảnh chụp, GIF, log) lưu vào `data/browser_test/`; thư mục này và `*.gif` đã nằm trong `.gitignore`, không commit.

## Git
- Commit message tiếng Anh, không thêm dòng Co-Authored-By. Không `push --force`.
- Không commit `data/`, `.qc_token`, `.cvat_login.xml`.
