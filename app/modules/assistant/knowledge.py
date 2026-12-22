"""Kho bài hướng dẫn của Trợ lý BlueMoon.

Đây là nguồn duy nhất trợ lý dùng để trả lời về phần mềm. Khi đổi tên nút, đổi quyền
hay đổi quy tắc nghiệp vụ, hãy sửa bài tương ứng ở đây.

- doers:    vai trò được thực hiện thao tác (rỗng = áp dụng cho mọi người).
- keywords: so khớp không dấu, nên tránh từ đơn dễ trùng ("cháy" = "chạy", "điện" = "diện", "quỹ" = "quy").
- endpoint: màn hình liên quan; viewers là vai trò mở được màn hình đó.
- sources:  nguồn đối chiếu, chỉ dùng cho bài về quy định pháp luật.
"""

from dataclasses import dataclass, field

from app.models import ROLE_ACCOUNTANT, ROLE_ADMIN, ROLE_STAFF, ROLE_TREASURER

ALL_ROLES = (ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_TREASURER, ROLE_STAFF)
FINANCE_VIEW = (ROLE_ADMIN, ROLE_ACCOUNTANT)
COUNTER_VIEW = (ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_TREASURER)
RESIDENT_VIEW = (ROLE_ADMIN, ROLE_STAFF)

SHORT_ROLE = {
    ROLE_ADMIN: "Trưởng BQT",
    ROLE_ACCOUNTANT: "Kế toán",
    ROLE_TREASURER: "Thủ quỹ",
    ROLE_STAFF: "Quản lý Cư dân",
}

LAW_CHECKED_ON = "22/12/2026"


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    body: str
    keywords: tuple[str, ...]
    doers: tuple[str, ...] = ()
    endpoint: str | None = None
    link_label: str = ""
    viewers: tuple[str, ...] = ALL_ROLES
    sources: tuple[tuple[str, str], ...] = field(default=())


ARTICLES: tuple[Article, ...] = (
    # ------------------------------------------------------------------ Phần mềm
    Article(
        id="thu-phi",
        title="Thu phí bắt buộc và lập phiếu thu",
        keywords=("thu phí", "thu tiền", "lập phiếu thu", "đóng phí", "nộp tiền", "quầy thu", "in phiếu", "thu một phần"),
        doers=(ROLE_TREASURER,),
        endpoint="payments.collect",
        link_label="Quầy thu phí / Tra cứu công nợ",
        viewers=COUNTER_VIEW,
        body="""1. Mở **Quầy thu phí**, tìm căn hộ theo mã căn hoặc tên chủ hộ (từ 2 ký tự, gõ không dấu cũng được).
2. Chọn căn hộ, ở thẻ **Thu phí bắt buộc** tích các khoản cần thu. Mặc định mọi khoản còn nợ đều được chọn.
3. Kiểm tra **Người nộp tiền** và chọn **Hình thức thanh toán**. Nếu chuyển khoản thì bắt buộc nhập **Mã GD ngân hàng**.
4. Bấm **Xác nhận thu & In phiếu**, xem lại thông tin rồi xác nhận.

Mỗi khoản được chọn sẽ thu hết phần còn thiếu. Hệ thống không nhận tiền nộp dư.""",
    ),
    Article(
        id="tra-cuu-cong-no",
        title="Tra cứu công nợ của một căn hộ",
        keywords=("công nợ", "còn nợ", "nợ bao nhiêu", "tra cứu nợ", "căn nào nợ", "xem nợ", "lịch sử thu", "in lại phiếu", "bản sao phiếu"),
        endpoint="payments.collect",
        link_label="Tra cứu công nợ",
        viewers=COUNTER_VIEW,
        body="""1. Mở **Tra cứu công nợ** (Thủ quỹ thấy tên là **Quầy thu phí**).
2. Tìm theo mã căn hoặc tên chủ hộ, hoặc bấm **Còn nợ** để chỉ xem các hộ còn nợ.
3. Chọn căn hộ để xem từng khoản: phải thu, đã nộp, còn thiếu và tổng công nợ.

Phiếu cũ của hộ nằm trong lịch sử giao dịch của căn, bấm **In bản sao** để in lại. Quản lý Cư dân không xem được màn hình này.""",
    ),
    Article(
        id="loi-thu-phi",
        title="Các thông báo lỗi thường gặp khi thu phí",
        keywords=("dữ liệu đã thay đổi", "máy trạm khác", "tải lại", "vượt quá tổng công nợ", "nộp dư", "bận cấp số phiếu", "lỗi thu phí", "mã giao dịch"),
        doers=(ROLE_TREASURER,),
        endpoint="payments.collect",
        link_label="Quầy thu phí",
        viewers=COUNTER_VIEW,
        body="""- **“Dữ liệu đã thay đổi ở máy trạm khác, vui lòng tải lại!”**: công nợ vừa được máy khác cập nhật. Tải lại trang, xem số tiền mới rồi thu lại. Lần bấm trước chưa ghi nhận tiền.
- **“Số tiền thu vượt quá tổng công nợ”**: hệ thống không nhận nộp dư, chỉ thu đúng phần còn thiếu.
- **“Thanh toán chuyển khoản bắt buộc phải nhập mã giao dịch ngân hàng”**: nhập mã trên sao kê hoặc biên lai chuyển khoản.
- **“Hệ thống đang bận cấp số phiếu thu”**: hai máy lập phiếu cùng lúc. Bấm xác nhận lại.""",
    ),
    Article(
        id="dieu-chinh-phieu-thu",
        title="Sửa phiếu thu đã lập sai (điều chỉnh)",
        keywords=("sửa phiếu thu", "điều chỉnh", "thu sai", "thu nhầm", "hủy phiếu", "xóa phiếu", "bút toán", "hoàn tiền"),
        doers=(ROLE_ACCOUNTANT,),
        endpoint="payments.adjustments",
        link_label="Điều chỉnh & Nhật ký",
        viewers=FINANCE_VIEW,
        body="""Phiếu thu đã lập không xóa được, chỉ điều chỉnh số tiền và luôn lưu vết.

1. Mở **Điều chỉnh & Nhật ký**, thẻ **Phiếu thu & Điều chỉnh**, tìm phiếu theo ô **Tìm phiếu**.
2. Bấm **Điều chỉnh**, nhập **Số tiền đúng sau điều chỉnh**. Nhập 0 nếu phải hủy toàn bộ phiếu.
3. Nhập **Lý do điều chỉnh** (tối thiểu 10 ký tự), bấm **Lưu bút toán điều chỉnh**.

Khi giảm tiền, công nợ của hộ tự tăng lại tương ứng. Khi tăng tiền, phần thêm không được vượt số còn nợ của các khoản trong phiếu đó. Việc trả lại tiền thật cho cư dân do Ban quản trị thực hiện ngoài phần mềm.""",
    ),
    Article(
        id="phat-hanh-ky-thu",
        title="Phát hành kỳ thu hằng tháng",
        keywords=("kỳ thu", "phát hành", "tạo kỳ", "tính phí tháng", "lập hóa đơn tháng", "đầu tháng", "mở kỳ"),
        doers=(ROLE_ACCOUNTANT,),
        endpoint="fees.billing_periods",
        link_label="Kỳ thu & Thông báo",
        viewers=FINANCE_VIEW,
        body="""Trước khi phát hành, kiểm tra: đơn giá đã đúng, danh sách xe đã cập nhật, diện tích các căn đã có.

1. Mở **Kỳ thu & Thông báo**, bấm **Phát hành kỳ thu**.
2. Chọn **Tháng / Năm phát hành** và **Hạn nộp phí**.
3. Bấm **Tính phí & Phát hành**.

Hệ thống tự tính phí căn hộ cho các căn đang có hộ ở, phí gửi xe theo xe còn hiệu lực, và gộp hóa đơn điện, nước, Internet đã nhập cho tháng đó. Hóa đơn tiện ích nhập sau khi phát hành vẫn được đưa vào kỳ. Căn thiếu diện tích sẽ bị bỏ qua khoản tính theo m² và có cảnh báo.

Số tiền được chốt tại lúc phát hành: đổi đơn giá sau đó không làm thay đổi kỳ cũ.""",
    ),
    Article(
        id="xoa-ky-thu",
        title="Xóa kỳ thu phát hành nhầm",
        keywords=("xóa kỳ", "phát hành nhầm", "nhầm kỳ thu", "phát hành nhầm kỳ", "hủy kỳ", "phát hành lại", "sai kỳ"),
        doers=(ROLE_ACCOUNTANT,),
        endpoint="fees.billing_periods",
        link_label="Kỳ thu & Thông báo",
        viewers=FINANCE_VIEW,
        body="""Chỉ xóa được kỳ **chưa phát sinh thu tiền**.

1. Mở **Kỳ thu & Thông báo**, tìm kỳ cần xóa.
2. Bấm **Xóa kỳ** và xác nhận.
3. Sửa đơn giá, xe hoặc hóa đơn còn sai rồi phát hành lại.

Hóa đơn điện, nước, Internet của tháng đó được giữ lại để gộp vào lần phát hành sau. Nếu kỳ đã có người nộp tiền thì không xóa được, khi đó dùng điều chỉnh phiếu thu.""",
    ),
    Article(
        id="thong-bao-phi",
        title="In thông báo phí (Mẫu 01) gửi cư dân",
        keywords=("thông báo phí", "mẫu 01", "in thông báo", "giấy báo phí", "gửi cư dân"),
        doers=FINANCE_VIEW,
        endpoint="fees.billing_periods",
        link_label="Kỳ thu & Thông báo",
        viewers=FINANCE_VIEW,
        body="""1. Mở **Kỳ thu & Thông báo**, ở kỳ cần in bấm **Thông báo phí**.
2. Chọn một căn hộ, hoặc để tất cả các căn.
3. Dùng chức năng in của trang để in giấy hoặc lưu PDF.

Thông báo ghi riêng từng dòng phí căn hộ, phí gửi xe, điện, nước, Internet, cộng nợ các kỳ trước. Số tiền in ra là phần còn phải nộp.""",
    ),
    Article(
        id="don-gia",
        title="Tạo khoản thu và đổi đơn giá",
        keywords=("đơn giá", "đổi giá", "tăng phí", "khoản thu", "giá gửi xe", "phí gửi xe bao nhiêu", "phí quản lý", "biểu phí", "lịch sử giá"),
        doers=(ROLE_ACCOUNTANT,),
        endpoint="fees.fee_types",
        link_label="Khoản thu & Đơn giá",
        viewers=FINANCE_VIEW,
        body="""**Đổi đơn giá:** mở **Khoản thu & Đơn giá**, bấm **Đổi đơn giá** ở khoản cần sửa, nhập đơn giá mới, chọn **Kỳ bắt đầu hiệu lực** (phải là kỳ chưa phát hành), ghi số biên bản rồi bấm **Lưu đơn giá mới**.

**Tạo khoản mới:** bấm **Tạo khoản thu**, chọn tính chất và **Cách tính** (theo m² hoặc cố định theo hộ), nhập đơn giá và kỳ hiệu lực.

Phí gửi xe mặc định khi cài đặt là 70.000 đ/xe máy và 1.200.000 đ/ô tô mỗi tháng; giá đang áp dụng xem tại màn hình này. Điện, nước, Internet tính theo hóa đơn nhà cung cấp nên không đặt đơn giá. Các kỳ đã phát hành không đổi theo giá mới.""",
    ),
    Article(
        id="hoa-don-tien-ich",
        title="Nhập hóa đơn điện, nước, Internet",
        keywords=("internet", "hóa đơn điện", "hóa đơn nước", "điện nước", "hóa đơn tiện ích", "nhập hóa đơn", "tiền điện", "tiền nước", "mã hóa đơn", "trùng hóa đơn"),
        doers=(ROLE_ACCOUNTANT,),
        endpoint="fees.utilities",
        link_label="Điện · Nước · Internet",
        viewers=FINANCE_VIEW,
        body="""1. Mở **Điện · Nước · Internet**, bấm **Nhập hóa đơn**.
2. Chọn căn hộ, loại dịch vụ, **Kỳ hóa đơn** và **Ngày đến hạn**.
3. Nhập **Mã hóa đơn** của nhà cung cấp và **Số tiền** (số nguyên lớn hơn 0).
4. Bấm **Lưu hóa đơn**.

Mỗi căn chỉ có một hóa đơn cho mỗi dịch vụ trong một tháng, và mã hóa đơn không được trùng. Hóa đơn đã phát sinh thanh toán thì không xóa được.""",
    ),
    Article(
        id="phuong-tien",
        title="Đăng ký, ngừng hoặc kích hoạt lại xe gửi",
        keywords=("đăng ký xe", "gửi xe", "phương tiện", "biển số", "ngừng gửi xe", "bán xe", "đổi xe", "xe máy", "ô tô", "kích hoạt lại xe"),
        doers=(ROLE_STAFF,),
        endpoint="residents.vehicles",
        link_label="Phương tiện gửi xe",
        viewers=(ROLE_ADMIN, ROLE_STAFF, ROLE_ACCOUNTANT),
        body="""**Đăng ký:** mở **Phương tiện gửi xe**, bấm **Đăng ký phương tiện**, chọn căn hộ, loại xe, nhập biển số và ngày đăng ký, bấm **Lưu phương tiện**.

**Ngừng gửi:** bấm **Ngừng dùng**, chọn ngày ngừng và lý do. Có thể chọn ngày tương lai để hẹn trước, và bấm **Hủy lịch ngừng** nếu đổi ý.

**Gửi lại:** bấm **Kích hoạt lại**.

Phí tính theo tháng: xe còn hiệu lực ở ngày cuối tháng thì tính phí tháng đó. Ngừng xe không làm thay đổi kỳ đã phát hành. Một biển số chỉ đăng ký cho một xe đang hoạt động. Khi chủ hộ chuyển đi và căn thành trống, xe của căn tự ngừng.""",
    ),
    Article(
        id="can-ho",
        title="Thêm, sửa, xóa căn hộ",
        keywords=("thêm căn hộ", "sửa căn hộ", "xóa căn hộ", "diện tích", "mã căn", "căn trống"),
        doers=(ROLE_STAFF,),
        endpoint="residents.apartments",
        link_label="Căn hộ",
        body="""1. Mở **Căn hộ**, bấm **Thêm căn hộ**, nhập mã căn, tầng (1–30), loại căn, diện tích lớn hơn 0.
2. Để trống tên chủ hộ nếu căn chưa bàn giao.
3. Bấm **Lưu căn hộ**.

Muốn sửa thì mở phần sửa của căn trong danh sách rồi bấm **Lưu thay đổi**. Đổi diện tích chỉ ảnh hưởng các kỳ phát hành sau. Căn đã có hóa đơn, giao dịch, lịch sử nhân khẩu hoặc phương tiện thì không xóa được.""",
    ),
    Article(
        id="nhap-excel",
        title="Nhập danh sách căn hộ từ Excel",
        keywords=("excel", "nhập excel", "import", "tệp mẫu", "xlsx", "nhập danh sách", "nhiều căn", "nghi trùng"),
        doers=(ROLE_STAFF,),
        endpoint="residents.apartments",
        link_label="Căn hộ",
        body="""1. Mở **Căn hộ**, bấm **Nhập Excel**, chọn **Tải tệp mẫu (.xlsx)**.
2. Điền dữ liệu và **giữ nguyên thứ tự cột** của tệp mẫu: Mã căn, Tầng, Loại căn, Diện tích, Chủ hộ, SĐT. Hệ thống đọc theo vị trí cột.
3. Định dạng cột mã căn và SĐT là dạng chữ (Text) để không mất số 0 ở đầu.
4. Chọn tệp, bấm **Xem trước dữ liệu**. Kiểm tra ba nhóm: dòng hợp lệ, dòng nghi trùng tên khác dấu, dòng bị từ chối.
5. Bấm **Xác nhận lưu dữ liệu**. Dòng lỗi có thể tải về bằng **Xuất dòng lỗi (.xlsx)** để sửa.""",
    ),
    Article(
        id="nhan-khau",
        title="Thêm nhân khẩu và ghi nhận biến động",
        keywords=("nhân khẩu", "thêm người", "biến động", "chuyển đi", "chuyển đến", "mới sinh", "qua đời", "chủ hộ mới", "cccd", "thành viên hộ"),
        doers=(ROLE_STAFF,),
        endpoint="residents.apartments",
        link_label="Căn hộ",
        viewers=RESIDENT_VIEW,
        body="""**Thêm người:** mở **Căn hộ**, bấm **Nhân khẩu** ở căn đó, rồi **Thêm nhân khẩu**. CCCD phải đủ 12 số; trẻ dưới 14 tuổi có thể để trống.

**Chuyển đi, qua đời:** ở dòng của người đó bấm **Biến động**, chọn loại và ngày hiệu lực (không quá hôm nay), rồi **Xác nhận biến động**.

Nếu người đó là chủ hộ và nhà còn thành viên khác, bắt buộc chọn chủ hộ mới. Nếu không còn ai, căn chuyển sang trạng thái trống. Kế toán và Thủ quỹ không xem được nhân khẩu và CCCD.""",
    ),
    Article(
        id="chuyen-nhuong",
        title="Chuyển nhượng căn hộ sang chủ mới",
        keywords=("chuyển nhượng", "bán căn hộ", "đổi chủ", "chủ sở hữu mới", "sang tên", "lịch sử chủ"),
        doers=(ROLE_STAFF,),
        endpoint="residents.apartments",
        link_label="Căn hộ",
        viewers=RESIDENT_VIEW,
        body="""1. Mở **Căn hộ**, chọn căn, bấm **Chuyển nhượng**.
2. Nhập họ tên, CCCD (12 số), số điện thoại của chủ mới và ngày chuyển nhượng.
3. Ghi số hợp đồng ở phần ghi chú, bấm **Xác nhận chuyển nhượng**.

Chủ cũ vẫn được giữ trong **Lịch sử chủ sở hữu**. Nên kiểm tra công nợ của căn trước khi làm, vì nợ gắn với căn hộ. Sau đó cập nhật nhân khẩu và phương tiện của hộ.""",
    ),
    Article(
        id="khai-bao-tam-tru",
        title="Ghi nhận tạm trú, tạm vắng trong phần mềm",
        keywords=("tạm trú", "tạm vắng", "khai báo mới", "khách ở", "người thuê", "kết thúc tạm trú", "hết hạn tạm trú"),
        doers=(ROLE_STAFF,),
        endpoint="residents.temp_residences",
        link_label="Tạm trú & Tạm vắng",
        viewers=RESIDENT_VIEW,
        body="""1. Mở **Tạm trú & Tạm vắng**, bấm **Khai báo mới**.
2. Chọn loại khai báo và căn hộ. Với tạm vắng, chọn nhân khẩu có sẵn.
3. Nhập họ tên, CCCD, **Từ ngày**, **Đến ngày** và lý do, bấm **Lưu khai báo**.

Khi hết thời hạn hồ sơ tự hết hiệu lực; muốn dừng sớm thì bấm kết thúc hồ sơ. Trang Tổng quan nhắc các hồ sơ còn 7 ngày trở xuống.

Đây chỉ là sổ theo dõi của tòa nhà, **không thay thế** việc đăng ký với cơ quan công an.""",
    ),
    Article(
        id="dong-gop",
        title="Mở đợt đóng góp và ghi nhận ủng hộ",
        keywords=("đóng góp", "tự nguyện", "ủng hộ", "quỹ đóng góp", "từ thiện", "gia hạn đợt", "vận động"),
        doers=(ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_TREASURER),
        endpoint="fees.campaigns",
        link_label="Đóng góp tự nguyện",
        viewers=COUNTER_VIEW,
        body="""**Mở đợt (Trưởng BQT hoặc Kế toán):** vào **Đóng góp tự nguyện**, bấm **Mở đợt đóng góp**, nhập tên quỹ và ngày bắt đầu, ngày kết thúc (có thể để trống), rồi **Tạo đợt đóng góp**.

**Ghi nhận tiền (chỉ Thủ quỹ):** vào **Quầy thu phí**, chọn căn hộ, mở thẻ **Đóng góp tự nguyện**, nhập số tiền cho từng quỹ, bấm **Ghi nhận đóng góp & In phiếu**.

**Gia hạn đợt đã kết thúc:** chỉ Trưởng BQT. Khoản đóng góp là tự nguyện nên không tính vào công nợ.""",
    ),
    Article(
        id="bao-cao",
        title="Xem báo cáo và xuất Excel",
        keywords=("báo cáo", "xuất excel", "thống kê", "nợ quá hạn", "đối soát", "nộp phường", "quyết toán", "tổng hợp"),
        endpoint="reports.index",
        link_label="Báo cáo & Thống kê",
        viewers=(ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_STAFF),
        body="""Mở **Báo cáo & Thống kê**, chọn thẻ cần xem rồi bấm nút **Xuất Excel** của thẻ, hoặc **In / Lưu PDF**:

- **Tổng hợp kỳ**, **Phí gửi xe**, **Điện · Nước · Internet**, **Công nợ quá hạn**: Trưởng BQT và Kế toán.
- **Đóng góp tự nguyện**: Trưởng BQT, Kế toán, Quản lý Cư dân.
- **Nhân khẩu nộp Phường**: Trưởng BQT và Quản lý Cư dân.

Ở **Công nợ quá hạn** có thể lọc hộ nợ từ bao nhiêu kỳ trở lên. Thủ quỹ không có quyền xem báo cáo.""",
    ),
    Article(
        id="mat-khau",
        title="Đổi mật khẩu, quên mật khẩu, bị khóa tài khoản",
        keywords=("mật khẩu", "quên mật khẩu", "đổi mật khẩu", "khóa tài khoản", "không đăng nhập được", "bị khóa", "15 phút", "mật khẩu tạm"),
        endpoint="auth.profile",
        link_label="Hồ sơ cá nhân",
        body="""- **Đổi mật khẩu:** bấm ảnh đại diện góc phải, vào **Hồ sơ cá nhân**, nhập mật khẩu hiện tại và mật khẩu mới (từ 8 ký tự, có cả chữ và số), bấm **Cập nhật mật khẩu**.
- **Quên mật khẩu:** liên hệ Trưởng BQT để được **Đặt lại MK**. Mật khẩu tạm sau khi đặt lại có hạn 24 giờ theo cấu hình mặc định và phải đổi ngay lần đăng nhập đầu.
- **Nhập sai 5 lần:** tài khoản tạm khóa 15 phút. Chờ hết giờ hoặc nhờ Trưởng BQT bấm **Mở khóa sớm**.
- **Tự đăng xuất:** phiên hết hạn khi không thao tác, mặc định sau 30 phút.""",
    ),
    Article(
        id="tai-khoan",
        title="Cấp tài khoản và đổi vai trò người dùng",
        keywords=("cấp tài khoản", "tạo tài khoản", "thêm người dùng", "nhân viên mới", "đổi vai trò", "khóa tk", "đặt lại mk"),
        doers=(ROLE_ADMIN,),
        endpoint="auth.users_list",
        link_label="Tài khoản & Phân quyền",
        viewers=(ROLE_ADMIN,),
        body="""1. Mở **Tài khoản & Phân quyền**, bấm **Cấp tài khoản mới**.
2. Nhập tên đăng nhập (4–30 ký tự thường, số, gạch dưới), họ tên và chọn vai trò.
3. Chọn cách cấp mật khẩu ban đầu. Nên chọn sinh tự động để mỗi người một mật khẩu riêng.
4. Bấm **Tạo tài khoản** và giao mật khẩu trực tiếp cho người dùng.

Nhân viên nghỉ việc thì bấm **Khóa TK**. Không khóa hoặc đổi vai trò được Trưởng BQT hoạt động cuối cùng.""",
    ),
    Article(
        id="phan-quyen",
        title="Vai trò nào làm được việc gì, vì sao báo lỗi 403",
        keywords=("quyền", "phân quyền", "403", "không có quyền", "vai trò", "bất kiêm nhiệm", "ai được", "không thấy nút", "không thấy menu"),
        body="""Phần mềm tách quyền để người thu tiền, người ghi sổ và người giám sát là khác nhau:

- **Trưởng BQT:** quản lý tài khoản, sao lưu và khôi phục, gia hạn đợt đóng góp, xem toàn bộ báo cáo và nhật ký. Không trực tiếp thu tiền hay sửa phí.
- **Kế toán:** khoản thu và đơn giá, hóa đơn điện nước Internet, phát hành kỳ thu, điều chỉnh phiếu thu, báo cáo tài chính.
- **Thủ quỹ:** người duy nhất thu tiền và lập phiếu thu.
- **Quản lý Cư dân:** căn hộ, nhân khẩu, tạm trú tạm vắng, phương tiện, báo cáo nhân khẩu.

Không thấy một nút hoặc gặp lỗi 403 nghĩa là thao tác thuộc vai trò khác. Đăng nhập nhầm vai trò thì liên hệ Trưởng BQT.""",
    ),
    Article(
        id="nhat-ky",
        title="Xem nhật ký thao tác (Audit Log)",
        keywords=("nhật ký", "audit", "ai đã sửa", "lịch sử thao tác", "truy vết"),
        doers=FINANCE_VIEW,
        endpoint="payments.adjustments",
        link_label="Điều chỉnh & Nhật ký",
        viewers=FINANCE_VIEW,
        body="""Mở **Điều chỉnh & Nhật ký**, chọn thẻ **Nhật ký hệ thống**, dùng bộ lọc rồi bấm **Lọc**. Bấm **Xuất Excel** để tải về.

Trưởng BQT xem toàn hệ thống; Kế toán xem phần tài chính, đơn giá, xe và tiện ích. Nhật ký không sửa, không xóa được.""",
    ),
    Article(
        id="sao-luu",
        title="Sao lưu và khôi phục dữ liệu",
        keywords=("sao lưu", "khôi phục", "backup", "mất dữ liệu", "restore", "phục hồi"),
        doers=FINANCE_VIEW,
        endpoint="auth.backups",
        link_label="Sao lưu & Khôi phục",
        viewers=FINANCE_VIEW,
        body="""**Sao lưu:** mở **Sao lưu & Khôi phục**, bấm **Sao lưu ngay**. Trưởng BQT và Kế toán đều làm được. Tải tệp về máy khác thì chỉ Trưởng BQT.

**Khôi phục (chỉ Trưởng BQT):** chọn bản lưu và bấm **Khôi phục**, hoặc tải tệp .db lên rồi bấm **Kiểm định & Khôi phục**.

Khôi phục sẽ **thay toàn bộ dữ liệu hiện tại** bằng dữ liệu của bản lưu; phiếu thu lập sau thời điểm đó sẽ mất. Hãy bấm **Sao lưu ngay** trước và báo mọi người ngừng thao tác.""",
    ),
    # ------------------------------------------------------- Quản lý chung cư
    Article(
        id="luat-hoi-nghi",
        title="Hội nghị nhà chung cư: bao nhiêu người dự thì hợp lệ",
        keywords=("hội nghị", "họp cư dân", "họp chung cư", "bầu ban quản trị", "biểu quyết", "tỷ lệ tham dự", "bãi nhiệm", "hội nghị thường niên", "bất thường"),
        body=f"""Theo Quy chế ban hành kèm Thông tư 05/2024/TT-BXD (sửa đổi bởi Thông tư 09/2025/TT-BXD), tính trên đại diện chủ sở hữu căn hộ đã nhận bàn giao:

- **Lần đầu:** tối thiểu 50%.
- **Thường niên (mỗi năm một lần):** tối thiểu 30%, hoặc thấp hơn nếu hội nghị lần đầu đã thống nhất.
- **Thường niên có bầu thay Trưởng/Phó ban, bãi nhiệm toàn bộ Ban quản trị, đổi đơn vị vận hành hoặc đổi giá dịch vụ:** tối thiểu 50%.
- **Bất thường:** thường là 50%; riêng trường hợp họp theo đơn của cư dân cần 75% số người đã ký đơn.

Quyền biểu quyết tính theo diện tích sở hữu riêng, 1 m² là 1 phiếu. Phần mềm chưa có chức năng tổ chức hội nghị hay kiểm phiếu.

*Đối chiếu ngày {LAW_CHECKED_ON}; hãy kiểm tra văn bản gốc trước khi áp dụng.*""",
        sources=(
            ("Quy trình tổ chức hội nghị nhà chung cư", "https://hoinghinhachungcu.vn/quy-trinh-to-chuc-hoi-nghi-nha-chung-cu/"),
            ("LuatVietnam: hội nghị thường niên", "https://luatvietnam.vn/dat-dai-nha-o/hoi-nghi-nha-chung-cu-thuong-nien-567-92912-article.html"),
        ),
    ),
    Article(
        id="luat-phi-bao-tri",
        title="Kinh phí bảo trì 2% khác gì phí quản lý vận hành",
        keywords=("bảo trì", "quỹ bảo trì", "2%", "phí vận hành", "phí dịch vụ", "phí quản lý vận hành", "sửa chữa chung", "thang máy"),
        body=f"""Đây là hai khoản tách biệt theo Luật Nhà ở 2023:

- **Kinh phí bảo trì (Điều 152):** bằng 2% giá trị căn hộ, dùng để bảo trì phần sở hữu chung. Đóng khi mua, không phải khoản thu hằng tháng.
- **Giá dịch vụ quản lý vận hành (Điều 151):** đóng định kỳ. Không bao gồm kinh phí bảo trì, phí gửi xe, điện nước sinh hoạt, Internet và thù lao Ban quản trị.

Trong BlueMoon, phí vận hành thường được khai báo là khoản thu theo m². Phần mềm không quản lý tài khoản quỹ bảo trì 2%.

*Đối chiếu ngày {LAW_CHECKED_ON}; hãy kiểm tra văn bản gốc trước khi áp dụng.*""",
        sources=(
            ("Thư viện Pháp luật: mức đóng 2%", "https://thuvienphapluat.vn/phap-luat-nha-dat/nguoi-mua-can-ho-chung-cu-co-bat-buoc-phai-dong-phi-bao-tri-chung-cu-khong-8987.html"),
            ("Thư viện Pháp luật: kinh phí vận hành", "https://thuvienphapluat.vn/phap-luat-nha-dat/hien-nay-kinh-phi-quan-ly-van-hanh-nha-chung-cu-duoc-quy-dinh-nhu-the-nao-8633.html"),
        ),
    ),
    Article(
        id="luat-cu-tru",
        title="Quy định pháp luật về tạm trú, tạm vắng, lưu trú",
        keywords=("luật cư trú", "đăng ký tạm trú", "30 ngày", "công an", "lưu trú", "khách ngủ lại", "quy định tạm vắng", "quy định tạm trú", "phải đăng ký"),
        body=f"""Theo Luật Cư trú (bản hợp nhất 2026):

- **Tạm trú (Điều 27):** đến ở từ 30 ngày trở lên, ngoài xã/phường nơi đăng ký thường trú, thì phải đăng ký. Thời hạn tối đa 2 năm, được gia hạn nhiều lần.
- **Lưu trú (Điều 30):** có khách ở qua đêm thì thông báo trước 23 giờ; khách đến sau 23 giờ thì báo trước 8 giờ sáng hôm sau.
- **Tạm vắng (Điều 31):** chỉ bắt buộc với một số trường hợp, ví dụ người trong độ tuổi nghĩa vụ quân sự đi từ 3 tháng liên tục, hoặc người đi khỏi nơi thường trú từ 12 tháng liên tục mà chưa đăng ký tạm trú nơi mới.

Cư dân tự làm thủ tục với cơ quan đăng ký cư trú (công an cấp xã). Ghi nhận trong BlueMoon không thay thế thủ tục này.

*Đối chiếu ngày {LAW_CHECKED_ON}; hãy kiểm tra văn bản gốc trước khi áp dụng.*""",
        sources=(
            ("Văn bản hợp nhất 06/VBHN-VPQH 2026", "https://luatvietnam.vn/tu-phap/van-ban-hop-nhat-06-vbhn-vpqh-2026-hop-nhat-luat-cu-tru-426045-d5.html"),
        ),
    ),
    Article(
        id="luat-nha-o-2026",
        title="Luật Nhà ở 2026 thay đổi gì cho chung cư từ 1/7/2027",
        keywords=("luật nhà ở", "luật mới", "2027", "airbnb", "cho thuê lưu trú", "cho thuê ngắn ngày", "chỗ để xe ô tô", "xe điện", "sạc điện", "thành viên ban quản trị"),
        body=f"""Luật Nhà ở số 56/2026/QH16 được thông qua ngày 21/11/2026 và **có hiệu lực từ 01/7/2027**. Trước ngày đó vẫn áp dụng Luật Nhà ở 2023. Một số điểm mới về chung cư:

- Tòa nhà nhiều chủ sở hữu, từ 20 căn trở lên: thành viên Ban quản trị phải là chủ sở hữu.
- Hội nghị có thể cho Ban quản trị thuê đơn vị chuyên môn làm một số việc; Ban quản trị vẫn chịu trách nhiệm.
- Cho phép cho thuê căn hộ để lưu trú, kèm điều kiện an ninh trật tự và quy chế nhà chung cư.
- Bổ sung yêu cầu an toàn cho khu để xe điện, sạc và đổi pin.

*Đối chiếu ngày {LAW_CHECKED_ON}; văn bản hướng dẫn có thể còn được ban hành thêm.*""",
        sources=(
            ("LuatVietnam: điểm mới của Luật Nhà ở 2026", "https://luatvietnam.vn/linh-vuc-khac/diem-moi-cua-luat-nha-o-2026-so-56-2026-qh16-883-116849-article.html"),
        ),
    ),
    Article(
        id="xu-ly-no",
        title="Xử lý hộ chậm nộp phí",
        keywords=("chậm nộp", "không đóng phí", "không chịu nộp", "đòi nợ", "nhắc nợ", "nợ lâu", "nợ kéo dài", "chây ì"),
        endpoint="reports.index",
        link_label="Báo cáo & Thống kê",
        viewers=FINANCE_VIEW,
        body="""Cách làm phổ biến, theo thứ tự nhẹ đến mạnh:

1. Lọc danh sách tại **Báo cáo & Thống kê**, thẻ **Công nợ quá hạn**.
2. In lại **Thông báo phí** của hộ và liên hệ riêng để hỏi lý do. Kiểm tra xem hộ có thắc mắc về số tiền không.
3. Gửi văn bản nhắc nợ có số tiền và hạn nộp, thỏa thuận trả dần nếu hộ khó khăn.
4. Nếu vẫn không nộp, đưa ra Ban quản trị xử lý theo hợp đồng dịch vụ và nội quy đã thông qua.

Không công khai danh sách nợ kèm thông tin cá nhân. Trước khi áp dụng biện pháp mạnh như ngừng cung cấp dịch vụ, hãy hỏi ý kiến pháp lý.""",
    ),
    Article(
        id="phan-anh",
        title="Tiếp nhận phản ánh: tiếng ồn, thấm dột, tranh chấp",
        keywords=("phản ánh", "khiếu nại", "tiếng ồn", "ồn ào", "thấm dột", "tranh chấp", "hàng xóm", "chó mèo", "rác", "mâu thuẫn"),
        body="""1. Ghi lại người báo, thời gian, vị trí và ảnh chụp nếu có.
2. Xác minh trực tiếp, nghe cả hai phía trước khi kết luận.
3. Đối chiếu nội quy tòa nhà. Nhắc nhở lần đầu nên gặp riêng, lần sau lập biên bản.
4. Với thấm dột, xác định nguồn từ phần sở hữu riêng hay hệ thống chung để biết bên chịu chi phí.
5. Báo kết quả và thời hạn xử lý cho người phản ánh. Không tự hòa giải được thì chuyển lên UBND cấp xã.

Phần mềm chưa có sổ tiếp nhận phản ánh, nên theo dõi bằng sổ hoặc bảng tính riêng.""",
    ),
    Article(
        id="su-co-khan",
        title="Cháy, kẹt thang máy, sự cố khẩn cấp",
        keywords=("có cháy", "bị cháy", "đám cháy", "cháy nhà", "hỏa hoạn", "có khói", "bốc khói", "kẹt thang máy", "khẩn cấp", "cứu hộ", "pccc", "báo cháy", "rò rỉ gas", "mất điện"),
        body="""**Có người gặp nguy hiểm thì gọi ngay: 114 (cháy, cứu nạn), 115 (cấp cứu), 113 (công an).** Không chờ phần mềm hay trợ lý trả lời.

- **Cháy, khói:** ấn chuông báo cháy, báo cư dân thoát bằng thang bộ, không dùng thang máy.
- **Nghi rò rỉ gas:** khóa van nếu an toàn, mở cửa, không bật tắt công tắc điện, rời khỏi khu vực và gọi hỗ trợ.
- **Kẹt thang máy:** trấn an người bên trong qua chuông liên lạc, gọi đơn vị bảo trì; không tự cạy cửa.

Sau sự cố, lập biên bản và rà soát nguyên nhân với đơn vị vận hành.""",
    ),
)

ARTICLES_BY_ID = {a.id: a for a in ARTICLES}

# Câu hỏi gợi ý theo vai trò (hiện khi mở khung chat)
SUGGESTIONS = {
    ROLE_ADMIN: (
        "Cấp tài khoản cho nhân viên mới thế nào?",
        "Hội nghị nhà chung cư cần bao nhiêu người dự?",
        "Khôi phục dữ liệu có mất gì không?",
    ),
    ROLE_ACCOUNTANT: (
        "Phát hành kỳ thu tháng mới thế nào?",
        "Phiếu thu bị lập sai thì sửa ở đâu?",
        "Xử lý hộ chậm nộp phí ra sao?",
    ),
    ROLE_TREASURER: (
        "Thu phí và in phiếu thu thế nào?",
        "Báo “Dữ liệu đã thay đổi” là sao?",
        "Ghi nhận tiền đóng góp tự nguyện ở đâu?",
    ),
    ROLE_STAFF: (
        "Đăng ký xe mới cho một hộ thế nào?",
        "Nhập danh sách căn hộ từ Excel ra sao?",
        "Khách ở bao lâu thì phải đăng ký tạm trú?",
    ),
}
