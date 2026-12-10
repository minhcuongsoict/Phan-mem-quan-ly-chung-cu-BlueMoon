# BlueMoon v1.0 — Hệ thống Web Quản lý Thu phí & Cư dân Chung cư

Ứng dụng web nội bộ xây dựng **100% bằng Python (`Flask` + `SQLAlchemy` + `SQLite`)** phục vụ Ban quản trị (BQT) chung cư **BlueMoon** (quy mô 30 tầng: tầng 1 Kiot, tầng 2–5 Tầng đế, tầng 6–29 Căn hộ ở, tầng 30 Penthouse).

Hệ thống đáp ứng trọn vẹn **19 Use Cases (`UC-01`..`UC-19`)**, **27 User Stories (`US-01`..`US-27`)**, **12 màn hình (`SCR-01`..`SCR-12`)**, **2 biểu mẫu in chuẩn (`Mẫu 01` Thông báo phí & `Mẫu 02` Phiếu thu)** và **Ma trận phân quyền RBAC 4 vai trò**.

---

## 1. Công nghệ sử dụng

| Thành phần | Công nghệ / Thư viện | Mục đích |
| :--- | :--- | :--- |
| **Backend** | Python 3.11+ · `Flask 3.x` · `Flask-SQLAlchemy` · `SQLAlchemy 2.x` | Xử lý nghiệp vụ 5 phân hệ (Blueprints), RBAC, Transaction & Optimistic Locking (`version`) |
| **Cơ sở dữ liệu** | `SQLite` (`PRAGMA foreign_keys=ON`, `journal_mode=WAL`) + 4 `TRIGGER` | 15 bảng chuẩn hóa, Trigger bảo vệ Audit Log bất biến & chặn xóa cứng dữ liệu đã có giao dịch |
| **Bảo mật** | `bcrypt` (cost = 12) · Session HTTP-Only (`30 phút`) | Băm mật khẩu có salt, tự động khóa tạm 15 phút khi nhập sai 5 lần liên tiếp |
| **Giao diện (UI)** | `Jinja2` · `Bootstrap 5.3` · `Bootstrap Icons` · Font `Be Vietnam Pro` | Tông trắng tối giản, 100% tiếng Việt, phím tắt tìm nhanh `Ctrl+K` / `/`, nút `A+` bật cỡ chữ lớn `≥ 14pt` |
| **Excel & In ấn** | `openpyxl` (`.xlsx`) · CSS `@media print` (In giấy / Xuất PDF) | Import Excel có xem trước & xuất dòng lỗi; xuất báo cáo `.xlsx`; in Thông báo phí & Phiếu thu |
| **Tra cứu tiếng Việt** | `unidecode` | Tìm nhanh theo mã căn hoặc tên chủ hộ không phân biệt dấu / chữ hoa – thường (`≤ 2 giây`) |

---

## 2. Hướng dẫn Cài đặt & Chạy ứng dụng

### Yêu cầu môi trường
- **Python 3.11 trở lên** (khuyến nghị Python 3.11 hoặc 3.12)
- `git` (nếu clone từ kho mã nguồn)

### Bước 1: Clone mã nguồn & tạo môi trường ảo

**Trên Windows (PowerShell):**
```powershell
git clone <url-repo-cua-ban>
cd BlueMoon

python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(Nếu PowerShell báo chặn script, bạn có thể chạy `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` hoặc gọi thẳng `.\.venv\Scripts\python.exe` ở các bước dưới).*

**Trên macOS / Linux:**
```bash
git clone <url-repo-cua-ban>
cd BlueMoon

python3 -m venv .venv
source .venv/bin/activate
```

### Bước 2: Cài đặt thư viện
```powershell
pip install -r requirements.txt
```

### Bước 3: Tạo file cấu hình môi trường (Tùy chọn)
```powershell
# Windows PowerShell
Copy-Item .env.example .env

# macOS / Linux
cp .env.example .env
```
*(Mặc định nếu không sửa `.env`, ứng dụng tự động tạo và dùng CSDL SQLite tại `instance/bluemoon.db`).*

### Bước 4: Khởi tạo CSDL & Nạp dữ liệu mẫu
```powershell
python database/seed.py --reset
```

### Bước 5: Chạy Web Server
```powershell
python run.py
```

Mở trình duyệt truy cập:
- **Trang ứng dụng:** `http://127.0.0.1:5000`
- **Health check CSDL:** `http://127.0.0.1:5000/health`

> **Mẹo chạy nhiều máy trong mạng LAN văn phòng BQT:** Đặt `HOST=0.0.0.0` trong file `.env` rồi chạy `python run.py`. Các máy khác cùng mạng Wi-Fi/LAN mở trình duyệt theo địa chỉ `http://<IP-may-chu>:5000` để dùng chung CSDL và kiểm thử chống thu trùng đồng thời.

---

## 3. Tài khoản mẫu dùng thử (RBAC 4 vai trò)

Sau khi chạy `python database/seed.py --reset`, hệ thống tạo sẵn 4 tài khoản đại diện cho 4 vai trò (mật khẩu chung: **`BlueMoon@2026`**):

| Tên đăng nhập | Mật khẩu | Vai trò | Phạm vi quyền hạn chính |
| :--- | :--- | :--- | :--- |
| `admin` | `BlueMoon@2026` | **Trưởng ban (Admin)** | Toàn quyền hệ thống, quản lý tài khoản & phân quyền, gia hạn quỹ, khôi phục CSDL |
| `ketoan` | `BlueMoon@2026` | **Kế toán** | Khoản thu, lịch sử đơn giá, phát hành kỳ thu & thông báo phí, thu phí, điều chỉnh thu nhầm, Audit Log, báo cáo tài chính, tạo bản sao lưu *(ẩn dữ liệu CCCD/nhân khẩu)* |
| `thuquy` | `BlueMoon@2026` | **Thủ quỹ** | Xem danh mục căn hộ cơ bản, tra cứu `≤ 2s`, thu phí bắt buộc (FIFO) & đóng góp tự nguyện, in phiếu thu |
| `canbo` | `BlueMoon@2026` | **Cán bộ BQT** | Quản lý căn hộ 30 tầng, Import Excel, chuyển nhượng, nhân khẩu, biến động cư trú, tạm trú/tạm vắng, báo cáo nhân khẩu Phường & xem thống kê đóng góp |

---

## 4. Danh mục 12 Màn hình & Nghiệp vụ chính (`UC-01`..`UC-19`)

- **`SCR-01` Đăng nhập (`UC-01`):** Mật khẩu băm BCrypt, nút Hiện/Ẩn mật khẩu, khóa tạm 15 phút sau 5 lần nhập sai, ghi Audit Log.
- **`SCR-02` Hồ sơ cá nhân & Đổi mật khẩu (`UC-02`):** Cập nhật Họ tên, SĐT (`0xxxxxxxxx`), Email; bắt buộc đổi mật khẩu tạm lần đầu (`≥ 8` ký tự gồm chữ & số).
- **`SCR-03` Quản lý tài khoản & RBAC (`UC-03`):** Cấp tài khoản mới, đổi vai trò, mở khóa sớm, đặt lại mật khẩu tạm, chặn khóa Admin hoạt động cuối cùng.
- **`SCR-04` Căn hộ 30 tầng, Chuyển nhượng & Import Excel (`UC-04`, `UC-05`):** Lọc theo tầng `1..30` & 4 loại căn (`Kiot`, `Tầng đế`, `Căn hộ ở`, `Penthouse`); sửa diện tích không làm đổi tiền kỳ cũ; chặn xóa căn đã có giao dịch; xem trước Import Excel, cảnh báo nghi trùng tên khác dấu và xuất file dòng lỗi `.xlsx`.
- **`SCR-05` Nhân khẩu, Biến động & Tạm trú/Tạm vắng (`UC-06`, `UC-07`):** Ràng buộc mỗi hộ đúng 1 Chủ hộ; ghi nhận `Mới sinh`, `Chuyển đến`, `Chuyển đi`, `Qua đời` (bắt buộc chọn chủ hộ mới khi chủ hộ rời đi); theo dõi tạm trú/tạm vắng và cảnh báo sắp hết hạn trước 7 ngày.
- **`SCR-06` Khoản thu & Lịch sử đơn giá (`UC-09`):** Khoản thu bắt buộc (`m²` / cố định) và tự nguyện; chặn đặt hiệu lực đơn giá mới vào kỳ đã phát hành; đóng khoản thu thay vì xóa cứng.
- **`SCR-07` Kỳ thu tháng & Thông báo phí (`UC-10`):** Tự động tính `m² × đơn giá hiệu lực` và đóng băng snapshot công nợ; in **`Mẫu 01` — Phiếu thông báo thu phí tháng** cho từng hộ hoặc cả tòa nhà.
- **`SCR-08` Quầy thu phí `≤ 2s` & In phiếu thu (`UC-12`, `UC-13`, `UC-14`):** Tìm nhanh không dấu; phân bổ nộp một phần theo **FIFO** từ kỳ cũ nhất; chặn nộp dư; chống thu trùng đồng thời bằng `version`; in **`Mẫu 02` — Phiếu thu `PT-YYYYMM-xxxxx`** (`Bản gốc` / `BẢN SAO` / `ĐÃ ĐIỀU CHỈNH`, đọc số tiền bằng chữ).
- **`SCR-09` Đợt đóng góp tự nguyện (`UC-11`):** Mở quỹ vận động tùy tâm, không sinh công nợ, tự chặn thu khi hết hạn và hỗ trợ gia hạn đợt.
- **`SCR-10` Điều chỉnh thu nhầm & Audit Log (`UC-15`, `UC-16`):** Tạo bút toán điều chỉnh bắt buộc lý do `≥ 10` ký tự và tính lại công nợ; lọc & xuất Excel nhật ký Audit Log bất biến.
- **`SCR-11` Báo cáo & Thống kê (`UC-08`, `UC-17`, `UC-18`):** Báo cáo thu phí tháng theo từng khoản (tách riêng thu tự nguyện), lọc hộ nợ `≥ N` kỳ quá hạn kèm SĐT, thống kê chi tiết đợt đóng góp, báo cáo nhân khẩu Phường theo 4 nhóm tuổi (`0–5`, `6–17`, `18–60`, `> 60`) và xuất `.xlsx`.
- **`SCR-12` Sao lưu & Khôi phục CSDL (`UC-19`):** Sao lưu trực tuyến `.db`, xuất `.sql`, khôi phục an toàn (tự động tạo bản `pre_restore` trước khi ghi đè).

---

## 5. Cấu trúc thư mục dự án

```text
BlueMoon/
├── run.py                          # Điểm khởi chạy ứng dụng Flask
├── requirements.txt                # Danh sách thư viện Python
├── .env.example                    # Mẫu biến môi trường
├── database/
│   └── seed.py                     # Khởi tạo 15 bảng, 4 Trigger & dữ liệu mẫu 30 tầng
├── scripts/
│   └── backup_db.py                # Script sao lưu CSDL tự động 23:00 (giữ >= 30 bản)
└── app/
    ├── __init__.py                 # App Factory, Jinja2 filters & Dashboard
    ├── config.py                   # Cấu hình ứng dụng & phiên đăng nhập
    ├── decorators.py               # Kiểm tra đăng nhập & RBAC (@role_required)
    ├── models.py                   # 15 bảng SQLAlchemy + 4 SQLite Triggers
    ├── utils.py                    # Bỏ dấu tiếng Việt, đọc tiền bằng chữ, xuất Excel, Audit Log
    ├── modules/
    │   ├── auth/                   # Đăng nhập, Hồ sơ, Quản lý tài khoản, Sao lưu CSDL
    │   ├── residents/              # Căn hộ, Import Excel, Chuyển nhượng, Nhân khẩu, Tạm trú
    │   ├── fees/                   # Khoản thu, Lịch sử đơn giá, Kỳ thu, Thông báo phí, Quỹ
    │   ├── payments/               # Quầy thu phí FIFO, Phiếu thu, Điều chỉnh & Audit Log
    │   └── reports/                # 4 báo cáo thống kê & kết xuất Excel (.xlsx)
    ├── static/                     # CSS nền trắng tối giản (style.css) & phím tắt JS (main.js)
    └── templates/                  # Giao diện Jinja2 chia theo 5 phân hệ
```

---

## 6. Thiết lập sao lưu tự động hằng ngày lúc 23:00 (`NFR-010`)

Chạy thử sao lưu thủ công bằng dòng lệnh:
```powershell
python scripts/backup_db.py
```

Đăng ký lịch tự động chạy lúc `23:00` mỗi ngày trên **Windows Task Scheduler** (giữ tối thiểu 30 bản gần nhất tại `instance/backups/`):
```powershell
schtasks /Create /SC DAILY /TN "BlueMoon_Daily_Backup" /TR "\"<duong-dan-tuyet-doi>\.venv\Scripts\python.exe\" \"<duong-dan-tuyet-doi>\scripts\backup_db.py\"" /ST 23:00
```
