# Kết nối Zalo và các mô hình AI

Repo khởi tạo cung cấp nền tảng offline để phát triển và kiểm thử luồng tư vấn. Các tuyến kết nối thật trong tài liệu này là kế hoạch triển khai. Không có model hoặc tài khoản nào được coi là đã kết nối chỉ vì có tên trong bảng. Phạm vi chạy hiện tại được ghi trong [README](../README.md); quyết định kiến trúc và nguồn nằm trong [PLAN.vi.md](PLAN.vi.md).

## Kênh Zalo

| Tuyến | Vai trò dự kiến | Ranh giới phải giữ |
| --- | --- | --- |
| Zalo Bot API | Pilot nhóm nhỏ, hoặc nhu cầu phù hợp hạn mức được xác minh. | Bot có danh tính và token riêng; không đọc thay hộp thư tài khoản cá nhân. |
| Zalo OA OpenAPI | Tư vấn cho doanh nghiệp, có quyền và gói phù hợp. | Kiểm điều kiện tương tác, cửa sổ gửi và khả năng nhân viên tiếp quản. |
| Trình duyệt với Zalo cá nhân | Nhánh nghiên cứu riêng nếu có cơ sở phù hợp. | Không thuộc connector production mặc định; không dùng delay/nick phụ làm bảo đảm tuân thủ. |

Thông tin được kiểm tra ngày 01/12/2026: Bot Basic miễn phí, tối đa 3 bot và mỗi bot tối đa 50 người dùng; trang công bố hạn mức 3.000 tin gửi/tháng. Phạm vi phân bổ quota cần kiểm tại tài khoản. Pro hiển thị 129.000 đồng/tháng nhưng còn “sắp ra mắt”. [S01], [S02]

Với OA, 7 ngày là cửa sổ gửi tin tư vấn qua OpenAPI từ tương tác hợp lệ cuối; 48 giờ là cửa sổ miễn phí. Không dùng giới hạn của OA Manager hoặc của OA cho Bot API khi chưa có tài liệu phù hợp. Kênh chính thức vẫn phải tuân thủ chính sách gửi tin. [S04], [S05]

### Điều kiện hoàn thành một connector

1. Chuẩn hóa đúng tài khoản kênh, hội thoại, người nhận, message ID, thời gian và loại sự kiện.
2. Xác thực inbound theo đúng tài liệu của kênh; Bot dùng secret token header, OA có cơ chế chữ ký riêng. [S09], [S10]
3. Lưu bền vững và chống trùng trước ACK; không đợi model trong webhook.
4. Quản lý credential và quyền tối thiểu. OA phải có rotation trước pilot. [S08]
5. Áp điều kiện gửi tại sender; nhận biết người dùng chặn/yêu cầu dừng và takeover.
6. Chuẩn hóa thành công, lỗi xác định và trạng thái chưa biết kết quả; đối soát thay vì retry mù.
7. Sự kiện không có văn bản (sticker, ảnh, tệp) bị lõi từ chối với `ValueError`, nên không tăng version hội thoại. Connector phải tự chuẩn hóa hoặc ghi nhận loại sự kiện này, và quyết định có vô hiệu hóa nháp đang chờ hay không, thay vì bỏ qua âm thầm.
8. Định danh kênh (tenant, tài khoản, hội thoại, khách, event ID) được so sánh đúng từng ký tự; lõi từ chối khoảng trắng ngoài thay vì tự cắt. Connector phải chuẩn hóa nhất quán trước khi tạo khóa.
9. Kiểm thử trên tài khoản và người dùng thử đã được cho phép. Demo offline không thay bằng chứng này.

## Ba nhánh AI độc lập

| Nhánh | Cách truy cập | Việc cần kiểm chứng |
| --- | --- | --- |
| API | Native API hoặc endpoint tương thích qua ModelAdapter. | Giao thức, credential, schema, tool calling, usage, quota và phạm vi dữ liệu. |
| CLI | Chạy binary có chế độ không tương tác qua runner riêng. | Quyền dùng credential, phiên bản CLI, parser, sandbox, deadline và process con. |
| Local runtime | Deployment do mình kiểm soát, chẳng hạn Ollama hoặc vLLM. | Model thực, giấy phép, khả năng, phần cứng, egress và toàn bộ pipeline xử lý dữ liệu. |

CLI là công cụ bao quanh model, không phải tên model. Có cùng tên nhà cung cấp không có nghĩa API và CLI dùng chung schema, quota hoặc quyền truy cập. Tài liệu Claude Code, Codex và Gemini CLI mô tả định dạng đầu ra khác nhau; từng runner cần parser và kiểm thử riêng. [S14], [S16], [S17]

Quyền chạy CLI bằng thuê bao cho một người không tự trở thành quyền xây backend phục vụ khách hàng. Với Claude, cần phân biệt người dùng tự đăng nhập vào binary nguyên bản và nhà phát triển dùng credential thuê bao để phục vụ yêu cầu thay người khác. Xác minh auth mode và entitlement cho đúng cách triển khai; chế độ nháp không thay thế việc này. [S15]

## Danh mục tích hợp dự kiến

| Đợt | Mục tiêu | Phạm vi chứng nhận |
| --- | --- | --- |
| MVP | Một primary và một fallback từ các deployment phù hợp. | 2–3 deployment được kiểm thử cho nghiệp vụ hẹp; không cam kết mọi model ngay ngày đầu. |
| Mở rộng API | OpenAI, Anthropic, Google; bổ sung DeepSeek, Qwen, Mistral và các provider có giao diện hợp lệ. | Từng model ID, endpoint, version, khả năng và điều khoản dữ liệu. |
| Mở rộng CLI | Claude Code, Codex, Gemini CLI theo nhu cầu đã xác minh. | Parser, exit code, timeout, refusal, usage và phiên bản binary. |
| Mở rộng local | Model phù hợp chạy qua Ollama; vLLM khi có nhu cầu phục vụ lớn. | Giấy phép, RAM/VRAM, chất lượng tiếng Việt, context và concurrency thực. |
| Sau v1 | Embeddings, reranker, vision, ASR/TTS và nhà cung cấp mới. | Port chuyên biệt và bộ eval riêng cho từng modality. |

Native API và tuyến tương thích có khác biệt; tránh mặc định mọi endpoint hỗ trợ toàn bộ tính năng. DeepSeek, Qwen và Mistral có tài liệu tuyến API, còn LiteLLM liệt kê nhiều provider. Ollama chỉ hỗ trợ một tập con giao diện OpenAI; vLLM cần cấu hình phù hợp loại model. [S18], [S19], [S20], [S21], [S22], [S23], [S26], [S27]

## Quy trình thêm deployment

1. Đăng ký provider, model ID/version, adapter version, endpoint, transport và credential reference.
2. Ghi capability, data policy, entitlement, ngân sách, deadline và concurrency; không dùng secret thô trong cấu hình được commit.
3. Chạy contract test cho thành công, thiếu capability, refusal, timeout, quota, output sai và hủy tác vụ.
4. Chạy eval tiếng Việt trên dữ liệu giữ riêng; so sánh chất lượng, độ trễ và chi phí mỗi ca giải quyết.
5. Chỉ cho phép chế độ/nhóm nghiệp vụ đã đạt chuẩn. Fallback phải qua cùng các ràng buộc dữ liệu và chất lượng.

Với local-only, kiểm cả embeddings, OCR, reranker, telemetry và tệp; không chỉ model chat. Không tự chuyển dữ liệu lên cloud khi local lỗi. Với CLI, truyền request qua stdin/danh sách đối số, giới hạn công cụ và process, tách phiên giữa khách, không ghép tin khách thành lệnh shell.

## Ghép với các dự án liên quan

X-Orchestra có thể cung cấp contract hoặc runner cho developer/operator sau audit mã và giấy phép. Social manager có thể cung cấp connector có data contract và ACL; mỗi kênh chỉ có một nơi chịu trách nhiệm tự gửi. X-Working/Agent Desktop có thể làm nơi giám sát và tri thức được phép. Những kết nối này đều là phạm vi dự kiến, không phải tính năng đã triển khai trong bản khởi tạo.


## Nguồn tham khảo

Các mã nguồn theo [danh mục đầy đủ trong kế hoạch](PLAN.vi.md#nguồn-tham-khảo-chính-thức), đối chiếu ngày 01/12/2026. Kiểm tra lại chính sách và giới hạn tại thời điểm tích hợp.

- [S01] Zalo Bot Platform.
- [S02] Zalo Platform hướng dẫn tạo Bot.
- [S04] Zalo OA tin tư vấn.
- [S05] Zalo OA chính sách tương tác.
- [S08] Zalo OA xác thực và ủy quyền.
- [S09] Zalo OA sự kiện người dùng gửi tin.
- [S10] Zalo Bot setWebhook.
- [S14] Claude Code programmatic execution.
- [S15] Claude Code legal and compliance.
- [S16] Codex non interactive mode.
- [S17] Gemini CLI headless mode.
- [S18] OpenAI migrate to Responses.
- [S19] Gemini OpenAI compatibility.
- [S20] DeepSeek API quick start.
- [S21] Alibaba Cloud Qwen OpenAI compatibility.
- [S22] Mistral conversations.
- [S23] LiteLLM supported providers.
- [S26] Ollama OpenAI compatibility.
- [S27] vLLM online serving.

[S01]: https://bot.zaloplatforms.com/
[S02]: https://docs.zaloplatforms.com/docs/BOT/create_bot
[S04]: https://oa.zalo.me/home/documents/guides/tin-tu-van
[S05]: https://oa.zalo.me/home/documents/vie/policy/tuong-tac-cua-oa-voi-nguoi-dung
[S08]: https://docs.zaloplatforms.com/docs/OA/bat-dau/xac-thuc-va-uy-quyen-cho-ung-dung-new
[S09]: https://docs.zaloplatforms.com/docs/OA/webhook/tin-nhan/su-kien-nguoi-dung-gui-tin-nhan
[S10]: https://docs.zaloplatforms.com/docs/BOT/apis/setWebhook
[S14]: https://code.claude.com/docs/en/headless
[S15]: https://code.claude.com/docs/en/legal-and-compliance
[S16]: https://learn.chatgpt.com/docs/non-interactive-mode
[S17]: https://geminicli.com/docs/cli/headless/
[S18]: https://developers.openai.com/api/docs/guides/migrate-to-responses
[S19]: https://aistudio.google.com/docs/openai
[S20]: https://api-docs.deepseek.com/
[S21]: https://www.alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope
[S22]: https://docs.mistral.ai/inference/conversations
[S23]: https://docs.litellm.ai/docs/providers
[S26]: https://docs.ollama.com/api/openai-compatibility
[S27]: https://docs.vllm.ai/en/latest/serving/online_serving/
