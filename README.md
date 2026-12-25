# BlueMoon v2.0 — Hệ thống Web Quản lý Thu phí, Phương tiện, Tiện ích & Cư dân Chung cư

Ứng dụng web nội bộ xây dựng bằng **Python (`Flask` + `SQLAlchemy` + `SQLite`)** phục vụ công tác vận hành của Ban quản trị (BQT) & bộ phận quản lý chung cư **BlueMoon** (quy mô 30 tầng: tầng 1 Kiot, tầng 2–5 Tầng đế, tầng 6–29 Căn hộ ở, tầng 30 Penthouse).

Phiên bản **v2.0** bảo toàn toàn bộ nền tảng v1.0 (đăng nhập, phân quyền bất kiêm nhiệm 4 vai trò, căn hộ/nhân khẩu/tạm trú-tạm vắng, khoản thu, kỳ thu, thu phí FIFO, đóng góp tự nguyện, điều chỉnh, báo cáo và sao lưu), tích hợp bản vá logic đợt đóng góp tự nguyện, và bổ sung đầy đủ các chức năng v2 theo đề bài:
- **Quản lý phương tiện gửi xe theo hộ** (thêm, xem, cập nhật, ngừng sử dụng / kích hoạt lại).
- **Tính phí gửi xe hằng tháng tự động** (70.000 đ/xe máy/tháng, 1.200.000 đ/ô tô/tháng) với cơ chế **snapshot số lượng, đơn giá, thành tiền** theo từng kỳ phát hành.
- **Quản lý hóa đơn thu hộ Điện, Nước, Internet** theo hộ và kỳ, kiểm tra dữ liệu thiếu, số tiền không hợp lệ và chống trùng hóa đơn.
- **Gộp bảng kê hộ & Thông báo phí tháng (`Mẫu 01`)**: hiển thị phí căn hộ, phí gửi xe và hóa đơn tiện ích thành từng dòng riêng biệt.
- **Thu chung & Phiếu thu (`Mẫu 02`) + Lịch sử giao dịch chi tiết** thể hiện rõ từng khoản, kỳ, số tiền và tổng tiền; giữ nguyên quy tắc thu v1 (FIFO, chặn nộp vượt, khóa lạc quan, bắt buộc mã GD khi chuyển khoản).
- **Báo cáo & đối soát v2** theo kỳ, hộ, loại xe và dịch vụ tiện ích kèm xuất Excel (`.xlsx`).
- **Audit Log bất biến & RBAC bất kiêm nhiệm** cho thay đổi tài chính, đơn giá, phương tiện và hóa đơn.

> **Lưu ý quan trọng về sai khác kiến trúc so với đề bài (`20261 - Chu de BTL.pdf`):**
> Tài liệu đề bài mô tả phần mềm dự kiến phát triển dưới dạng **ứng dụng desktop viết bằng Java kết nối MySQL server**. Trong khi đó, bản nguồn v1.0 và phiên bản v2.0 hiện tại được xây dựng theo kiến trúc **ứng dụng web Python Flask + SQLAlchemy + SQLite** để hoàn thiện trọn vẹn nghiệp vụ v2 trên nền mã nguồn sẵn có. **Hệ thống này chưa tuân thủ yêu cầu kiến trúc công nghệ Java desktop / MySQL của đề bài**; nếu cần đáp ứng yêu cầu kiến trúc đó sẽ phải triển khai lại tầng công nghệ (Java desktop client + MySQL server).

---

## 1. Công nghệ & Bảo mật

| Thành phần | Công nghệ / Thư viện | Mục đích |
| :--- | :--- | :--- |
| **Backend** | Python 3.11+ · `Flask 3.x` · `Flask-SQLAlchemy` · `Flask-Migrate` | 5 phân hệ (Blueprints), RBAC bất kiêm nhiệm 4 vai trò, Transaction, Optimistic Locking (`version`) |
| **Bảo mật Web** | `Flask-WTF` (`CSRFProtect`) · `bcrypt` (cost = 12) · Session HTTP-Only | Chống CSRF trên mọi biểu mẫu POST, băm mật khẩu có salt, bắt buộc đổi mật khẩu lần đầu (`must_change_password`), khóa tài khoản 15 phút khi sai 5 lần |
| **Cơ sở dữ liệu** | `SQLite` (`PRAGMA foreign_keys=ON`, `journal_mode=WAL`) + 5 `TRIGGER` + Partial Unique Index | 17 bảng chuẩn hóa, Trigger bảo vệ Audit Log bất biến, chặn xóa cứng dữ liệu đã phát sinh giao dịch & hóa đơn đã thu |
| **Giao diện (UI)** | `Jinja2` · `Bootstrap 5.3` · `Bootstrap Icons` · Font `Be Vietnam Pro` | Nền trắng tối giản, 100% tiếng Việt, phím tắt `Ctrl+K` / `/`, nút `A+` tăng cỡ chữ `≥ 14pt` |
| **Excel & In ấn** | `openpyxl` (`.xlsx`) · CSS `@media print` (In giấy / Lưu PDF) | Import căn hộ xem trước; xuất báo cáo thu phí, gửi xe, tiện ích, nợ quá hạn, đóng góp, nhân khẩu & Audit Log |
| **Kiểm thử** | `pytest` ([tests/](tests/)) | Kiểm thử tự động trên CSDL SQLite `:memory:` độc lập cho toàn bộ luồng v1 + v2 & giao diện |

---

## 2. Hướng dẫn Cài đặt & Chạy trên Máy mới

Mọi đường dẫn CSDL (`instance/bluemoon.db`), sao lưu (`instance/backups/`) và tệp tạm runtime được mã nguồn tự xác định dựa trên thư mục gốc dự án ([app/config.py](app/config.py)), không phụ thuộc đường dẫn máy cá nhân hay thư mục terminal hiện tại.

### Bước 1: Clone repository và chuyển vào thư mục gốc dự án

```bash
git clone https://github.com/minhcuongsoict/Phan-mem-quan-ly-chung-cu-BlueMoon.git
cd Phan-mem-quan-ly-chung-cu-BlueMoon
git checkout feat/bluemoon-v2-ui-ux
```

### Bước 2: Tạo môi trường ảo Python

**Trên Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(Nếu PowerShell chặn script, chạy trực tiếp bằng `.\.venv\Scripts\python.exe` và `.\.venv\Scripts\pytest.exe`).*

**Trên macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Bước 3: Cài đặt thư viện phụ thuộc ([requirements.txt](requirements.txt))
```bash
pip install -r requirements.txt
```

### Bước 4: Tạo tệp cấu hình `.env` từ [.env.example](.env.example)

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```
> Không sao chép `.env` chứa bí mật hoặc tệp `.db` của người dùng từ máy khác. Khi mở mạng LAN (`HOST=0.0.0.0`), bắt buộc đổi `SECRET_KEY` trong `.env`.

### Bước 5: Khởi tạo CSDL mới & nạp dữ liệu mẫu `[DEMO]` ([database/seed.py](database/seed.py))
```bash
python database/seed.py
```
> **Cảnh báo an toàn dữ liệu:** Không chạy `python database/seed.py --reset` trên CSDL đã có dữ liệu cần giữ vì `--reset` sẽ xóa toàn bộ bảng hiện tại. Mặc định `python database/seed.py` an toàn (chỉ khởi tạo khi CSDL chưa có tài khoản nào và không tự đặt lại mật khẩu khi khởi động ứng dụng).
>
> **Chính sách mật khẩu ban đầu:** Các tài khoản khởi tạo ban đầu hoặc được Trưởng BQT cấp mới theo luồng mật khẩu ban đầu đều gắn cờ bắt buộc đổi mật khẩu ở lần đăng nhập đầu tiên (`must_change_password = True`). Mật khẩu không được ghi dạng văn bản thuần trong tài liệu, CSDL hay nhật ký; vui lòng liên hệ quản trị hệ thống để nhận mật khẩu ban đầu (hoặc truyền biến môi trường `SEED_DEFAULT_PASSWORD` / tham số `--password` khi tự khởi tạo cục bộ).

### Bước 6: Khởi chạy Web Server ([run.py](run.py))
```bash
python run.py
```
- **Trang đăng nhập / Giao diện chính:** `http://127.0.0.1:5000`
- **Health check:** `http://127.0.0.1:5000/health` (trả về `{"foreign_keys": 1, "status": "ok"}`)
- **Sao lưu thủ công qua CLI:** `python scripts/backup_db.py` (xem [scripts/backup_db.py](scripts/backup_db.py))
- **Khôi phục trên v2** yêu cầu bản sao có đủ 17 bảng, bao gồm `vehicles` và `utility_bills`. Hệ thống từ chối bản v1 thiếu bảng trước khi ghi đè CSDL hiện tại.

### Bước 7: Chạy toàn bộ bộ kiểm thử tự động (`pytest -v`)

**Windows (PowerShell):**
```powershell
.\.venv\Scripts\pytest.exe -v
```

**macOS / Linux:**
```bash
pytest -v
```
*(Tất cả test chạy trên CSDL SQLite `:memory:` hoặc thư mục tạm `tmp_path` độc lập, hoàn toàn tách biệt với `instance/bluemoon.db`).*

---

## 3. Mô hình dữ liệu (17 bảng & Ràng buộc — [app/models.py](app/models.py))

### 15 bảng cốt lõi từ v1.0
1. `users` — Tài khoản & phân quyền 4 vai trò RBAC (`ADMIN`, `ACCOUNTANT`, `TREASURER`, `STAFF`), lưu mật khẩu băm `bcrypt` (cost = 12) và cờ bền vững `must_change_password`.
2. `apartments` — Căn hộ 30 tầng (Kiot, Tầng đế, Căn hộ ở, Penthouse).
3. `owner_history` — Lịch sử chuyển nhượng chủ sở hữu.
4. `residents` — Nhân khẩu (CCCD 12 số duy nhất, cột tính `effective_status` theo thời hạn tạm vắng).
5. `residence_changes` — Lịch sử biến động nhân khẩu.
6. `temp_residences` — Hồ sơ khai báo tạm trú / tạm vắng.
7. `fee_types` — Danh mục khoản thu (mở rộng cột `code` định danh 5 khoản hệ thống v2 và `calc_method` gồm `PER_M2`, `FIXED`, `VOLUNTARY`, `PER_VEHICLE`, `UTILITY_BILL`).
8. `fee_prices` — Lịch sử đơn giá theo kỳ hiệu lực `effective_month` (áp dụng cả cho phí m², cố định và đơn giá gửi xe máy/ô tô).
9. `billing_periods` — Kỳ thu hằng tháng (`YYYY-MM`) và hạn nộp.
10. `invoices` — Dòng công nợ đã đóng băng theo kỳ & căn hộ; v2 bổ sung `quantity_snapshot`, `description_snapshot`, `utility_bill_id` (liên kết 1-1 tới `utility_bills`), tự động đồng bộ trạng thái `UtilityBill.status` trong `refresh_status()`.
11. `campaigns` — Các đợt vận động đóng góp tự nguyện (`has_started`, `is_expired`, `is_open_for_donation`, `currently_open()`).
12. `payments` — Phiếu thu (`receipt_no` tự tăng theo `MAX`, `total_amount`, `remaining_debt_snapshot`, `method`, `bank_ref`).
13. `payment_allocations` — Chi tiết phân bổ từng dòng `invoice_id` hoặc `campaign_id` của mỗi phiếu thu.
14. `payment_adjustments` — Bút toán điều chỉnh phiếu thu do Kế toán lập.
15. `audit_logs` — Nhật ký kiểm vết bất biến (được bảo vệ bởi SQLite triggers `trg_audit_logs_no_update` và `trg_audit_logs_no_delete`).

### 2 bảng mới trong v2.0
16. `vehicles` — Phương tiện gửi xe theo hộ: `apartment_id`, `vehicle_type` (`MOTORBIKE` / `CAR`), `license_plate`, `brand_color`, `status` (`ACTIVE` / `INACTIVE`), `registered_date`, `deactivated_date`, `note`, `recorded_by`. Có partial unique index `uq_vehicles_active_plate` ngăn trùng biển số đang hoạt động.
17. `utility_bills` — Hóa đơn Điện, Nước, Internet thu hộ: `apartment_id`, `billing_period_id`, `service_type` (`ELECTRICITY` / `WATER` / `INTERNET`), `provider_name`, `bill_ref`, `period_month`, `due_date`, `amount`, `status` (`UNPAID` / `PARTIAL` / `PAID`), `note`. Có ràng buộc duy nhất `uq_utility_apt_service_period` và `uq_utility_service_ref`, cùng trigger `trg_utility_bill_no_hard_delete_paid` chặn xóa cứng hóa đơn đã phát sinh thanh toán.

---

## 4. Ma trận Phân quyền 4 Vai trò (Bất kiêm nhiệm v1 + v2)

| Chức năng / Màn hình | Trưởng BQT (`ADMIN`) | Kế toán (`ACCOUNTANT`) | Thủ quỹ (`TREASURER`) | Quản lý Cư dân (`STAFF`) |
| :--- | :---: | :---: | :---: | :---: |
| Đăng nhập, Hồ sơ cá nhân, Đổi mật khẩu | ✔ | ✔ | ✔ | ✔ |
| Trợ lý BlueMoon (chatbot hướng dẫn, chỉ đọc) | ✔ | ✔ | ✔ | ✔ |
| Quản lý tài khoản & Phân quyền (`/auth/users`) | **✔** | ✘ | ✘ | ✘ |
| Căn hộ 30 tầng, Import Excel, Chuyển nhượng | Chỉ xem | Chỉ xem cơ bản | Chỉ xem cơ bản | **✔ (Chịu trách nhiệm)** |
| Nhân khẩu (CCCD), Biến động, Tạm trú/Tạm vắng | Chỉ xem | ✘ *(Ẩn CCCD)* | ✘ *(Ẩn CCCD)* | **✔ (Chịu trách nhiệm)** |
| **Phương tiện gửi xe (`/residents/vehicles`) [v2]** | Chỉ xem (POST → 403) | Chỉ xem đối soát (POST → 403) | ✘ (403) | **✔ (Thêm/Sửa/Ngừng)** |
| Khoản thu & Đơn giá (gồm đơn giá gửi xe) (`/fees/types`) | Chỉ xem (POST → 403) | **✔ (Chịu trách nhiệm)** | ✘ (403) | ✘ (403) |
| **Hóa đơn Điện · Nước · Internet (`/fees/utilities`) [v2]** | Chỉ xem (POST → 403) | **✔ (Nhập/Sửa/Xóa chưa thu)** | ✘ (403) | ✘ (403) |
| Phát hành kỳ thu & Thông báo phí Mẫu 01 (`/fees/periods`) | Chỉ xem & In (POST → 403) | **✔ (Lập kỳ & Đóng băng)** | ✘ (403) | ✘ (403) |
| Quầy thu phí FIFO / Thu chung & Phiếu thu Mẫu 02 (`/payments/collect`) | Chỉ tra cứu (POST → 403) | Chỉ đối soát (POST → 403) | **✔ (Duy nhất thu tiền)** | ✘ (403) |
| Đợt đóng góp tự nguyện (`/fees/campaigns`) | **✔** *(+Gia hạn)* | **✔** | Chỉ xem đợt mở | ✘ |
| Điều chỉnh phiếu thu (`/payments/adjustments`) | Chỉ xem (POST → 403) | **✔ (Lập bút toán điều chỉnh)** | ✘ (403) | ✘ (403) |
| Nhật ký bất biến Audit Log (`/payments/adjustments?tab=audit`) | **✔ (Toàn hệ thống)** | **✔ (Tài chính, giá, xe, tiện ích)** | ✘ (403) | ✘ (403) |
| **Báo cáo tài chính, Gửi xe, Tiện ích & Xuất Excel (`/reports/`) [v2]** | **✔** | **✔** | ✘ (403) | ✘ (403) |
| Báo cáo đóng góp tự nguyện | **✔** | **✔** | ✘ (403) | **✔ (Xem/Xuất)** |
| Báo cáo nhân khẩu nộp Phường | **✔** | ✘ *(Bảo vệ CCCD)* | ✘ (403) | **✔** |
| Sao lưu & Khôi phục CSDL (`/auth/backups`) | **✔ (Tải & Khôi phục)** | Chỉ tạo sao lưu server | ✘ (403) | ✘ (403) |

---

## 5. Bảng Truy vết Yêu cầu v2 (Traceability Matrix)

| Mã YC | Yêu cầu nghiệp vụ (Đề bài & Đặc tả v2) | Model / CSDL | Route / Endpoint | Màn hình / Template | Kiểm thử tự động | Trạng thái |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **REQ-V2-01** | Quản lý phương tiện theo hộ (thêm, xem, sửa, ngừng/kích hoạt lại; hộ, loại xe, biển số, trạng thái; RBAC cho Quản lý Cư dân) | `Vehicle`, `uq_vehicles_active_plate` | `GET/POST /residents/vehicles`<br>`GET /residents/apartments/<id>` | [vehicles.html](app/templates/residents/vehicles.html)<br>[apartment_detail.html](app/templates/residents/apartment_detail.html) | [test_v2_vehicles_parking.py](tests/test_v2_vehicles_parking.py) | Đã hoàn thiện & kiểm thử |
| **REQ-V2-02** | Tính phí gửi xe hằng tháng theo xe còn hiệu lực trong kỳ (70.000đ/xe máy, 1.200.000đ/ô tô); snapshot số lượng, đơn giá, thành tiền để đổi giá không đổi kỳ cũ | `FeeType` (`CALC_PER_VEHICLE`), `FeePrice`, `Invoice` (`quantity_snapshot`, `unit_price_snapshot`, `amount_due`, `description_snapshot`) | `GET/POST /fees/types`<br>`GET/POST /fees/periods` | [fee_types.html](app/templates/fees/fee_types.html)<br>[billing_periods.html](app/templates/fees/billing_periods.html) | [test_v2_vehicles_parking.py](tests/test_v2_vehicles_parking.py) | Đã hoàn thiện & kiểm thử |
| **REQ-V2-03** | Quản lý hóa đơn Điện, Nước, Internet do Kế toán nhập/cập nhật; kiểm tra dữ liệu thiếu, trùng hóa đơn, số tiền không hợp lệ | `UtilityBill`, `uq_utility_apt_service_period`, `uq_utility_service_ref`, `trg_utility_bill_no_hard_delete_paid` | `GET/POST /fees/utilities` | [utilities.html](app/templates/fees/utilities.html) | [test_v2_utilities_billing.py](tests/test_v2_utilities_billing.py) | Đã hoàn thiện & kiểm thử |
| **REQ-V2-04** | Gộp phí gửi xe & hóa đơn tiện ích vào bảng kê hộ và Thông báo phí tháng (`Mẫu 01`) thành từng dòng riêng biệt | `BillingPeriod`, `Invoice`, `UtilityBill` | `GET /fees/periods/<id>/notices`<br>`GET /fees/periods` | [fee_notices.html](app/templates/fees/fee_notices.html)<br>[billing_periods.html](app/templates/fees/billing_periods.html) | [test_v2_utilities_billing.py](tests/test_v2_utilities_billing.py) | Đã hoàn thiện & kiểm thử |
| **REQ-V2-05** | Thủ quỹ thu chung các khoản đủ điều kiện; phiếu thu (`Mẫu 02`) và lịch sử giao dịch thể hiện rõ từng khoản, kỳ, số tiền, tổng tiền; giữ quy tắc thu v1 | `Payment`, `PaymentAllocation`, `Invoice`, `UtilityBill` | `GET/POST /payments/collect`<br>`GET /payments/receipt/<id>`<br>`GET/POST /payments/adjustments` | [collect.html](app/templates/payments/collect.html)<br>[receipt.html](app/templates/payments/receipt.html)<br>[adjustments.html](app/templates/payments/adjustments.html) | [test_v2_payments_reports_rbac.py](tests/test_v2_payments_reports_rbac.py) | Đã hoàn thiện & kiểm thử |
| **REQ-V2-06** | Báo cáo & đối soát theo kỳ, hộ, loại xe và dịch vụ tiện ích; hỗ trợ xuất Excel (`.xlsx`) | `Invoice`, `Vehicle`, `UtilityBill` | `GET /reports/`<br>`GET /reports/export/monthly.xlsx`<br>`GET /reports/export/parking.xlsx`<br>`GET /reports/export/utilities.xlsx` | [reports/index.html](app/templates/reports/index.html) | [test_v2_payments_reports_rbac.py](tests/test_v2_payments_reports_rbac.py) | Đã hoàn thiện & kiểm thử |
| **REQ-V2-07** | Audit Log bất biến cho tài chính, đơn giá, phương tiện, hóa đơn; RBAC chặt (chặn Thủ quỹ đổi giá/hóa đơn, Kế toán lập kỳ/đối soát, Trưởng BQT giám sát) | `AuditLog`, `trg_audit_logs_no_update`, `trg_audit_logs_no_delete` | Toàn bộ POST routes + `GET /payments/adjustments?tab=audit` + `/payments/audit-logs.xlsx` | [adjustments.html](app/templates/payments/adjustments.html) | [test_v2_payments_reports_rbac.py](tests/test_v2_payments_reports_rbac.py) | Đã hoàn thiện & kiểm thử |
| **REQ-V1-KEEP** | Bảo toàn toàn bộ tính năng v1 (đăng nhập, tạm trú/tạm vắng, quỹ tự nguyện, nhân khẩu, sao lưu, `/health`) | 15 bảng v1 | `/auth/*`, `/residents/*`, `/fees/*`, `/payments/*`, `/reports/*`, `/health` | Toàn bộ giao diện v1 | [test_temporary_absence.py](tests/test_temporary_absence.py), [test_campaign_dates.py](tests/test_campaign_dates.py), [test_campaign_participation.py](tests/test_campaign_participation.py), [test_v2_smoke.py](tests/test_v2_smoke.py) | Đã hoàn thiện & kiểm thử |
| **ARCH-DIFF** | Kiến trúc công nghệ trong đề bài (ứng dụng desktop Java + MySQL server) | Web Python Flask + SQLAlchemy + SQLite | Web HTTP ([run.py](run.py)) | Jinja2 / Bootstrap 5 | N/A | **Sai khác kiến trúc** *(chưa chuyển sang Java/MySQL theo phạm vi ưu tiên nền hiện tại)* |

---

## 6. Cấu trúc thư mục dự án

```text
.
├── run.py                                  # Điểm khởi chạy ứng dụng Flask
├── requirements.txt                        # Danh sách thư viện Python
├── .env.example                            # Mẫu biến môi trường an toàn
├── database/
│   └── seed.py                             # Khởi tạo 17 bảng, 5 Trigger & dữ liệu mẫu [DEMO]
├── scripts/
│   └── backup_db.py                        # Sao lưu tự động & kiểm định file .db
├── tests/
│   ├── conftest.py                         # Fixture chung cho kiểm thử đóng góp tự nguyện
│   ├── test_temporary_absence.py           # Kiểm thử v1: tạm vắng & khôi phục cư trú
│   ├── test_campaign_dates.py              # Kiểm thử v1+: hiệu lực ngày đợt đóng góp
│   ├── test_campaign_participation.py      # Kiểm thử v1+: đếm hộ đóng góp dương
│   ├── test_v2_vehicles_parking.py         # Kiểm thử v2: phương tiện & phí gửi xe snapshot
│   ├── test_v2_utilities_billing.py        # Kiểm thử v2: hóa đơn Điện/Nước/Internet & bảng kê
│   ├── test_v2_payments_reports_rbac.py    # Kiểm thử v2: thu chung, phiếu thu, báo cáo Excel, RBAC & Audit
│   ├── test_v2_smoke.py                    # Smoke test /health, đăng nhập và toàn bộ màn hình v1 + v2
│   └── test_ui_ux_improvements.py          # Kiểm thử giao diện, phân trang, tab báo cáo & bảo mật MK ban đầu/tạm
└── app/
    ├── __init__.py                         # App Factory, Dashboard v2, /health, CSRFProtect
    ├── config.py                           # Cấu hình ứng dụng, đường dẫn theo BASE_DIR & phiên đăng nhập
    ├── decorators.py                       # @login_required (ép đổi MK lần đầu) & @role_required
    ├── models.py                           # 17 bảng SQLAlchemy + 5 SQLite Triggers + Partial Index
    ├── utils.py                            # Parse số/ngày, chuẩn hóa biển số, Audit Log, Excel, phân trang/sắp xếp
    ├── modules/
    │   ├── auth/                           # Đăng nhập, Hồ sơ/Đổi MK, Quản lý tài khoản, Sao lưu
    │   ├── residents/                      # Căn hộ, Import Excel, Nhân khẩu, Tạm trú, Phương tiện [v2]
    │   ├── fees/                           # Khoản thu, Đơn giá, Kỳ thu, Thông báo phí, Quỹ, Tiện ích [v2]
    │   ├── payments/                       # Quầy thu chung FIFO, Phiếu thu Mẫu 02, Điều chỉnh & Audit Log
    │   └── reports/                        # Báo cáo tháng, hộ, gửi xe [v2], tiện ích [v2], quỹ, nhân khẩu & Excel
    └── templates/                          # Giao diện Jinja2 tích hợp CSRF token
```

---

## 7. Trợ lý BlueMoon (chatbot)

Nút **Hỏi trợ lý** ở góc phải dưới mọi trang sau khi đăng nhập. Trợ lý hướng dẫn cách dùng phần mềm theo vai trò và trả lời câu hỏi về quản lý chung cư. Trợ lý **không đọc CSDL và không thực hiện thao tác nào**.

| Cấu hình trong `.env` | Cách hoạt động |
| :--- | :--- |
| `GEMINI_API_KEY` để trống | Tìm bài phù hợp trong kho bài có sẵn. Không gửi gì ra Internet, không tốn phí. |
| Có `GEMINI_API_KEY` | Google Gemini trả lời dựa trên kho bài, hiểu câu hỏi nối tiếp. Khi lỗi mạng hoặc hết lượt thì tự quay về kho bài. |

- **Bật AI:** tạo khóa miễn phí tại <https://aistudio.google.com/apikey>, điền `GEMINI_API_KEY` vào `.env`, chạy `pip install -r requirements.txt` rồi khởi động lại. Không commit khóa lên GitHub.
- **Chọn model:** mặc định `gemini-3.5-flash-lite` (rẻ, có bậc miễn phí). Muốn trả lời mạnh hơn thì đặt `ASSISTANT_MODEL=gemini-3.8-flash`. Tên model hiện hành xem tại Google AI Studio; dùng SDK `google-genai`.
- **Giới hạn chi phí:** `ASSISTANT_MAX_PER_MINUTE` (mỗi phút) và `ASSISTANT_MAX_AI_PER_DAY` (mỗi ngày), tính cho từng tài khoản. Bộ đếm nằm trong bộ nhớ nên về 0 khi khởi động lại.
- **Dữ liệu cá nhân:** số CCCD, số điện thoại và email được che trước khi gửi. Họ tên, biển số thì **không** nhận diện được, nên người dùng không được nhập.
- **Cập nhật nội dung:** sửa [knowledge.py](app/modules/assistant/knowledge.py) khi đổi tên nút, quyền, quy tắc hoặc khi luật thay đổi. Bài về pháp luật được đối chiếu ngày 22/12/2026; Luật Nhà ở 2026 có hiệu lực từ 01/7/2027 nên cần rà lại trước ngày đó.
- **Kiểm thử:** [test_assistant.py](tests/test_assistant.py), không gọi ra Internet.
