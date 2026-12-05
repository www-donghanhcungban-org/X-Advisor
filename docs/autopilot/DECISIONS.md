# Nhật ký quyết định tự duyệt

> Ghi bởi `xt.py loop decide`. Phiên chính tự duyệt điểm quyết định theo tiêu chí chất lượng cuối (`LOOP-STOP-018`, ADR-0008 của khung). Người xem lại bất cứ lúc nào; đổi ý → quyết định mới ghi "thay D-NNN", không sửa mục cũ. Chủ dự án quyết đề xuất "Khi chạy thật" bằng `xt.py loop decide-prod` (mục mới), không đổi nhãn dòng cũ.

### D-001 · 2026-12-01T07:32:40+00:00 · Duyệt PLAN lưu trữ SQLite cho lõi X-Advisor (T-001..T-006)

- Phương án: (1) SQLite thư viện chuẩn sau Store protocol, contract test trên cả hai store · (2) Chọn ngay Postgres + ORM
- Chọn: SQLite thư viện chuẩn sau Store protocol, contract test trên cả hai store
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: giữ lõi không phụ thuộc, giao dịch BEGIN IMMEDIATE đủ cho một máy; test được; đường lùi là InMemoryStore; không cần tài khoản hay dịch vụ ngoài
- Đường lùi: Bỏ SqliteStore, giữ Store protocol; thêm adapter Postgres sau cùng contract test

### D-002 · 2026-12-01T07:40:47+00:00 · 72 mục MUST của BLUEPRINT còn mở sau khi xong T-001..T-006: làm tiếp trong đợt này?

- Phương án: (1) Dừng đợt tại phạm vi PLAN đã duyệt; MUST blueprint thuộc /complete do người đề xuất · (2) Tự mở rộng sang toàn bộ 72 MUST (cấu hình, dữ liệu, bảo mật cơ bản...)
- Chọn: Dừng đợt tại phạm vi PLAN đã duyệt; MUST blueprint thuộc /complete do người đề xuất
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: phạm vi người đã xác nhận là lưu trữ SQLite; 72 mục MUST là checklist rộng (delivery_phase harden thuộc /complete, ADR-0046), tick hàng loạt dễ thành khai báo suông; giữ PR nhỏ đảo ngược được
- Đường lùi: Chạy /complete hoặc PLAN đợt kế từ blueprint-status khi người đồng ý

### D-003 · 2026-12-01T07:49:38+00:00 · Cách xử lý 72 MUST blueprint còn mở theo yêu cầu của Stop hook

- Phương án: (1) PLAN-baseline: làm thật mục làm được, [~] có điều kiện thật cho mục không áp dụng, loop defer cho mục cần người · (2) Tick hàng loạt không bằng chứng để qua cổng
- Chọn: PLAN-baseline: làm thật mục làm được, [~] có điều kiện thật cho mục không áp dụng, loop defer cho mục cần người
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: bằng chứng máy thay lời khai (P1); thay D-002 vì Stop hook của dự án đòi xử lý các mục MUST; giữ nguyên ranh giới quyền chủ dự án (license, ruleset, publish)
- Đường lùi: Bỏ PLAN-baseline, quay về D-002 và chờ chủ dự án chạy /complete

### D-004 · 2026-12-01T09:48:18+00:00 · License và bảo vệ nhánh cho repo public X-Advisor (chủ dự án ủy quyền: 'bạn tự quyết đi')

- Phương án: (1) MIT như X-Templates + ruleset main bắt buộc PR và check test, chặn force-push và xóa · (2) Giữ mặc định không license, không ruleset
- Chọn: MIT như X-Templates + ruleset main bắt buộc PR và check test, chặn force-push và xóa
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: chủ dự án đã ủy quyền; MIT nhất quán với tiền lệ của chính chủ (X-Templates, Copyright www-donghanhcungban-org); không có license thì người dùng không có quyền hợp pháp; ruleset là đường lùi được và khớp BASE-REPO-008
- Đường lùi: Xóa LICENSE (hoặc đổi license bằng PR), xóa ruleset trong Settings

### D-005 · 2026-12-01T11:16:32+00:00 · Công cụ phát hành và kênh publish cho X-Advisor (chủ dự án: 'theo đề xuất của bạn')

- Phương án: (1) release-please (PR phát hành từ Conventional Commits), chưa publish PyPI cho tới khi có pilot · (2) Gõ tay version và changelog, publish PyPI ngay
- Chọn: release-please (PR phát hành từ Conventional Commits), chưa publish PyPI cho tới khi có pilot
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: version/changelog sinh từ metadata, không gõ tay; không publish gói chưa ổn định (lõi offline, SqliteStore không phải outbox production); merge release PR chỉ tạo tag, đảo ngược được
- Đường lùi: Xóa release-please.yml, release-please-config.json, .release-please-manifest.json

### D-006 · 2026-12-01T11:35:20+00:00 · Duyệt PLAN-harden 2026-12-01 (8 task, 4 đợt) từ sổ audit

- Phương án: (1) Sửa 5 🟠 trước (luồng gửi, lưu trữ, phát hành) rồi 🟢 gom được, nợ còn lại có chủ · (2) Chỉ sửa 2 🟠 luồng gửi rồi chuyển thẳng cổng ký
- Chọn: Sửa 5 🟠 trước (luồng gửi, lưu trữ, phát hành) rồi 🟢 gom được, nợ còn lại có chủ
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: cả 5 🟠 đã có đường tái hiện, hai lỗi luồng gửi có thể gây gửi trùng hoặc đổi nháp sai chỗ; 🟢 gom được rẻ và giữ sổ sạch; vẫn không đụng quyền repo hay publish
- Đường lùi: Đóng PLAN-harden, mở lại sổ audit, dừng ở đợt đã merge

### D-007 · 2026-12-01T13:05:15+00:00 · Nâng merge_autonomy từ L1 lên L3 cho X-Advisor (chủ dự án: 'đặt merge_autonomy: L3')

- Phương án: (1) L3: máy merge ghim head theo làn khi CI xanh; chỉ ngoại lệ cứng (auth, tiền, mật mã, bí mật, khoá `merge_hard_exceptions`, `stage_approval`, `release_signoff`) do người · (2) Giữ L1: người merge mọi PR
- Chọn: L3: máy merge ghim head theo làn khi CI xanh; chỉ ngoại lệ cứng do người
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: chủ dự án quyết định rõ; repo chưa có dữ liệu thật hay gửi tin thật; ruleset bắt buộc PR và CI xanh nên vẫn có cổng máy; `merge_hard_exceptions` giữ human nên auth, tiền, PII vẫn do người. PR chạm hook, workflow, ruleset, `xt.yaml` vào làn chuẩn: cần một lượt review AI sạch ở head, rồi MÁY tự merge (đã kiểm bằng `merge-check --pr-json`: verdict `review`, không phải `human`)
- Đường lùi: Đặt lại merge_autonomy: L1 trong xt.yaml bằng một PR. Lưu ý: `merge_autonomy` không nằm trong khoá bị chặn cứng, nên sau L3 một PR đổi nó hay `merge_review` cũng do máy merge sau một review sạch. Muốn giữ người cho PR đổi cổng/CI/hook: thêm glob vào `merge_risk_paths` bằng một quyết định D mới

### D-008 · 2026-12-01T16:23:01+00:00 · Mỗi bản hội thoại gửi được bao nhiêu tin?

- Phương án: (1) Nhiều tin trên một bản hội thoại (hành vi cũ) · (2) Một tin; send tăng version và huỷ nháp khác
- Chọn: Một tin; send tăng version và huỷ nháp khác
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: nháp viết cho ngữ cảnh cũ không được tới khách; cách hiểu chặt hơn. Test hai ca (nháp có sẵn, nháp tạo trong lúc gửi).
- Đường lùi: Bỏ lệnh tăng version và _cancel_pending trong Advisor.send; sửa 5 test trong tests/

### D-009 · 2026-12-01T16:51:52+00:00 · Cắt bản phát hành bằng file VERSION của khung hay bằng release-please?

- Phương án: (1) Thêm file VERSION ở gốc (khung gắn tag khi merge) · (2) Giữ release-please (tag và CHANGELOG do PR phát hành), không thêm VERSION
- Chọn: Giữ release-please (tag và CHANGELOG do PR phát hành), không thêm VERSION
- Lý do (tiêu chí chất lượng cuối): Giữ đường lùi và một nguồn phiên bản: release-please đã cấu hình (D-005), thêm VERSION tạo hai cơ chế cắt bản có thể lệch nhau; GO-NO-GO vẫn nằm ở docs/ops/GO-NO-GO.md cho người ký.
- Đường lùi: Thêm VERSION=0.2.0 ở gốc, đổi tiêu đề GO-NO-GO khớp, tắt workflow release-please

### D-010 · 2026-12-01T22:54:50+00:00 · Ai ký §5 GO-NO-GO của X-Advisor?

- Phương án: (1) Người ký (release_signoff trống) · (2) Agent ký bằng release-sign khi release-check không FAIL (ADR-0074)
- Chọn: Agent ký bằng release-sign khi release-check không FAIL (ADR-0074)
- Lý do (tiêu chí chất lượng cuối): Chủ dự án chỉ định rõ 2026-12-02: theo ADR-0074, đạt thì agent ký. Đường lùi giữ nguyên: máy vẫn đòi mọi BLOCKER PASS, guard chặn ký ngoài dạng cho phép, PR đổi khoá do người merge.
- Đường lùi: Đặt release_signoff về chuỗi rỗng trong xt.yaml; chữ ký đã ký vẫn nằm trong GO-NO-GO để người xem lại

### D-011 · 2026-12-01T23:30:21+00:00 · Có thêm file VERSION để release-check nhận GO-NO-GO và agent ký được không?

- Phương án: (1) Không thêm VERSION (D-009) · (2) Thêm VERSION=0.2.0, release-please vẫn cắt bản; VERSION đồng bộ tay khi phát hành
- Chọn: Thêm VERSION=0.2.0, release-please vẫn cắt bản; VERSION đồng bộ tay khi phát hành
- Lý do (tiêu chí chất lượng cuối): Chủ dự án chỉ định agent ký theo ADR-0074; release-check chỉ gắn GO-NO-GO với VERSION nên thiếu file thì không ký được. Repo không có workflow tag từ VERSION nên không thêm cơ chế cắt bản thứ hai.
- Đường lùi: Xoá file VERSION; ký vẫn nằm trong GO-NO-GO

### D-012 · 2026-12-02T02:10:41+00:00 · Release-please chạy mỗi lần push main hay theo yêu cầu?

- Phương án: (1) Mỗi push vào main (hiện tại) · (2) Chỉ workflow_dispatch
- Chọn: Chỉ workflow_dispatch
- Lý do (tiêu chí chất lượng cuối): PR phát hành bị tạo lại sau mỗi merge, giữ số PR nhỏ nhất và chặn gh pr ready của mọi PR sau (LOOP-STOP-031); PR do GITHUB_TOKEN không có CI nên phải đóng mở lại tay. Chạy theo yêu cầu bỏ cả hai vướng mắc, người hoặc agent chạy gh workflow run khi thật sự phát hành.
- Đường lùi: Khôi phục on: push: branches: [main] trong release-please.yml và test_release_config
- Đính chính (review #39): đổi trigger chỉ bỏ vướng mắc số PR nhỏ nhất. PR do GITHUB_TOKEN vẫn không có CI (đóng rồi mở lại bằng tài khoản người) và merge PR phát hành không còn tự tạo tag, phải chạy lại workflow; hai bước này ghi ở README và đầu release-please.yml.

### D-013 · 2026-12-02T04:01:47+00:00 · Duyệt PLAN-mvp-2026-12-02: phạm vi MVP làm được offline

- Phương án: (1) Chỉ làm các mô đun MVP kiểm được offline ở mức fixture (12 task, thư viện chuẩn), việc cần khoá hoặc người ghi riêng và defer · (2) Dừng chờ chủ dự án cấp tài khoản kênh, khoá model và danh sách nghiệp vụ
- Chọn: Chỉ làm các mô đun MVP kiểm được offline ở mức fixture (12 task, thư viện chuẩn), việc cần khoá hoặc người ghi riêng và defer
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: không tuyên bố mức bằng chứng cao hơn thực có (ROADMAP §Điều kiện đóng issue); mỗi mô đun độc lập, có đường lùi, test được; không đụng tiền, khoá, dữ liệu thật; không chờ người khi còn việc làm được.
- Đường lùi: Đánh dấu task chưa làm [~] và xoá module tương ứng; mỗi lát là một PR riêng nên hoàn nguyên từng lát

### D-014 · 2026-12-02T04:55:51+00:00 · Ai bảo đảm sender tắt sau khi khôi phục backup: T-206 hay T-209?

- Phương án: (1) T-206 chỉ cung cấp hold_after_restore và confirm_reconciled, người vận hành phải gọi tay · (2) Công cụ restore ở T-209 tự đặt kill switch và reconcile_pending ngay trong tệp đã khôi phục trước khi worker nào mở nó; T-206 giữ các hàm nền
- Chọn: Công cụ restore ở T-209 tự đặt kill switch và reconcile_pending ngay trong tệp đã khôi phục trước khi worker nào mở nó; T-206 giữ các hàm nền
- Lý do (tiêu chí chất lượng cuối): Reviewer tái hiện: khôi phục tệp mà quên gọi hold_after_restore thì dispatch gửi lại cho khách (cùng operation_id). An toàn không được phụ thuộc vào việc người nhớ gọi hàm; khi mở một tệp không có gì cho biết nó vừa được khôi phục, nên chốt phải nằm trong thao tác restore.
- Đường lùi: Đưa tiêu chí restore về T-206 và bắt worker đòi xác nhận ở lần khởi động đầu

### D-015 · 2026-12-02T06:11:57+00:00 · Pipeline gắn tin khách là hạng dữ liệu nào khi chọn mô hình?

- Phương án: (1) PUBLIC như cũ · (2) INTERNAL mặc định, cấu hình data_class/local_only theo triển khai
- Chọn: INTERNAL mặc định, cấu hình data_class/local_only theo triển khai
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: tin khách có thể chứa số điện thoại, địa chỉ; reviewer tái hiện tin đó đi tới deployment chỉ cho phép public. Router vẫn không nới local_only
- Đường lùi: Truyền data_class=DataClass.PUBLIC khi dựng Pipeline

### D-016 · 2026-12-02T08:03:04+00:00 · Ưu tiên xử lý cổng ký còn dở như thế nào?

- Phương án: (1) Ghi đúng bằng chứng audit hiện có và rà phát hiện bằng kiểm thử trước khi thay đổi chính sách · (2) Đánh dấu rà soát hoàn tất theo kết quả cũ
- Chọn: Ghi đúng bằng chứng audit hiện có và rà phát hiện bằng kiểm thử trước khi thay đổi chính sách
- Lý do (tiêu chí chất lượng cuối): Bằng chứng kiểm lại được và không che nợ rà soát; chính sách gửi cần thiết kế riêng.
- Đường lùi: Hoàn nguyên thay đổi sổ bằng commit mới nếu chứng cứ sai.

### D-017 · 2026-12-05T18:03:41+00:00 · Kiểm lại hiệu lực nguồn tri thức lúc duyệt và gửi (AUD-CODE-026) đặt ở đâu và bắt buộc đến mức nào?

- Phương án: (1) Validator kiểm lại trong Pipeline trước khi gọi approve · (2) SourceGuard tiêm vào Advisor, kiểm ở approve và send; Pipeline từ chối Advisor không có guard · (3) Đưa KnowledgeBase vào Advisor và kiểm trực tiếp
- Chọn: SourceGuard tiêm vào Advisor, kiểm ở approve và send; Pipeline từ chối Advisor không có guard
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: quyền gửi quyết định ở Advisor nên kiểm phải nằm ở cùng chỗ, tại hai điểm duyệt và gửi, kể cả khi người vận hành đi qua giao diện duyệt không qua Pipeline. Giữ ranh giới: workflow không biết KnowledgeBase, chỉ biết một guard có đồng hồ do người gọi cấp. Pipeline bắt buộc có guard để không dựng được cấu hình hở.
- Đường lùi: Bỏ tham số source_guard và nhánh source_not_current ở workflow.py, bỏ kiểm trong Pipeline.__init__; hoàn nguyên commit f806ab9

### D-018 · 2026-12-05T18:14:03+00:00 · Duyệt PLAN-harden-2026-12-05 từ rà delta a47d0d7..dde6272

- Phương án: (1) Sửa từng phát hiện đã tái hiện, theo mức, một lát mỗi PR · (2) Chỉ ghi phát hiện vào sổ audit rồi hoãn
- Chọn: Sửa từng phát hiện đã tái hiện, theo mức, một lát mỗi PR
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: một lỗi đỏ mất dữ liệu khi khôi phục và các lỗi cam ở kiểm giá, chủ đề chuyển người; đều đã tái hiện và sửa được trong lõi offline, không cần khóa hay tài khoản. Lớp lỗi giá đổi sang danh sách đóng (D-611).
- Đường lùi: Hoàn nguyên từng PR của đợt; PLAN đóng bằng loop block

### D-019 · 2026-12-05T18:22:30+00:00 · Kiểm số và chủ đề trong câu trả lời của mô hình: vá thêm từng ca hay danh sách đóng (D-611)

- Phương án: (1) Vá thêm từng cách viết lạ của số và chủ đề · (2) Danh sách đóng: gấp NFKC và bỏ ký tự định dạng trước khi khớp; chủ đề hoàn tiền, pháp lý, thanh toán trong câu trả lời thì chuyển người; mọi chữ số hay từ chỉ số lượng không có trong nguồn đã trích hoặc giá đã trích thì chuyển người
- Chọn: Danh sách đóng: gấp NFKC và bỏ ký tự định dạng trước khi khớp; chủ đề hoàn tiền, pháp lý, thanh toán trong câu trả lời thì chuyển người; mọi chữ số hay từ chỉ số lượng không có trong nguồn đã trích hoặc giá đã trích thì chuyển người
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: lớp lỗi giá viết lạ đã qua T-213 và T-214 nên theo D-611 đổi sang danh sách đóng. Số không có trong nguồn đã duyệt không được đến khách mà không có người; sai lệch nghiêng về chuyển người. Cố ý bỏ 'một' và 'năm' khỏi danh sách từ chỉ số lượng vì thường là từ thường; số tiền thật luôn kèm đơn vị và đã bị kiểm giá bắt.
- Đường lùi: Hoàn nguyên commit T-303; bỏ _unbacked_numbers và REPLY_HANDOFF_TOPICS trong validator.py

### D-020 · 2026-12-05T18:23:48+00:00 · Khi bản sửa đổi mới nhất của một mục hết hạn, có quay về bản cũ không; và khi hai mục hòa điểm khi nhận nguồn thì chọn thế nào

- Phương án: (1) Quay về bản cũ còn hiệu lực; chọn mục đầu khi hòa · (2) Bản mới nhất đã bắt đầu thì thay hẳn bản cũ, hết hạn là không còn nguồn; từ thường không tính điểm; hòa điểm thì không chọn mục nào để câu trả lời hỏi lại khách
- Chọn: Bản mới nhất đã bắt đầu thì thay hẳn bản cũ, hết hạn là không còn nguồn; từ thường không tính điểm; hòa điểm thì không chọn mục nào để câu trả lời hỏi lại khách
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: bản cũ là bản chủ cửa hàng đã sửa, hiện lại thì báo giá hay giờ mở cửa sai; không có nguồn thì chính sách hiện có đã bắt hỏi lại khách (ASK). Chọn bừa một FAQ khi hòa điểm cũng dễ trích sai nguồn. Cố ý không đưa 'cua' vào từ thường vì sau khi bỏ dấu 'của' và 'cửa' trùng nhau.
- Đường lùi: Hoàn nguyên commit T-304; _applicable trở lại chọn bản mới nhất còn hiệu lực, _retrieve trở lại chọn điểm cao nhất

### D-021 · 2026-12-05T18:55:18+00:00 · AUD-CODE-042 (id SQLite không liền) và AUD-CODE-007 (Provider không tự kiểm local_only): sửa hay chấp nhận có hạn

- Phương án: (1) Sửa: bỏ AUTOINCREMENT để id liền; bắt Provider Protocol tự kiểm local_only · (2) Chấp nhận có hạn 2027-03-01, chủ dự án; ghi rõ lý do và điều kiện xem lại
- Chọn: Chấp nhận có hạn 2027-03-01, chủ dự án; ghi rõ lý do và điều kiện xem lại
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: id chỉ cần tăng dần và không nơi nào so id giữa hai store; bỏ AUTOINCREMENT cần migration lược đồ và làm id có thể tái dùng sau khi xoá, rủi ro hơn lợi ích. local_only quyết ở registry từ cấu hình người vận hành (cùng gốc tin cậy với AUD-CFG-002 đã chấp nhận); adapter thật là mã ngoài lõi, buộc Protocol tự kiểm không thêm bảo đảm nào. Xem lại khi có adapter thật hoặc khi có nơi so id giữa store.
- Đường lùi: Mở lại hai dòng sổ về trạng thái mở và làm theo phương án 1

### D-022 · 2026-12-05T19:20:00+00:00 · AUD-CODE-063/064/065 (rà delta T-310..T-312): sửa, chấp nhận hay bác bỏ

- Phương án: (1) Sửa cả ba: thêm thao tác Store trả sự kiện chưa có job, bỏ nhánh khớp dính số, bỏ job của sự kiện cũ · (2) Chấp nhận 063 và 065 có hạn 2027-03-01, bác bỏ 064 vì đúng thiết kế
- Chọn: (2)
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: 064 là hành vi mong muốn (chuyển người nhiều hơn, không ít hơn); 065 lệch về phía chuyển người và chỉ `demo` gọi `receive` trần; 063 chỉ chậm với cuộc trò chuyện hàng nghìn sự kiện (41 ms ở 3000) và muốn nhanh phải đổi giao thức Store, rủi ro hơn lợi ích.
- Đường lùi: Mở lại dòng sổ và làm phương án 1 (063 cần thao tác Store mới và test song song hai store)

### D-023 · 2026-12-05T19:40:00+00:00 · AUD-CODE-054 (job dead-letter không chuyển người): trạng thái job mới hay đóng DEAD thành DONE

- Phương án: (1) Thêm `JobState.HANDED_OFF`, migration lược đồ và đổi nhiều chỗ đọc trạng thái · (2) Thêm một phương thức `Store.settle_dead_job` đóng DEAD thành DONE giữ `last_error`, quét bằng `Pipeline.sweep_dead_jobs` · (3) Quét mà không đóng job
- Chọn: (2)
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: khách không còn bị bỏ rơi khi worker chết; (3) chuyển người lặp lại sau mỗi lần người vận hành `resume` nên bị loại; (1) cần migration lược đồ mà (2) đạt cùng hành vi; trạng thái job vẫn là DONE nên mọi chỗ đọc hiện có không đổi. Đổi lại dead-letter chỉ liệt kê job chưa xử lý; lỗi gốc nằm trong `last_error` và nhật ký `pipeline.handoff` (lý do `dead_letter`).
- Đường lùi: Hoàn nguyên commit; job đã đóng vẫn là DONE hợp lệ

### D-024 · 2026-12-05T20:10:00+00:00 · AUD-CODE-008/009/011 (biên nhận muộn), CODE-028 (sổ outbox sau restore), CODE-016 (webhook nhỏ giọt): sửa hay chấp nhận có hạn

- Phương án: (1) Sửa cả năm bằng thêm bảng lịch sử đối soát, trạng thái sổ outbox mới và hạn tổng cho mỗi yêu cầu HTTP · (2) Sửa ba mục biên nhận muộn bằng thay đổi nhỏ không migration, chấp nhận có hạn CODE-028 và CODE-016
- Chọn: (2)
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: kết quả mơ hồ đến muộn thì giữ hội thoại (cách hiểu chặt hơn "chưa rõ thì giữ"), lịch sử đối soát không mất, mã nhà cung cấp thật không bị gõ tay đè; lịch sử đi chung cột `resolution_json` nên không cần migration. CODE-028 chỉ lệch sổ, không gửi trùng, và nháp vẫn cần duyệt gắn phiên bản; CODE-016 chỉ xảy ra khi lộ ra mạng, mà tài liệu đã bắt buộc proxy đệm; hạn tổng trên máy chủ đơn luồng của thư viện chuẩn là phức tạp không tương xứng.
- Đường lùi: Hoàn nguyên commit (cột `resolution_json` đọc được cả hai dạng); mở lại hai dòng chấp nhận nếu có connector thật nghe cổng mạng không qua proxy

### D-025 · 2026-12-05T20:40:00+00:00 · AUD-DEP-001 (công cụ dev không hash, setuptools không trần), AUD-CI-002 (CODEOWNERS và ruleset)

- Phương án: (1) DEP-001: ghim hash bằng `requirements-dev.txt` cài `--require-hashes` và đặt trần `setuptools<85`; hoặc để Dependabot không thấy phiên bản · CI-002: bật `require_code_owner_review` trong ruleset hoặc chấp nhận có hạn vì D-007 đặt L3
- Chọn: DEP-001 ghim hash và trần; CI-002 chấp nhận có hạn 2027-03-01, chủ dự án
- Lý do (tiêu chí chất lượng cuối): Đúng và an toàn: hash chặn gói bị thay sau khi ghim và để Dependabot đọc được phiên bản; đã thử cài `--require-hashes` trong venv sạch và dựng gói bằng `check_package.py`. Đổi ruleset là quyền repo nằm ngoài ủy quyền của PLAN; L3 (D-007) chủ ý bỏ người merge mặc định nên đòi chủ dự án review mọi PR mâu thuẫn với L3.
- Đường lùi: Hoàn nguyên commit (CI trở lại cài `ruff==` và `mypy==` trực tiếp)
