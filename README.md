# BlueMoon v1.0 — Hệ thống Web Quản lý Thu phí & Cư dân Chung cư

Ứng dụng web nội bộ xây dựng **100% bằng Python (`Flask` + `SQLAlchemy` + `SQLite`)** phục vụ công tác vận hành của Ban quản trị (BQT) & bộ phận quản lý chung cư **BlueMoon** (quy mô 30 tầng: tầng 1 Kiot, tầng 2–5 Tầng đế, tầng 6–29 Căn hộ ở, tầng 30 Penthouse).

Hệ thống đáp ứng trọn vẹn **19 Use Cases (`UC-01`..`UC-19`)**, **27 User Stories (`US-01`..`US-27`)**, **12 màn hình (`SCR-01`..`SCR-12`)**, **2 biểu mẫu in chuẩn (`Mẫu 01` Thông báo phí & `Mẫu 02` Phiếu thu)** và áp dụng **Ma trận phân quyền 4 vai trò chuẩn Bất kiêm nhiệm thực tế (Segregation of Duties)**.

---

## 1. Công nghệ & Bảo mật

| Thành phần | Công nghệ / Thư viện | Mục đích |
| :--- | :--- | :--- |
| **Backend** | Python 3.11+ · `Flask 3.x` · `Flask-SQLAlchemy` · `Flask-Migrate` | Xử lý 5 phân hệ (Blueprints), RBAC bất kiêm nhiệm, Transaction, Optimistic Locking (`version`) & Migration |
| **Bảo mật Web** | `Flask-WTF` (`CSRFProtect`) · `bcrypt` (cost = 12) · Session HTTP-Only | Chống tấn công CSRF trên mọi biểu mẫu POST, băm mật khẩu có salt, tự động khóa 15 phút khi nhập sai 5 lần |
| **Cơ sở dữ liệu** | `SQLite` (`PRAGMA foreign_keys=ON`, `journal_mode=WAL`) + 4 `TRIGGER` | 15 bảng chuẩn hóa, Trigger bảo vệ Audit Log bất biến & chặn xóa cứng dữ liệu đã phát sinh giao dịch |
| **Giao diện (UI)** | `Jinja2` · `Bootstrap 5.3` · `Bootstrap Icons` · Font `Be Vietnam Pro` | Nền trắng tối giản, 100% tiếng Việt, phím tắt tìm nhanh `Ctrl+K` / `/`, nút `A+` bật cỡ chữ lớn `≥ 14pt` |
| **Excel & In ấn** | `openpyxl` (`.xlsx`) · CSS `@media print` (In giấy / Xuất PDF) | Import Excel có xem trước & xuất dòng lỗi; xuất báo cáo `.xlsx`; in Thông báo phí & Phiếu thu |
| **Kiểm thử** | `pytest` (`tests/test_bluemoon.py`) | Kiểm thử tự động CSRF, Bất kiêm nhiệm 4 vai trò, bảo vệ CCCD, phân bổ FIFO, điều chỉnh nhiều quỹ & Trigger |

---

## 2. Hướng dẫn Cài đặt & Chạy ứng dụng

### Bước 1: Mở thư mục dự án & tạo môi trường ảo

**Trên Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(Nếu PowerShell chặn thực thi script, chạy `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` hoặc gọi trực tiếp `.\.venv\Scripts\python.exe` ở các lệnh dưới).*

**Trên macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Bước 2: Cài đặt thư viện
```powershell
pip install -r requirements.txt
```

### Bước 3: Cấu hình biến môi trường (`.env`)
```powershell
# Windows PowerShell
Copy-Item .env.example .env

# macOS / Linux
cp .env.example .env
```
> **Lưu ý bảo mật khi chạy mạng LAN:** Mặc định `FLASK_DEBUG=0`. Khi đổi `HOST=0.0.0.0` để nhiều máy trong văn phòng BQT cùng truy cập qua địa chỉ `http://<IP-may-chu>:5000`, hãy đổi `SECRET_KEY` trong `.env` sang chuỗi bí mật riêng (ứng dụng cũng tự động ép tắt `FLASK_DEBUG` nếu `HOST` khác `localhost`).

### Bước 4: Khởi tạo CSDL & Nạp dữ liệu mẫu
```powershell
python database/seed.py --reset
```
*(Khi phát triển mở rộng lược đồ về sau, có thể dùng `Flask-Migrate`: `flask --app run.py db init`, `flask --app run.py db migrate -m "mo ta"`, `flask --app run.py db upgrade`).*

### Bước 5: Khởi chạy Web Server
```powershell
python run.py
```
- **Giao diện chính:** `http://127.0.0.1:5000`
- **Health check:** `http://127.0.0.1:5000/health`

### Bước 6: Chạy bộ kiểm thử tự động (`pytest`)
```powershell
pytest -v
```

---

## 3. Ma trận 4 Vai trò chuẩn thực tế (Nguyên tắc Bất kiêm nhiệm)

Sau khi chạy `python database/seed.py --reset`, hệ thống tạo sẵn 4 tài khoản mẫu (mật khẩu chung: **`BlueMoon@2026`**) tuân thủ chặt chẽ nguyên tắc tách biệt trách nhiệm kế toán – thủ quỹ và bảo vệ dữ liệu cá nhân theo NĐ 13/2023/NĐ-CP:

| Tài khoản mẫu | Vai trò thực tế | Quyền hạn được cấp & Giới hạn bất kiêm nhiệm |
| :--- | :--- | :--- |
| `admin` | **Trưởng BQT**<br>*(Quản trị & Giám sát)* | Quản lý tài khoản/RBAC, tải & khôi phục CSDL, mở/đóng/gia hạn quỹ đóng góp, xem toàn bộ báo cáo và **hậu kiểm độc lập toàn bộ Audit Log**.<br>*Giới hạn:* **Không trực tiếp đứng quầy thu tiền** và **không tự sửa số liệu phiếu thu/nhân khẩu**. |
| `ketoan` | **Kế toán BQT**<br>*(Công nợ & Đối soát)* | Thiết lập khoản thu & đơn giá hiệu lực, phát hành kỳ thu & in Thông báo phí (`Mẫu 01`), **lập bút toán điều chỉnh cho phiếu thu sai của Thủ quỹ**, xem báo cáo tài chính & kích hoạt tạo bản sao lưu trên máy chủ.<br>*Giới hạn:* **Bất kiêm nhiệm — không trực tiếp thu tiền tại quầy**; **tuyệt đối không xem/tải được dữ liệu CCCD** (kể cả qua báo cáo, Audit Log hay file backup `.db`/`.sql`). |
| `thuquy` | **Thủ quỹ (Thu ngân)**<br>*(Thu tiền tại quầy)* | **Vai trò duy nhất trực tiếp thu tiền & in Phiếu thu (`Mẫu 02`)** cho phí bắt buộc (gạch nợ tự động FIFO) và quỹ tự nguyện; xem danh mục căn hộ cơ bản.<br>*Giới hạn:* Không sửa đơn giá/kỳ thu, **không tự điều chỉnh giao dịch đã thu**, không xem CCCD/Audit Log. |
| `canbo` | **Quản lý Cư dân**<br>*(Căn hộ & Nhân khẩu)* | **Chịu trách nhiệm chính** quản lý căn hộ 30 tầng, Import Excel, chuyển nhượng căn hộ, nhân khẩu (CCCD 12 số), biến động cư trú, tạm trú/tạm vắng; lập **Báo cáo nhân khẩu nộp Công an Phường** & xem thống kê đóng góp.<br>*Giới hạn:* Không can thiệp đơn giá, thu tiền hay báo cáo doanh thu. |

### Bảng đối chiếu nhanh 4 vai trò × 12 màn hình (`SCR-01`..`SCR-12`)

| Màn hình / Nghiệp vụ | Trưởng BQT (`admin`) | Kế toán (`ketoan`) | Thủ quỹ (`thuquy`) | Quản lý Cư dân (`canbo`) |
| :--- | :---: | :---: | :---: | :---: |
| **SCR-01, 02:** Đăng nhập, Hồ sơ cá nhân, Đổi mật khẩu | ✔ | ✔ | ✔ | ✔ |
| **SCR-03:** Cấp tài khoản, Đổi vai trò, Mở khóa, Đặt lại MK | **✔** | ✘ | ✘ | ✘ |
| **SCR-04:** Căn hộ 30 tầng, Chuyển nhượng, Import Excel | Chỉ xem giám sát | Chỉ xem mã căn/m² | Chỉ xem mã căn/chủ hộ | **✔ (Chịu trách nhiệm)** |
| **SCR-05:** Nhân khẩu (CCCD), Biến động, Tạm trú/Tạm vắng | Chỉ xem giám sát | ✘ *(Bảo vệ CCCD)* | ✘ *(Bảo vệ CCCD)* | **✔ (Chịu trách nhiệm)** |
| **SCR-06, 07:** Khoản thu, Đơn giá, Phát hành Kỳ thu & Mẫu 01 | Chỉ xem & In Mẫu 01 | **✔ (Chịu trách nhiệm)** | ✘ | ✘ |
| **SCR-08:** Trực tiếp Thu tiền FIFO & Lập Phiếu thu (Mẫu 02) | Chỉ tra cứu & xem phiếu | Chỉ tra cứu & đối soát | **✔ (Duy nhất thu tiền)** | ✘ |
| **SCR-09:** Mở / Đóng đợt đóng góp tự nguyện | **✔** *(+Gia hạn)* | **✔** | Chỉ xem đợt đang mở | ✘ |
| **SCR-10a:** Lập bút toán Điều chỉnh phiếu thu sai (`US-20`) | Chỉ xem giám sát | **✔ (Sửa sai cho Thủ quỹ)** | ✘ | ✘ |
| **SCR-10b:** Nhật ký bất biến Audit Log (`US-05`) | **✔ (Toàn hệ thống)** | Chỉ xem log tài chính | ✘ | ✘ |
| **SCR-11a:** Báo cáo thu phí tháng & Hộ nợ `≥ N` kỳ | **✔** | **✔** | ✘ | ✘ |
| **SCR-11b:** Thống kê các đợt đóng góp tự nguyện | **✔** | **✔** | ✘ | **✔ (Xem/Xuất)** |
| **SCR-11c:** Báo cáo nhân khẩu nộp Công an Phường | **✔** | ✘ *(Bảo vệ CCCD)* | ✘ | **✔** |
| **SCR-12:** Sao lưu & Khôi phục CSDL (`UC-19`) | **✔ (Tải & Khôi phục)** | Chỉ bấm sao lưu lên server | ✘ | ✘ |

---

## 4. Cấu trúc thư mục dự án

```text
BlueMoon/
├── run.py                          # Điểm khởi chạy ứng dụng Flask (tự tắt debug nếu mở LAN)
├── requirements.txt                # Danh sách thư viện Python
├── .env.example                    # Mẫu biến môi trường an toàn
├── database/
│   └── seed.py                     # Khởi tạo 15 bảng, 4 Trigger & dữ liệu mẫu 30 tầng
├── scripts/
│   └── backup_db.py                # Sao lưu tự động 23:00 (>= 30 bản) & kiểm định file .db
├── tests/
│   └── test_bluemoon.py            # Bộ kiểm thử tự động pytest
└── app/
    ├── __init__.py                 # App Factory, CSRFProtect, Flask-Migrate & Error Handlers
    ├── config.py                   # Cấu hình ứng dụng & phiên đăng nhập
    ├── decorators.py               # Kiểm tra đăng nhập & RBAC (@role_required)
    ├── models.py                   # 15 bảng SQLAlchemy + 4 SQLite Triggers bất biến
    ├── utils.py                    # Parse số/ngày an toàn, bỏ dấu, đọc tiền bằng chữ, Excel
    ├── modules/
    │   ├── auth/                   # Đăng nhập, Hồ sơ, Quản lý tài khoản, Sao lưu/Khôi phục
    │   ├── residents/              # Căn hộ, Import Excel xem trước, Nhân khẩu, Tạm trú
    │   ├── fees/                   # Khoản thu, Lịch sử đơn giá, Kỳ thu, Thông báo phí, Quỹ
    │   ├── payments/               # Quầy thu phí FIFO, Phiếu thu, Điều chỉnh & Audit Log
    │   └── reports/                # 4 báo cáo thống kê & kết xuất Excel (.xlsx)
    ├── static/                     # CSS nền trắng tối giản (style.css) & phím tắt JS (main.js)
    └── templates/                  # Giao diện Jinja2 tích hợp CSRF token
```

---

## 5. Đặt lịch sao lưu tự động hằng ngày lúc 23:00 (`NFR-010`)

```powershell
# Chạy sao lưu thủ công bằng dòng lệnh
python scripts/backup_db.py

# Đăng ký lịch tự động chạy lúc 23:00 mỗi ngày trên Windows Task Scheduler
schtasks /Create /SC DAILY /TN "BlueMoon_Daily_Backup" /TR "\"<duong-dan-thu-muc>\.venv\Scripts\python.exe\" \"<duong-dan-thu-muc>\scripts\backup_db.py\"" /ST 23:00
```
