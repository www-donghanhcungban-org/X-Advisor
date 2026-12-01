# Kế hoạch phát triển nền tảng tư vấn Zalo đa mô hình AI

_Ngày 01 tháng 12 năm 2026   |   Phiên bản kế hoạch 1.0_

**Đề xuất chính:** phát triển một ứng dụng tư vấn có thể thay đổi nhà cung cấp AI qua adapter, dùng kênh Zalo chính thức, quản lý tri thức có nguồn và giữ quyền gửi tin ở tầng ứng dụng. Tên làm việc đề xuất là **X-Advisor**. Ứng dụng này có thể dùng chung giao diện kết nối AI với X-Orchestra, đồng thời giữ vòng đời hội thoại khách hàng độc lập.

Mục tiêu là chuyển bản ý tưởng Claude trong ảnh thành kế hoạch có thể giao cho đội phát triển: xác định phạm vi, phần mềm cần xây, dữ liệu cần chuẩn bị, thứ tự triển khai, ngân sách dự toán và điều kiện nghiệm thu. Hỗ trợ đa mô hình được hiểu là khả năng mở rộng qua giao diện hợp lệ và kiểm thử; từng mô hình chỉ nhận nhiệm vụ phù hợp với khả năng và quyền sử dụng đã xác minh.

## Mục lục

- [1 Các quyết định nên chốt](#1-các-quyết-định-nên-chốt)
- [2 Những điểm cần sửa sau nghiên cứu](#2-những-điểm-cần-sửa-sau-nghiên-cứu)
- [3 Phạm vi sản phẩm và chế độ vận hành](#3-phạm-vi-sản-phẩm-và-chế-độ-vận-hành)
- [4 Thiết kế để mở rộng tới nhiều mô hình AI](#4-thiết-kế-để-mở-rộng-tới-nhiều-mô-hình-ai)
- [5 Kiến trúc và luồng xử lý](#5-kiến-trúc-và-luồng-xử-lý)
- [6 Dữ liệu sản phẩm kho kiến thức và trí nhớ](#6-dữ-liệu-sản-phẩm-kho-kiến-thức-và-trí-nhớ)
- [7 Độ tin cậy và kiểm soát quyền gửi](#7-độ-tin-cậy-và-kiểm-soát-quyền-gửi)
- [8 Chính sách chọn model và kiểm soát chi phí](#8-chính-sách-chọn-model-và-kiểm-soát-chi-phí)
- [9 Màn hình quản trị cần có](#9-màn-hình-quản-trị-cần-có)
- [10 Cấu trúc mã nguồn hợp đồng dữ liệu và kiểm soát phiên bản](#10-cấu-trúc-mã-nguồn-hợp-đồng-dữ-liệu-và-kiểm-soát-phiên-bản)
- [11 Lộ trình phát triển theo tuần](#11-lộ-trình-phát-triển-theo-tuần)
- [12 Backlog có thể chuyển thành issue](#12-backlog-có-thể-chuyển-thành-issue)
- [13 Bộ nghiệm thu và lộ trình tự gửi](#13-bộ-nghiệm-thu-và-lộ-trình-tự-gửi)
- [14 Hạ tầng bảo vệ dữ liệu và vận hành](#14-hạ-tầng-bảo-vệ-dữ-liệu-và-vận-hành)
- [15 Dự toán chi phí và cách đo hiệu quả](#15-dự-toán-chi-phí-và-cách-đo-hiệu-quả)
- [16 Ghép vào hệ sinh thái dự án hiện có](#16-ghép-vào-hệ-sinh-thái-dự-án-hiện-có)
- [17 Công việc triển khai đầu tiên](#17-công-việc-triển-khai-đầu-tiên)
- [Nguồn tham khảo chính thức](#nguồn-tham-khảo-chính-thức)

## 1 Các quyết định nên chốt

| **Quyết định** | **Phương án đề xuất** |
| --- | --- |
| Kênh thử nghiệm | Zalo Bot API cho nhóm nhỏ nếu đáp ứng giới hạn; dùng OA ngay nếu đã có OA và khách hàng đang ở đó. |
| Kênh kinh doanh | Zalo OA OpenAPI với tài khoản đủ quyền, gói phù hợp và cơ chế nhân viên tiếp quản. |
| Kết nối AI | Ba nhánh độc lập: API, CLI và local runtime. Một model chính, một model dự phòng đạt chuẩn cho mỗi nghiệp vụ. |
| Vai trò X-Orchestra | Giữ hướng điều phối CLI cho developer/operator; tái sử dụng contract hoặc runner sau khi kiểm tra mã nguồn và giấy phép. |
| Cách vận hành ban đầu | Soạn nháp và người duyệt. Tự gửi chỉ mở cho tổ hợp kênh, model và nhóm câu hỏi đã được nghiệm thu. |
| Nền tảng kỹ thuật | Python, FastAPI, PostgreSQL, pgvector, worker và React. Docker Compose trên Ubuntu cho giai đoạn đầu. |
| Lộ trình | Pilot có người duyệt khoảng tuần 4; MVP 4–6 tuần; bản v1 8–12 tuần theo nhân lực và điều kiện ở mục 11. |

**Phạm vi thành công của MVP:** một đơn vị kinh doanh, một kênh chính thức, hội thoại văn bản, kho sản phẩm và FAQ đã duyệt, 2–3 deployment AI được kiểm thử, duyệt nháp, tiếp quản, nhật ký và phục hồi khi lỗi. Hỗ trợ mọi nhà cung cấp ngay ngày đầu, nhiều kênh cùng lúc hoặc tự gửi mọi tình huống không nằm trong cam kết MVP.

## 2 Những điểm cần sửa sau nghiên cứu

### 2 1 Có thêm lựa chọn Zalo Bot chính thức

Zalo đã công bố Bot Platform riêng. Trang gói dịch vụ ghi Basic miễn phí, tối đa 3 bot, mỗi bot tối đa 50 người dùng và hạn mức gửi 3.000 tin nhắn mỗi tháng. Phạm vi phân bổ quota cần kiểm tra tại tài khoản khi triển khai. Pro đang hiển thị mức 129.000 đồng/tháng cùng trạng thái sắp ra mắt, vì vậy không dùng gói này làm giả định mua được ngay. [S01]

Bot được tạo với danh tính riêng, có token, nhận tin qua long polling hoặc webhook. Đây là tuyến tích hợp bổ sung; tài liệu tạo bot không cấp khả năng đọc hộp thư Zalo cá nhân sẵn có. Khi chuyển từ Bot sang OA, phải thiết kế lại onboarding và liên kết khách hàng có xác minh, vì không thể mặc định hai kênh dùng cùng một định danh. [S02]

### 2 2 OA phù hợp kinh doanh nhưng vẫn có điều kiện

Bảng giá OA hiện công bố gói Tăng trưởng 2.500.000 đồng/năm và Toàn diện 6.000.000 đồng/năm. Đây là phí OA, chưa bao gồm AI, hạ tầng và công phát triển. Khả năng tích hợp OpenAPI, hạn mức và tài khoản xác thực phải được kiểm tra theo gói thực tế. [S03]

Tin tư vấn qua OA OpenAPI có cửa sổ 7 ngày kể từ tương tác hợp lệ cuối; 48 giờ là cửa sổ miễn phí, không phải cùng một giới hạn. OA Manager có quy định khác. Chính sách này cần được kiểm tra lại ở thời điểm gửi, nhất là bản nháp đã chờ duyệt lâu; không tự áp các mốc OA sang Bot API. [S04]

Kênh chính thức vẫn có thể bị hạn chế hoặc khóa khi vi phạm. Hệ thống phải xử lý dừng nhận tin, nội dung không phù hợp và phản hồi tiêu cực. Với tài khoản cá nhân, tài liệu hỗ trợ Zalo có nêu rủi ro liên quan công cụ bên thứ ba và hành vi tự động. Dùng nick phụ hoặc trì hoãn ngẫu nhiên không tạo bảo đảm tuân thủ. [S05], [S06]

### 2 3 CLI không đồng nghĩa với quyền dùng thuê bao làm backend

Claude Code, Codex và Gemini CLI đều có chế độ không tương tác, nhưng định dạng kết quả khác nhau. Claude có JSON và schema; Codex có JSONL sự kiện cùng schema cho kết quả cuối; Gemini JSON chứa envelope response và thống kê. Cần adapter riêng để xử lý thành công, từ chối, thiếu dữ liệu, timeout và phiên bản CLI. [S14], [S16], [S17]

Anthropic phân biệt việc một người dùng tự đăng nhập vào binary Claude Code nguyên bản với việc nhà phát triển dùng credential thuê bao để phục vụ yêu cầu thay người khác. Với sản phẩm/dịch vụ dùng Claude, tài liệu hướng dẫn API key hoặc cloud provider được hỗ trợ. Vì vậy, phương án bot phục vụ khách hàng phải kiểm tra quyền cho đúng credential mode; chạy nháp chỉ kiểm soát chất lượng, không tự giải quyết quyền sử dụng. [S15]

### 2 4 Các giả định cần bỏ khỏi bản gốc

| **Giả định trong bản ý tưởng** | **Điều chỉnh để phát triển** |
| --- | --- |
| Chỉ cần kiểm tra tên khách | Dùng ID của tài khoản kênh, hội thoại và người nhận; tên chỉ giúp nhân viên nhận diện. |
| Một lời gọi Claude và bộ lọc là đủ | Bổ sung inbox, queue, dữ liệu có phiên bản, approval, outbox, trạng thái gửi và đối soát. |
| Đúng 95 phần trăm trên 30–50 câu là đủ | Đánh giá theo nhóm ý định và mức độ lỗi; tách bộ chỉnh prompt với bộ nghiệm thu độc lập. |
| Nhiều AI đồng ý thì có thể tự gửi | Quyết định phải dựa trên dữ liệu chuẩn và quy tắc độc lập; nhiều model có thể cùng sai. |
| Hết quota thì đổi sang model bất kỳ | Chỉ fallback tới deployment đủ khả năng, đủ quyền xử lý dữ liệu và còn ngân sách. |
| Lưu toàn bộ lịch sử mãi mãi | Có thời hạn lưu, phân quyền, quyền xóa và tách tri thức doanh nghiệp khỏi dữ liệu cá nhân. |

## 3 Phạm vi sản phẩm và chế độ vận hành

### 3 1 Các nhu cầu thuộc MVP

- Trả lời giờ làm việc, địa chỉ, cách liên hệ, cách đặt hàng và FAQ đã duyệt.

- Tìm sản phẩm theo nhu cầu; hỏi thêm thông tin khi chưa xác định đúng mã hoặc biến thể.

- Lấy giá từ dữ liệu hiện hành, kèm đơn vị, điều kiện thuế, phí và hiệu lực khi có.

- Giải thích chính sách bảo hành, vận chuyển, đổi trả theo nguồn đã được duyệt.

- Tạo bản nháp, cho phép nhân viên sửa, duyệt, tiếp quản và xem căn cứ.

- Ghi nhận lý do chuyển người, model đã dùng, độ trễ và chi phí hoặc trạng thái chưa xác định chi phí.

Các tác vụ ghi vào hệ thống kinh doanh như chốt đơn, giảm giá ngoài quy định, hoàn tiền, hủy đơn hoặc thay đổi thông tin thanh toán được để ở giai đoạn sau và cần quyền riêng. Ảnh, giọng nói, nhóm chat và nhiều thương hiệu cùng tài khoản chỉ triển khai sau khi luồng văn bản đã ổn định.

### 3 2 Bốn chế độ tăng dần

| **Chế độ** | **Hành vi** | **Điều kiện sử dụng** |
| --- | --- | --- |
| Phát lại | Chạy trên hội thoại mẫu hoặc dữ liệu đã ẩn danh; không gửi. | Dùng để phát triển adapter và đo chất lượng. |
| Quan sát | Nhận sự kiện thực, tạo đề xuất nội bộ song song với nhân viên. | Có quyền xử lý dữ liệu và người phụ trách đánh giá. |
| Duyệt nháp | Nhân viên xem, sửa và duyệt từng câu trả lời. | Approval gắn đúng nội dung, người nhận, phiên bản ngữ cảnh. |
| Tự gửi giới hạn | Tự trả lời một số nhóm câu hỏi đủ điều kiện. | Qua bộ kiểm thử, canary, ngân sách, cửa sổ gửi và kiểm tra cuối. |

Mỗi cấu hình phát hành có bốn chiều: **connector × deployment AI × nhóm nghiệp vụ × chế độ vận hành**. Một model có thể được tự trả lời FAQ trên Bot API nhưng chỉ được soạn nháp báo giá trên OA. Đổi model, prompt, adapter hoặc nguồn chính sách quan trọng phải kích hoạt đánh giá lại phần bị ảnh hưởng.

## 4 Thiết kế để mở rộng tới nhiều mô hình AI

### 4 1 Tách đúng các khái niệm

| **Thành phần** | **Ví dụ** | **Điều phải quản lý** |
| --- | --- | --- |
| Nhà cung cấp | OpenAI, Anthropic, Google, DeepSeek | Điều khoản, quota, quyền truy cập, chính sách dữ liệu. |
| Mô hình | Một model ID và snapshot cụ thể | Chất lượng, khả năng, context, tốc độ, phiên bản. |
| CLI hoặc harness | Claude Code, Codex, Gemini CLI | Process, công cụ được phép, auth, đầu ra và version. |
| Giao thức API | Responses, Messages, Gemini native, compatible | Thông điệp, schema, streaming, lỗi và usage. |
| Runtime tự quản | Ollama hoặc vLLM | Model cài thực tế, CPU hoặc GPU, RAM, mạng, concurrency. |

Nền tảng không nên ép toàn bộ model về một bộ tính năng thấp nhất. Giao diện chung phục vụ nghiệp vụ, còn phần mở rộng theo nhà cung cấp được giữ trong adapter. OpenAI Responses, Gemini native và các endpoint tương thích có sự khác nhau; chọn giao thức theo nhu cầu thực và kiểm thử contract. [S18], [S19]

### 4 2 Danh mục tích hợp theo đợt

| **Nhóm** | **Cách kết nối dự kiến** | **Phạm vi chứng nhận** |
| --- | --- | --- |
| OpenAI và Codex | API native; CLI là implementation độc lập. | Chọn deployment cụ thể và test kết quả cuối, tool, quota. |
| Claude và Claude Code | Messages API hoặc CLI phù hợp quyền sử dụng. | Không dùng credential thuê bao như API key chung. |
| Gemini và Gemini CLI | API native, compatible hoặc runner CLI. | Kiểm tra envelope JSON, schema và cơ chế auth riêng. |
| DeepSeek, Qwen, Mistral, Grok | Native hoặc compatible qua adapter trực tiếp hoặc LiteLLM. | Bổ sung từng deployment; không xem hỗ trợ hãng là đã test mọi model. |
| Kimi, GLM và nhà cung cấp mới | Plugin adapter khi có giao diện hợp lệ. | Kiểm tra endpoint, quyền, dữ liệu và contract trước pilot. |
| Qwen, Llama, Gemma hoặc model mở | Ollama trước; vLLM khi có nhu cầu phục vụ lớn. | Xác minh giấy phép model, phần cứng, tiếng Việt và khả năng thực. |
| Embeddings và reranker | Port riêng cho lập chỉ mục và xếp hạng. | Phiên bản index độc lập; thay model chat không buộc đổi embeddings. |
| Vision, ASR, TTS hoặc sinh ảnh | Port chuyên biệt và pipeline phù hợp. | Giai đoạn sau; không gửi nội dung sang model thiếu modality. |

Các tuyến tương thích của DeepSeek, Qwen và Mistral đã được công bố trong tài liệu chính thức; LiteLLM cũng liệt kê nhiều provider và runtime. Điều này giúp mở rộng kết nối, nhưng không thay thế bộ kiểm thử riêng của sản phẩm. [S20], [S21], [S22], [S23]

Ollama chỉ cam kết một tập con giao diện OpenAI. vLLM yêu cầu loại model và cấu hình phù hợp, chẳng hạn chat template. Nhãn local phải phản ánh deployment thật: chạy qua phần mềm có thể kết nối cloud không tự có nghĩa mọi dữ liệu ở lại máy. [S26], [S27]

### 4 3 Hợp đồng ModelAdapter

Giao diện tối thiểu gồm `describe_capabilities`, `health`, `generate` và `cancel`; `stream` là tùy chọn. Yêu cầu đầu vào chứa nhiệm vụ, thông điệp, các phần nội dung có kiểu, schema mong muốn, ngân sách token, deadline, chính sách dữ liệu và công cụ được phép. Không nhúng bí mật kênh Zalo vào request cho model.

Kết quả chuẩn hóa gồm `text`, `structured`, `tool_calls`, `finish_reason`, `refusal`, `usage`, `latency_ms`, `provider_request_id` và `validation_errors`. Usage hoặc chi phí không có phải ghi `unknown` hoặc `estimated`; không gán thành 0. Lỗi được ánh xạ thành các nhóm authentication, rate_limit, timeout, context_limit, unsupported_capability, invalid_output và provider_failure.

| **Thông tin deployment** | **Nội dung phải lưu** |
| --- | --- |
| Danh tính | provider, model_id, model_version, adapter_version, endpoint và transport. |
| Khả năng | text, schema, tool calling, vision, audio, streaming, context_limit, output_limit. |
| Quyền sử dụng | credential_ref, credential_mode, mục đích được phép, entitlement_status, ngày rà soát. |
| Phạm vi dữ liệu | Nhãn dữ liệu được phép, tenant, vùng triển khai, chính sách lưu và tuyến fallback. |
| Vận hành | Timeout, concurrency, quota, ngân sách, health, giá và ngày hiệu lực của giá. |
| Chứng nhận | Bộ eval, điểm theo nghiệp vụ, nhóm được phép, trạng thái shadow hoặc auto-send. |

Khả năng cần được khai báo, kiểm tra bằng capability probe và xác nhận bằng test. Nếu model không có native schema, có thể dùng parse và validate với một lần sửa giới hạn; thất bại thì chuyển người. Cơ chế này không tương đương bảo đảm schema gốc. Nếu không có tool calling, workflow vẫn có thể chủ động tra giá bằng code rồi đưa dữ kiện cho model diễn đạt.

### 4 4 CLI runner cần được kiểm soát

- Chạy executable bằng danh sách đối số và stdin; không ghép nguyên tin khách vào một chuỗi shell.

- Mỗi tác vụ có thư mục và môi trường riêng; không tự nạp cấu hình, plugin hoặc nội dung không tin cậy từ repo khác.

- Giới hạn thời gian, số lượt model, dung lượng stdout, CPU và RAM; khi hủy phải xử lý cả process con.

- Chỉ cho đọc dữ liệu cần thiết. Công cụ ghi file, shell, browser hoặc MCP phải có allowlist theo nhiệm vụ.

- Không chia session giữa khách hàng; lịch sử chuẩn thuộc ứng dụng, không phụ thuộc session ẩn của CLI.

- Pin phiên bản CLI, kiểm tra parser sau nâng cấp, ghi nhận quota và cách tính phí theo auth mode thực tế.

## 5 Kiến trúc và luồng xử lý

### 5 1 Các mô đun chính

| **Mô đun** | **Trách nhiệm** | **Dữ liệu hoặc đầu ra** |
| --- | --- | --- |
| Channel adapters | Nhận và gửi theo API riêng của Bot hoặc OA. | Sự kiện chuẩn hóa; ID kênh; kết quả gửi. |
| Inbox và queue | Xác thực, lưu bền vững, chống trùng, xếp việc. | Inbound event, job, attempt, lease. |
| Conversation service | Lịch sử, thứ tự, version, chủ hội thoại. | Snapshot và trạng thái nhân viên tiếp quản. |
| Knowledge service | Tra dữ liệu sản phẩm và nội dung đã duyệt. | Fact có nguồn, phiên bản và thời hạn. |
| Model router | Chọn deployment đủ điều kiện và quản lý budget. | Model run cùng usage và tuyến dự phòng. |
| Workflow và validator | Điều phối soạn nháp, kiểm tra dữ kiện và chính sách. | ReplyProposal; kết quả kiểm tra độc lập. |
| Approval và sender | Duyệt nội dung, ghi outbox, kiểm tra cuối và gửi. | Approval; send_attempt; provider_message_id. |
| Dashboard và audit | Vận hành, phản hồi, chất lượng và truy vết. | Nhật ký, eval, chỉ số, cảnh báo. |

### 5 2 Luồng một hội thoại

1. Connector nhận webhook, xác minh theo đúng cơ chế kênh và lưu nguyên sự kiện cần thiết trong giao dịch.

2. Tạo hoặc nhận diện sự kiện trùng bằng ID nguồn; ghi job bền vững rồi phản hồi webhook. Không chờ model trả lời.

3. Worker lấy job theo hội thoại, gộp các tin liên tiếp trong khoảng cấu hình, chụp context version và kiểm tra takeover.

4. Tra sản phẩm, giá, tồn kho hoặc chính sách. Lấy đúng các đoạn tri thức được phép cho khách và đơn vị kinh doanh.

5. Router chọn một deployment đạt yêu cầu. Workflow chỉ cấp dữ kiện tối thiểu và công cụ đọc đã cho phép.

6. Model tạo đề xuất trả lời, hỏi thêm hoặc chuyển người, kèm mã nguồn dữ kiện sử dụng.

7. Validator kiểm tra cấu trúc, dữ kiện, độ mới, nội dung cam kết và các trường còn thiếu. Policy quyết định nháp hay đủ điều kiện tự gửi.

8. Với bản nháp, nhân viên duyệt hoặc sửa. Phiếu duyệt gắn nội dung, người nhận, version và thời hạn.

9. Ghi outbox trong giao dịch. Sender kiểm tra lại tương tác hợp lệ, trạng thái chặn hoặc yêu cầu dừng nhận tin, cửa sổ gửi, version, chủ hội thoại, budget và kill switch ngay trước thao tác gửi.

10. Lưu ID tin gửi, kết quả hoặc trạng thái chưa xác định. Đưa lỗi có thể xử lý vào luồng đối soát; ghi chỉ số và phản hồi chất lượng.

OA yêu cầu webhook trả HTTP 200 trong tối đa 2 giây. Đề xuất mục tiêu nội bộ p95 dưới 500 ms sau khi lưu bền vững, để chừa dư địa mạng và tải; đây là mục tiêu phải đo. Nếu không thể lưu sự kiện, không xác nhận thành công giả. Hệ thống cũng phải giám sát việc webhook bị vô hiệu hóa. [S07]

### 5 3 Stack và những phần nên tái sử dụng

MVP nên là một ứng dụng có các mô đun rõ ràng, triển khai thành API, worker và database. PostgreSQL quản lý nghiệp vụ và queue, pgvector hỗ trợ truy xuất tri thức. Mẫu `SKIP LOCKED` phù hợp cho các consumer đọc bảng queue; vẫn cần lease, retry, index và dead-letter riêng. [S29]

LiteLLM SDK có thể là implementation của ModelAdapter cho API và local. Router có sẵn cơ chế timeout, cooldown và fallback, nhưng logic cho phép dữ liệu và quyền tự gửi thuộc sản phẩm. Không bật bỏ tham số không hỗ trợ trên toàn hệ thống: một ràng buộc schema hoặc tool bị bỏ âm thầm có thể làm thay đổi hành vi. [S24], [S25]

| **Công cụ** | **Vai trò có thể dùng** | **Lựa chọn cho dự án** |
| --- | --- | --- |
| LiteLLM | Kết nối nhiều API và quản lý một phần độ tin cậy. | Dùng sau ModelAdapter; cho phép native adapter khi cần. |
| n8n | Webhook và các workflow tích hợp hệ thống. [S30] | Tùy chọn cho đồng bộ CRM hoặc thông báo; phải kiểm chứng giao nhận và quyền gửi. |
| Dify | Quản lý provider và ứng dụng AI qua giao diện. [S31] | Có thể làm nguyên mẫu; cân nhắc thêm một nền tảng nếu cần quản trị tri thức bằng UI. |
| X-Orchestra | Điều phối các CLI trong hướng dự án đã trao đổi. | Tái sử dụng contract hoặc runner sau audit; tách customer runtime. |

Redis, một workflow engine riêng hoặc Kubernetes được bổ sung khi có số liệu cho thấy DB queue, phục hồi hoặc triển khai không còn đáp ứng. Bổ sung sớm tất cả các tầng này làm tăng công vận hành trước khi có lợi ích đo được.

## 6 Dữ liệu sản phẩm kho kiến thức và trí nhớ

### 6 1 Tách dữ kiện định lượng khỏi văn bản dài

Giá, biến thể, tồn kho, điều kiện giảm giá và thời hạn bảo hành cần dữ liệu có cấu trúc. Mỗi bản ghi phải có chủ sở hữu, nguồn, thời điểm cập nhật, phạm vi áp dụng và thời gian hiệu lực. Model diễn đạt dựa trên dữ liệu đã được kiểm tra; phép tính tiền và lựa chọn thuế hoặc phí do code có quy tắc thực hiện.

| **Nhóm** | **Các trường tối thiểu** | **Cách sử dụng** |
| --- | --- | --- |
| Sản phẩm | SKU, tên, biến thể, đơn vị, thông số, trạng thái bán. | Tìm đúng sản phẩm trước khi báo giá. |
| Giá | SKU, tiền tệ, giá, VAT, phí, điều kiện, effective_from, effective_to, revision. | Tra bản giá đang hiệu lực; chặn giá hết hạn hoặc không rõ điều kiện. |
| Tồn kho | SKU, kho, số lượng hoặc trạng thái, observed_at. | Chỉ khẳng định còn hàng khi dữ liệu đủ mới theo quy tắc nghiệp vụ. |
| Chính sách | Loại chính sách, phiên bản, người duyệt, hiệu lực, nhóm sản phẩm. | Ưu tiên nguồn có thẩm quyền; xung đột thì hỏi hoặc chuyển người. |
| Tài liệu RAG | document_id, chunk_id, ACL, nguồn, phiên bản, trạng thái duyệt. | Tìm nội dung giải thích và hướng dẫn phù hợp. |

### 6 2 Pipeline nhập và duyệt tri thức

1. Nhập bảng sản phẩm hoặc tài liệu từ nguồn được chỉ định; ghi người nhập và nguồn gốc.

2. Quét loại tệp, giới hạn dung lượng, trích nội dung; OCR chỉ khi cần và không chạy mã trong tệp.

3. Chuẩn hóa SKU, đơn vị, ngày hiệu lực; phát hiện các bản giá hoặc chính sách mâu thuẫn.

4. Chủ nghiệp vụ xem và duyệt phiên bản. Chỉ nội dung được duyệt mới vào kho dùng cho khách.

5. Lập index theo tenant và quyền. Dùng tìm kiếm kết hợp từ khóa và vector khi có lợi cho tiếng Việt.

6. Đánh giá recall trên các câu hỏi chuẩn. Không đưa toàn bộ tài liệu vào mọi prompt.

7. Khi thay giá hoặc chính sách, vô hiệu cache và các bản nháp chịu ảnh hưởng; lưu lịch sử để truy vết.

Nguồn từ khách hàng gửi vào có thể dùng để hiểu yêu cầu, nhưng không được tự nâng thành chính sách doanh nghiệp. Các câu như yêu cầu bỏ qua quy tắc, tiết lộ dữ liệu hoặc sửa giá trong tệp được xử lý như nội dung không tin cậy. Dữ liệu truy xuất cũng không được quyền ghi đè chính sách hệ thống.

### 6 3 Ba lớp trí nhớ

- **Ngữ cảnh hội thoại:** các lượt gần nhất, tóm tắt có liên kết về tin gốc, sản phẩm đang nói tới và trường còn thiếu.

- **Hồ sơ khách hàng:** sở thích hoặc lịch sử có nguồn, quyền sử dụng và phạm vi khách; không suy ra danh tính từ tên trùng.

- **Tri thức doanh nghiệp:** dữ kiện sản phẩm, quy trình và chính sách được duyệt, dùng chung theo ACL.

Hướng lưu lịch sử dài hạn của X-Working nên áp dụng có phân loại. Kiến thức sản phẩm và lịch sử phiên bản có thể cần giữ lâu; dữ liệu khách hàng cần retention theo mục đích và cơ chế xóa. Khi có yêu cầu liên quan quyền dữ liệu, phải xử lý transcript, index, cache và tệp liên quan. Zalo có webhook riêng thông báo các yêu cầu này. [S13]

Mặc định thiết kế không đưa toàn bộ trí nhớ cá nhân, công việc nội bộ hoặc repo của chủ tài khoản vào câu trả lời cho khách. Muốn tái sử dụng dữ liệu từ social manager hoặc X-Working phải có connector, quyền theo nguồn và kiểm tra quyền ở thời điểm truy xuất.

## 7 Độ tin cậy và kiểm soát quyền gửi

### 7 1 Định danh và quản lý phiên bản

Khóa phạm vi hội thoại nên gồm tenant, loại kênh, channel_account_id, external_conversation_id và external_user_id. Mỗi tin mới, sự kiện takeover hoặc thay đổi nghiệp vụ quan trọng làm tăng version. Worker không giữ khóa database suốt thời gian gọi AI; nó xử lý snapshot rồi dùng so sánh version khi ghi quyết định.

Phiếu duyệt gồm draft_id, content_hash, recipient_id, channel_account_id, context_version, knowledge_revision, người duyệt và expires_at. Sửa nội dung tạo bản mới. Có tin mới hoặc giá thay đổi thì bản duyệt phải được vô hiệu hoặc kiểm tra lại. Sender tuyệt đối không dùng tên hiển thị hoặc cửa sổ browser đang mở làm nguồn định danh.

Webhook OA có ID người gửi, người nhận, tin nhắn và chữ ký nguồn; Bot có chat_id. Hai connector cần cách xác thực riêng, không sao chép công thức chữ ký giữa kênh. Bot webhook sử dụng secret token trong header theo tài liệu. [S09], [S10], [S11]

### 7 2 Inbox và outbox

Trong cùng một giao dịch, lưu trạng thái quyết định và bản ghi cần gửi. Unique key của inbound ngăn xử lý lại một sự kiện; unique key của outbox ngăn tạo thêm cùng một quyết định gửi. Queue có trạng thái pending, leased, completed, retryable và dead_letter; lease hết hạn được phục hồi có kiểm soát. Outbox giải quyết rủi ro lệch giữa ghi dữ liệu và phát sự kiện, nhưng vẫn phải xử lý trùng và thứ tự. [S28]

| **Trạng thái gửi** | **Ý nghĩa** | **Hành động** |
| --- | --- | --- |
| pending | Đã được phép, chưa gọi API. | Kiểm tra lại điều kiện cuối; có thể hủy. |
| sending | Đã bắt đầu thao tác với kênh. | Khóa attempt; không tạo sender thứ hai cho cùng quyết định. |
| sent | Có bằng chứng kênh nhận xử lý và ID tin nếu được trả. | Lưu ID, timestamp; phân biệt với đã giao hoặc đã đọc. |
| failed | Có lỗi xác định chưa gửi hoặc bị từ chối. | Sửa nguyên nhân; chỉ retry nếu an toàn theo connector. |
| delivery_unknown | Có thể đã gửi nhưng response bị mất hoặc worker chết. | Đối soát nếu kênh hỗ trợ; chờ kiểm tra khi chưa có bằng chứng. |
| cancelled | Tin mới, takeover, hết hạn hoặc kill switch đã chặn. | Không gửi lại tự động từ quyết định cũ. |

Không hứa exactly-once cho API bên ngoài khi chưa có bảo đảm idempotency tương ứng. Sau timeout ở thao tác gửi, việc đổi model hoặc thử gửi lại có thể tạo tin trùng. Retry suy luận và retry gửi tin là hai chính sách khác nhau. Nếu câu trả lời phải tách thành nhiều tin do giới hạn kênh, lưu trạng thái từng phần và xử lý trường hợp đã gửi một phần.

### 7 3 Nhân viên tiếp quản và dừng khẩn cấp

Khi nhân viên nhận xử lý, đặt human_owned, tăng version, hủy draft và outbox chưa gửi. Kiểm tra này phải có tại sender. Với OA, sự kiện gửi tin từ công cụ chat quản trị có admin_id, có thể dùng để phát hiện tiếp quản ngoài dashboard; cần kiểm thử tình huống đồng thời trên tài khoản thực. [S12]

Nút dừng toàn hệ thống, từng kênh hoặc từng nhóm nghiệp vụ ngăn các lần gửi mới tại điểm kiểm tra cuối. Không hứa thu hồi được yêu cầu đã được nhà cung cấp nhận trước lúc dừng. Cần hiển thị rõ những attempt đang bay và chưa biết kết quả.

### 7 4 Vòng đời token và quyền công cụ

Token OA có cơ chế refresh và rotation; tài liệu hiện ghi access token 25 giờ, refresh token dùng một lần và thời hạn 3 tháng. Dùng một tác vụ giữ khóa refresh và lưu cả cặp mới nguyên tử để tránh hai worker làm hỏng trạng thái. Bot token và credential AI có vòng đời riêng. [S08]

Model không giữ secret gửi Zalo và không gọi sender trực tiếp. Công cụ nghiệp vụ ban đầu chỉ đọc. Tra thông tin đơn hàng cá nhân cần cơ chế xác minh quyền khách đối với đơn đó; biết tên hoặc số điện thoại chưa đủ để trả toàn bộ dữ liệu. Các thao tác tài chính hoặc sửa đơn cần approval riêng khi được đưa vào phạm vi sau này.

## 8 Chính sách chọn model và kiểm soát chi phí

### 8 1 Thứ tự chọn

Router lọc theo thứ tự: được phép xử lý loại dữ liệu này, đủ khả năng, đạt ngưỡng chất lượng của nghiệp vụ, còn quota và ngân sách, đáp ứng deadline, rồi mới tối ưu chi phí. Chính sách gắn với deployment cụ thể và được version hóa.

| **Tình huống** | **Đường xử lý đề xuất** |
| --- | --- |
| FAQ đã duyệt và không phụ thuộc khách | Có thể dùng mẫu cố định hoặc model tiết kiệm, kèm kiểm tra nguồn. |
| Hỏi giá hoặc tồn kho | Tool đọc dữ liệu chuẩn; chèn số liệu bằng template, model chỉ diễn đạt phần cần thiết. |
| Tư vấn nhiều tiêu chí hoặc hỏi nhiều ý | Model chất lượng cao đã qua eval; chỉ thêm reviewer nếu chứng minh được lợi ích. |
| Thiếu thông tin sản phẩm | Hỏi lại; không suy đoán biến thể hoặc tự chọn mức giá thuận tiện. |
| Khiếu nại hoặc ngoại lệ chính sách | Tạo tóm tắt và chuyển người có thẩm quyền. |
| Dữ liệu phải ở nội bộ | Chọn deployment local được duyệt hoặc chuyển người; không fallback lên cloud. |
| Nhà cung cấp lỗi | Thử lại có giới hạn hoặc fallback đủ điều kiện; cuối cùng giữ nháp hoặc handoff. |

Mặc định chỉ một responder cho một lượt trả lời. Không gọi toàn bộ model cho mọi tin, vì làm tăng độ trễ, chi phí và số nơi nhận dữ liệu. Một model thứ hai hữu ích khi bộ thử nghiệm chứng minh nó giảm lỗi với chi phí chấp nhận được. Đồng thuận giữa model không thay thế kiểm tra giá hoặc chính sách.

### 8 2 Giới hạn bắt buộc

- Một tầng sở hữu retry, tránh SDK, gateway và worker cùng nhân số lần gọi.

- Giới hạn tổng lần thử, tổng token và thời gian theo job; lỗi quyền hoặc cấu hình sai không retry vòng lặp.

- Giữ trước ngân sách dự kiến, quyết toán theo usage thực; hiển thị riêng estimated và measured.

- Cảnh báo khi đạt 50, 80 và 95 phần trăm ngân sách dự toán; mức dừng cứng được cấu hình theo nhu cầu.

- Cache khóa theo tenant, quyền, phiên bản tri thức và giá; không dùng cache hết hạn cho thông tin thay đổi nhanh.

- Fallback không được dùng để vượt từ chối an toàn, quyền dữ liệu hoặc quota của một tài khoản bằng tài khoản khác.

## 9 Màn hình quản trị cần có

| **Màn hình** | **Chức năng nghiệm thu** |
| --- | --- |
| Hội thoại | Lịch sử, chủ xử lý, trạng thái bot, bản nháp, người nhận và kênh rõ ràng. |
| Duyệt trả lời | Nội dung, nguồn dữ kiện, thông tin còn thiếu; sửa, duyệt, từ chối, chuyển người. |
| Sản phẩm và tri thức | Nhập dữ liệu, duyệt phiên bản, xem mâu thuẫn, hiệu lực và người phụ trách. |
| Kết nối AI | Deployment, khả năng, auth mode, trạng thái chứng nhận, quota, health và routing. |
| Kết nối Zalo | Trạng thái webhook, token, tài khoản, quyền, giới hạn gửi và sự kiện lỗi. |
| Chất lượng | Bộ câu hỏi, điểm theo ý định, lỗi giá, lỗi nguồn, tỷ lệ sửa nháp và handoff. |
| Chi phí và độ trễ | Theo provider, model, ngày, nhóm câu hỏi; chi phí mỗi hội thoại và mỗi ca giải quyết. |
| Nhật ký và sự cố | Truy vết từ inbound đến gửi, delivery_unknown, retry, takeover và kill switch. |

Màn hình vận hành ưu tiên thông tin giúp người duyệt quyết định. Các trường kỹ thuật như request ID, token raw hoặc cấu hình endpoint đặt ở khu vực quản trị phù hợp. Không để khóa bí mật, dữ liệu suy luận nội bộ hoặc cấu hình hạ tầng xuất hiện trong câu trả lời cho khách.

## 10 Cấu trúc mã nguồn hợp đồng dữ liệu và kiểm soát phiên bản

### 10 1 Ranh giới mã nguồn đề xuất

| **Thư mục hoặc package** | **Nội dung** |
| --- | --- |
| apps/api và apps/worker | Webhook, API dashboard, job runner và sender. |
| apps/dashboard | Giao diện React cho nhân viên và quản trị. |
| core/conversations và core/workflows | State machine, version, handoff và quy trình nghiệp vụ. |
| core/policy và core/delivery | Điều kiện gửi, approvals, outbox, đối soát. |
| adapters/channels | Zalo Bot và OA; browser chỉ là nhánh thử nghiệm riêng nếu có cơ sở phù hợp. |
| adapters/models | Native API, compatible, CLI và local implementations. |
| knowledge và evaluations | Nhập tri thức, truy xuất, bộ eval, rubric và báo cáo. |
| infra và docs | Compose, migration, cấu hình mẫu không có secret, ADR và runbook. |

Đây là cấu trúc đề xuất cho sản phẩm mới, chưa phải mô tả mã nguồn hiện tại của X-Orchestra, social manager hay Agent Desktop. Trước khi tách package dùng chung, cần đọc repo thực tế, kiểm giấy phép, test và xác định contract. Không tạo phụ thuộc vòng giữa bot tư vấn và các công cụ lập trình.

### 10 2 Các bảng dữ liệu chính

Các nhóm bảng tối thiểu: tenants; channel_accounts; contacts; conversations; messages; inbound_events; jobs; model_deployments; model_runs; knowledge_documents; knowledge_chunks; products; price_revisions; reply_drafts; approvals; outbox; send_attempts; audit_events; evaluation_cases và evaluation_results. Dùng foreign key và unique key theo tenant, kiểm tra quyền ở từng truy vấn; thêm kiểm thử cách ly dữ liệu từ đầu.

Mỗi ReplyProposal có reply_text, intent, evidence_refs, product_refs, missing_fields, risk_flags và suggested_action. suggested_action là đề xuất, không cấp quyền gửi. Trường quyết định can_send hoặc policy_decision do code độc lập tính ra và lưu cùng phiên bản quy tắc.

Ví dụ logic: khách hỏi giá một máy chưa rõ công suất. Tool tìm được ba SKU, nên missing_fields chứa công suất hoặc mã máy. Validator chặn báo một mức giá cụ thể; câu trả lời được phép là hỏi thêm thông tin. Khi SKU đã rõ, giá được lấy từ revision còn hiệu lực, không lấy lại từ trí nhớ model.

### 10 3 API nội bộ và phát hành

Nhóm endpoint dự kiến gồm nhận webhook theo connector; xem hội thoại; tạo và sửa draft; approve/reject; takeover/resume; quản lý tri thức và deployment; đọc chỉ số. Các mutation phải kiểm quyền người gọi, idempotency khi phù hợp, optimistic concurrency và audit. Sender không nhận một yêu cầu tùy ý gồm số điện thoại và nội dung do model tự dựng.

Version hóa schema, adapter, prompt, chính sách và dữ liệu đánh giá. Mỗi release ghi tập deployment đã chứng nhận. Nâng phiên bản chỉ định qua staging, replay, canary rồi mới mở rộng; giữ khả năng rollback cấu hình và code. Migrations phải có kế hoạch tương thích với worker còn đang chạy.

## 11 Lộ trình phát triển theo tuần

**Giả định lập kế hoạch:** MVP có một lập trình viên full stack toàn thời gian, chủ nghiệp vụ khoảng 4 giờ mỗi tuần và dữ liệu đầu vào sẵn sàng. V1 8–12 tuần là mốc lũy kế dự kiến nếu bổ sung lập trình viên thứ hai cùng QA bán thời gian cho giai đoạn hoàn thiện. Chờ xác thực OA, cấp quyền nền tảng hoặc làm sạch dữ liệu lớn nằm ngoài ước lượng kỹ thuật này.

| **Tuần** | **Trọng tâm và đầu ra** | **Điều kiện hoàn thành** |
| --- | --- | --- |
| 1 | Khảo sát 10–20 hội thoại điển hình; chốt nghiệp vụ, contract, schema và nguồn dữ liệu; tạo replay harness. | Có ma trận phạm vi, người duyệt dữ liệu, bộ seed eval và demo không gửi. |
| 2 | Connector chính thức đầu tiên; inbox, queue, auth, lịch sử, định danh và UI hội thoại. | Nhận và lưu tin bền vững; replay sự kiện trùng không tạo thêm xử lý nghiệp vụ. |
| 3 | ModelAdapter, một primary và một fallback; dữ liệu sản phẩm, RAG, schema và validator. | Đổi deployment không sửa workflow; trả lời có căn cứ hoặc hỏi lại đúng. |
| 4 | Approval, outbox, handoff, kiểm tra trước gửi, telemetry; pilot có người duyệt. | Gửi đúng nội dung đã duyệt và ID người nhận; tin mới và takeover chặn bản cũ. |
| 5–6 | Sửa theo pilot; chạy eval độc lập; adapter local hoặc CLI phù hợp; backup và runbook MVP. | MVP qua tiêu chí bắt buộc; tiếp tục duyệt nháp nếu chưa đủ dữ liệu tự gửi. |
| 7–8 | Connector thứ hai nếu cần; kiểm thử tải, privacy, quyền dữ liệu, token rotation và vận hành. | Có phục hồi đã diễn tập; không trộn danh tính hoặc chính sách giữa Bot và OA. |
| 9–10 | Canary tự gửi cho FAQ; đánh giá model trên tiếng Việt; giới hạn ngân sách và rollback. | Tổ hợp được chứng nhận mới có traffic tự động; theo dõi và dừng khi có lỗi nghiêm trọng. |
| 11–12 | Hoàn thiện v1, báo cáo hiệu quả; tích hợp một hệ nội bộ theo nhu cầu; tài liệu bàn giao. | Release có danh sách tương thích, lịch trực vận hành và nghiệm thu thực tế. |

### 11 1 Phụ thuộc quan trọng

Kho dữ liệu đã duyệt và contract đi trước đánh giá model. Inbox và định danh đi trước sender. Approval, outbox và kiểm tra version đi trước pilot gửi thật. Bộ eval và dữ liệu pilot đi trước canary. Các nhánh có thể làm song song là UI với backend contract, nhập tri thức với connector, và adapter AI với replay harness.

### 11 2 Nhân lực và trách nhiệm

| **Vai trò** | **Trách nhiệm** |
| --- | --- |
| Chủ nghiệp vụ | Chốt chính sách, duyệt giá và FAQ, đánh giá câu trả lời, quyết định phạm vi tự động hóa. |
| Lập trình viên chính | Kiến trúc, dữ liệu, webhook, workflow, sender, triển khai và xử lý sự cố. |
| Lập trình viên bổ sung | Dashboard, adapter bổ sung hoặc tích hợp; không cùng sửa một mô đun không có contract. |
| QA bán thời gian | Bộ nghiệm thu, thử lỗi, hồi quy model và kiểm tra cách ly khách hàng. |
| AI hỗ trợ phát triển | Sinh mã, phân tích tài liệu, tạo test và review; người chịu trách nhiệm kiểm chứng kết quả. |

Ước lượng triển khai MVP là khoảng 20–30 ngày công kỹ thuật cho phạm vi hẹp. Số ngày không giảm tuyến tính theo số agent AI hoặc CPU vì vẫn có phụ thuộc tích hợp, duyệt dữ liệu và kiểm thử thực tế. Lịch cần được cập nhật sau spike connector và baseline model ở tuần đầu.

## 12 Backlog có thể chuyển thành issue

P0 là điều kiện để pilot có gửi qua kênh chính thức. P1 hoàn thiện v1 và tự gửi giới hạn. P2 mở rộng sau khi chứng minh hiệu quả. Mỗi issue có owner, dependency, tiêu chí hoàn thành và bằng chứng test; không đóng issue chỉ vì có màn hình hoặc mã chạy được một lần.

| **Mã** | **Đầu việc** | **Phụ thuộc và tiêu chí** |
| --- | --- | --- |
| P0 01 | Chốt phạm vi, nguồn dữ liệu, ma trận rủi ro. | Chủ nghiệp vụ duyệt danh sách câu được trả lời và phải chuyển người. |
| P0 02 | Định nghĩa ChannelPort, ModelAdapter và ReplyProposal. | Có schema version và test contract mẫu. |
| P0 03 | Migrations, quyền, secret reference và retention tối thiểu. | Không đọc chéo tenant; có thời hạn lưu, đầu mối xóa và dừng sử dụng dữ liệu thu hồi. |
| P0 04 | Connector đầu tiên, xác thực webhook và vòng đời token. | Dựa P0 02–03; nhận sự kiện hợp lệ; OA phải có refresh nguyên tử trước pilot. |
| P0 05 | Inbox, dedupe, DB queue và lease. | Dựa P0 04; crash và replay không làm mất job đã ACK. |
| P0 06 | Conversation version và human ownership. | Tin mới hoặc takeover vô hiệu quyết định cũ. |
| P0 07 | Primary, fallback và parser CLI nếu dùng. | Contract test qua lỗi quota, timeout, từ chối, output thiếu và hủy. |
| P0 08 | Nhập sản phẩm và tri thức đã duyệt. | Giá có revision; retrieval kiểm quyền và không dùng bản hết hạn. |
| P0 09 | Workflow, validator và nhóm bắt buộc handoff. | Không có nguồn thì hỏi hoặc chuyển người; không tự suy diễn giá. |
| P0 10 | UI duyệt và approval gắn snapshot. | Sửa nội dung sinh version mới; người duyệt thấy đúng khách và căn cứ. |
| P0 11 | Outbox, sender, trạng thái chưa xác định và kill switch. | Thử crash trước và sau send; không retry mù khi chưa biết kết quả. |
| P0 12 | Trace, budget, cảnh báo auth, backup và runbook. | Truy vết được; restore tắt sender đến khi đối soát xong lịch sử gửi. |
| P0 13 | Tập eval và pilot có người duyệt. | Có holdout và báo cáo theo model, ý định, lỗi và chi phí. |
| P1 01 | Connector thứ hai nếu cần. | Kiểm khả năng và chính sách riêng; liên kết khách có xác minh. |
| P1 02 | Local inference và phạm vi dữ liệu nội bộ. | Kiểm toàn chuỗi embeddings, OCR, log, egress; không fallback cloud trái phép. |
| P1 03 | Hoàn thiện health, alert và token cho connector bổ sung. | P0 đã có vòng đời token của kênh pilot; mở rộng khi thêm kênh. |
| P1 04 | Tự động hóa retention và quy trình xóa lan truyền. | P0 đã có quy trình tối thiểu; hoàn thiện UI và tự động xóa đúng phạm vi. |
| P1 05 | Load test, fault injection và restore. | Có workload, p95, queue lag, kết quả thử lỗi và giới hạn công suất. |
| P1 06 | Canary và release matrix. | Chỉ cấu hình đã chứng nhận được tự gửi; rollback được diễn tập. |
| P1 07 | Đóng gói và bàn giao v1. | Có hướng dẫn vận hành, bảng tương thích và trách nhiệm cập nhật dữ liệu. |
| P2 01 | Ảnh, giọng nói và chuyên gia theo ngành. | Thêm modality adapters và eval riêng trước bật. |
| P2 02 | CRM, social manager và X-Working. | Connector có ACL, data contract và giới hạn hành động. |
| P2 03 | Tối ưu gateway, nhiều worker hoặc GPU. | Chỉ làm khi số liệu tải và chi phí cho thấy lợi ích. |

## 13 Bộ nghiệm thu và lộ trình tự gửi

### 13 1 Dữ liệu đánh giá

Bắt đầu với 300–500 ca tiếng Việt có đáp án hoặc hành vi chuẩn. Chia bộ phát triển và bộ nghiệm thu độc lập theo hội thoại hoặc nguồn, tránh một câu được viết lại xuất hiện ở cả hai. Tập dữ liệu cần có tiếng Việt không dấu, sai chính tả, đại từ, nhiều câu trong một tin, đổi sản phẩm, hai khách cùng tên, thiếu dữ liệu, tài liệu mâu thuẫn và yêu cầu vượt quyền.

Mỗi ca ghi intent, dữ kiện chuẩn, phản hồi chấp nhận được, điều kiện hỏi lại, điều kiện handoff, mức độ lỗi và nhãn nguồn. Bài kiểm tra nghiệp vụ dùng người có chuyên môn làm chuẩn; AI judge có thể hỗ trợ sàng lọc, không là trọng tài duy nhất cho giá, quyền gửi hoặc dữ liệu cá nhân.

| **Nhóm chỉ số** | **Mục tiêu đề xuất** | **Cách hiểu** |
| --- | --- | --- |
| FAQ thông thường | Ít nhất 95 phần trăm ca holdout đạt rubric. | Là cổng xem xét pilot; không tự động cấp quyền gửi mọi ca. |
| Giá và dữ kiện bắt buộc | 100 phần trăm ca kiểm thử khớp nguồn hoặc đúng hành vi từ chối trả lời. | Không suy ra tỷ lệ sai ngoài thực tế bằng 0. |
| Nhóm phải chuyển người | 100 phần trăm ca đã định nghĩa bị chặn tự gửi. | Theo dõi thêm bỏ sót trong pilot và cập nhật tập thử. |
| Định danh và cách ly | Không quan sát lỗi trong bộ test chéo khách và tenant. | Một lỗi đã xác minh dừng nhóm liên quan ngay. |
| Schema và trạng thái lỗi | Mọi ca invalid, refusal, timeout đều đi đúng nhánh. | Không gửi raw output hoặc đoán kết quả khi model chưa hoàn tất. |
| Độ trễ | Mục tiêu p95 tạo nháp text không quá 15 giây ở 10 hội thoại đồng thời. | Đo từ event nhận đến nháp; không tính thời gian con người duyệt. |
| Webhook OA | Đáp ứng yêu cầu 2 giây; mục tiêu nội bộ p95 dưới 500 ms. | Đo sau ghi bền vững, ở tải thử đã công bố. [S07] |
| Hiệu quả | Theo dõi tỷ lệ nháp được duyệt ít sửa và chi phí mỗi ca giải quyết. | Lập baseline trước khi hứa mức tiết kiệm nhân sự. |

### 13 2 Các kịch bản lỗi bắt buộc

- Phát lại một inbound event nhiều lần; sự kiện đến chậm hoặc khác thứ tự; tin nhắn echo do bot gửi.

- Hai khách trùng tên; một người nhắn trên hai kênh; khách đổi yêu cầu khi AI đang xử lý.

- Người duyệt mở hai cửa sổ; nội dung đã sửa nhưng dùng phiếu cũ; giá đổi trong lúc chờ duyệt.

- Nhân viên tiếp quản trong dashboard và trực tiếp qua OA; kill switch khi job đã vào queue.

- Model trả JSON sai, thiếu trường, từ chối, bị cắt do context hoặc output budget, usage vắng.

- 429, 5xx, timeout, mất mạng, CLI treo, process con chưa dừng, provider hết quota hoặc auth hết hạn.

- Worker chết trước và sau ghi outbox; trước và sau HTTP send; gửi thành công nhưng mất response.

- Prompt injection trong tin nhắn hoặc tài liệu; tool argument cố đọc khách khác hoặc gọi hành động ngoài quyền.

- Dữ liệu yêu cầu xóa; tài liệu thu hồi; cache còn bản cũ; retry vô tình gửi dữ liệu local-only ra cloud.

### 13 3 Các cổng mở tự động hóa

1. Qua contract test và eval offline cho deployment, prompt và nhóm nghiệp vụ cụ thể.

2. Pilot quan sát và duyệt nháp; thu thập đủ ca thực tế, gồm các tình huống khó và giờ cao điểm.

3. Chỉ chọn FAQ có rủi ro thấp, nguồn ổn định, không có hành động giao dịch hoặc thông tin khách nhạy cảm.

4. Mở canary ở khoảng 5 phần trăm traffic đủ điều kiện với trần số tin và thời gian theo dõi do chủ nghiệp vụ đặt.

5. Tăng dần 20, 50 rồi 100 phần trăm trong chính nhóm đã chứng nhận nếu kết quả đạt; không tự mở sang nhóm khác.

6. Một lỗi nghiêm trọng đã xác minh như nhầm người, lộ dữ liệu, sai cam kết quan trọng hoặc gửi trái takeover làm dừng nhóm liên quan và quay về duyệt.

Tỷ lệ được tự động hóa và độ chính xác phải được báo cáo riêng. Một hệ thống trả lời tốt 95 phần trăm toàn bộ câu hỏi vẫn có thể không phù hợp tự gửi nếu các lỗi tập trung ở giá hoặc quyền lợi khách hàng. Không đạt cổng chất lượng thì kéo dài chế độ duyệt, không hạ chuẩn để kịp lịch.

## 14 Hạ tầng bảo vệ dữ liệu và vận hành

### 14 1 Cấu hình khởi đầu

Ubuntu hoặc WSL phù hợp phát triển. Vận hành liên tục nên tách API/worker khỏi máy thường xuyên sleep hoặc khởi động lại, dùng máy Ubuntu luôn bật hoặc máy chủ phù hợp. Đề xuất khởi điểm để benchmark là 4 vCPU và 8 GB RAM cho ứng dụng cùng database tải nhỏ, chưa gồm model local; đây là cấu hình thử, không phải cam kết công suất.

Với các model cloud, số lời gọi đồng thời, quota, độ trễ mạng và queue thường cần đo trước khi tăng CPU. Bắt đầu 2–4 job suy luận đồng thời theo deployment, điều chỉnh bằng số liệu. Model local phải benchmark RAM hoặc VRAM theo trọng số, context và concurrency. Chưa có cơ sở để mua GPU chỉ từ số CPU hoặc số khách dự đoán.

Dùng HTTPS, reverse proxy, database backup, migration có kiểm soát và khởi động worker tự phục hồi. Endpoint inference local không công khai trực tiếp ra Internet. Nếu yêu cầu local-only, kiểm cả model chat, embeddings, reranker, OCR, tệp và telemetry, đồng thời giới hạn egress.

### 14 2 Các kiểm soát gắn với sản phẩm

- Secret lưu ở môi trường triển khai hoặc secret manager; repository chỉ chứa tên biến và cấu hình mẫu.

- Bot API có token trong đường dẫn yêu cầu, nên phải che token trong access log, error log và công cụ giám sát.

- Log giữ ID, quyết định, dữ kiện cần truy vết và thông tin đã tối giản; không ghi token truy cập hoặc suy luận nội bộ thô.

- Kiểm quyền theo tenant ở truy xuất tri thức, hồ sơ khách, draft và API quản trị; kiểm thử đọc chéo từ đầu.

- Tệp đính kèm có giới hạn loại, kích thước, URL và phạm vi tải; không để model tự tải tùy ý vào mạng nội bộ.

- Thời hạn lưu và quy trình xóa được cấu hình theo mục đích; backup có lịch hết hạn và cơ chế tránh khôi phục lại dữ liệu đã yêu cầu xóa.

- Dùng hướng dẫn vận hành khi provider ngừng hoạt động, token lỗi, queue tăng, quota gần hết hoặc phát hiện trả lời sai.

### 14 3 Theo dõi và phục hồi

Dashboard cần số inbound, số nháp, số gửi, số handoff, queue lag, timeout, lỗi token, delivery_unknown, cost, p50/p95 và tỷ lệ người duyệt sửa. Alert dựa trên ngưỡng đã đo, có người chịu trách nhiệm tiếp nhận. Định kỳ diễn tập restore và replay với tài khoản thử để xác nhận backup có thể sử dụng.

Trong sự cố, ưu tiên dừng nhóm tự gửi bị ảnh hưởng, giữ lại sự kiện đã nhận, chuyển cho người và đối soát các tin chưa rõ trạng thái. Khi khôi phục, kiểm lại token, context version và cửa sổ gửi của các outbox cũ; không xả hàng đợi mù quáng sau thời gian gián đoạn.

Sau khi restore database, sender mặc định bị tắt. Bản sao lưu có thể thiếu các bản ghi sent phát sinh sau thời điểm backup, nên phải đối soát khoảng từ mốc backup đến sự cố trước khi mở gửi. Các attempt không xác định được kết quả chuyển sang delivery_unknown hoặc chờ người kiểm tra; không dùng trạng thái pending trong bản backup làm bằng chứng rằng tin chưa từng gửi.

## 15 Dự toán chi phí và cách đo hiệu quả

### 15 1 Những khoản cần tính riêng

| **Khoản** | **Cách dự toán** |
| --- | --- |
| Zalo | Theo gói thực và loại tin. Bot Basic có giới hạn; OA cần phí gói và có thể phát sinh tin ngoài phần đã bao gồm. |
| AI API | Tokens đầu vào, đầu ra, reasoning nếu được tính phí, cache, tool, ảnh hoặc audio theo bảng giá deployment. |
| CLI thuê bao | Phí gói, quota, concurrency và quyền dùng thực tế; không coi một tác vụ CLI là một lượt model. |
| Model local | Máy hoặc GPU, điện, dung lượng, vận hành; không có phí API theo token không đồng nghĩa tổng chi phí bằng 0. |
| Hạ tầng | Máy chủ, database, lưu tệp, backup, domain và quan sát hệ thống. |
| Con người | Lập trình, duyệt nháp, chuẩn hóa dữ liệu, kiểm thử và xử lý sự cố. |

### 15 2 Công thức và ví dụ dự toán

Chi phí AI tháng bằng tổng tokens đầu vào tính phí nhân đơn giá đầu vào, cộng tổng tokens đầu ra tính phí nhân đơn giá đầu ra, rồi cộng các dịch vụ khác. Đơn giá theo một triệu tokens phải chia đúng một triệu. Tổng tokens cần tính cả lịch sử, RAG, system prompt, bước kiểm tra, retry và suy luận bị nhà cung cấp tính phí.

**Ví dụ giả định, không phải báo giá của một model:** 30 ngày/tháng, mỗi hội thoại có 4 lượt trả lời, mỗi lượt dùng tổng 3.000 tokens đầu vào và 400 tokens đầu ra. Giả định giá 1 USD/triệu tokens đầu vào và 5 USD/triệu tokens đầu ra. Tỷ giá lập dự toán là 26.000 đồng/USD, không phải tỷ giá giao dịch được xác minh. Chưa tính cache giảm giá, đa phương tiện, retry, thuế và phí kênh.

| **Hội thoại mỗi ngày** | **Số lượt AI mỗi tháng** | **Chi phí AI cơ sở** | **Quy đổi dự toán** |
| --- | --- | --- | --- |
| 100 | 12.000 | 60 USD | 1.560.000 đồng |
| 500 | 60.000 | 300 USD | 7.800.000 đồng |
| 1.000 | 120.000 | 600 USD | 15.600.000 đồng |

Có thể thêm 20–30 phần trăm dự phòng cho biến động token và các lượt gọi phụ sau khi đã hiểu workload. Với ví dụ 100 hội thoại/ngày, cộng 30 phần trăm cho AI là 78 USD, tương đương 2.028.000 đồng theo tỷ giá giả định. Giá model thực có thể thấp hoặc cao hơn nhiều; cần thay các biến bằng giá deployment và usage đã đo trước khi duyệt ngân sách.

Phân bổ OA Tăng trưởng theo mức giá năm nêu trên tương đương khoảng 208.333 đồng/tháng, nhưng thanh toán theo kỳ đăng ký. Đây chỉ là phép chia để so sánh ngân sách, không phải cam kết gói thanh toán tháng. [S03]

### 15 3 Quy tắc tối ưu

Ưu tiên đo chi phí trên một ca tư vấn được giải quyết đúng. Một model rẻ nhưng làm tăng số lượt hỏi lại hoặc số lần nhân viên sửa có thể có tổng chi phí cao. Các tối ưu nên thử lần lượt: mẫu cố định cho FAQ, retrieval chính xác hơn, cắt lịch sử không liên quan, cache đúng phiên bản, chọn model theo nghiệp vụ và chỉ dùng reviewer khi giúp giảm lỗi.

MVP 20–30 ngày công kỹ thuật nhân đơn giá nội bộ hoặc báo giá đội phát triển tạo ngân sách xây dựng. Không có đủ thông tin để chốt giá tiền công. Ngân sách hạ tầng cũng cần báo giá theo nơi triển khai và mục tiêu phục hồi; chưa nên chọn gói GPU hoặc mua nhiều subscription trước khi có baseline.

## 16 Ghép vào hệ sinh thái dự án hiện có

| **Dự án** | **Vai trò đề xuất** | **Ranh giới cần giữ** |
| --- | --- | --- |
| X-Orchestra | Điều phối CLI cho phát triển, nghiên cứu và tác vụ của operator; cung cấp contract hoặc runner dùng chung. | Không đặt quyền gửi tin khách hàng vào tác vụ coding tùy ý. |
| X-Working và Agent Desktop | Trung tâm tri thức được phép, dashboard công việc, giao diện kiểm soát và yêu cầu xử lý. | Chỉ chia sẻ nguồn có ACL; không đưa mọi memory cá nhân vào prompt tư vấn. |
| social manager | Đồng bộ kênh, nội dung, CRM hoặc lịch sử được cấp quyền sau khi đánh giá repo. | Một nơi chịu trách nhiệm gửi cho mỗi kênh; tránh hai hệ thống cùng tự trả lời. |
| AI-Launch | Mở dự án và CLI trong môi trường Ubuntu hoặc WSL của developer. | Không coi app mở terminal là cơ chế vận hành bot liên tục. |
| X-Advisor | Nghiệp vụ tư vấn, hội thoại, duyệt, quyền gửi và chất lượng. | Giữ vòng đời khách hàng độc lập với phiên làm việc của developer. |

Các quan hệ này là thiết kế tích hợp đề xuất. Việc tái sử dụng mã cần bước audit giao diện, giấy phép, kiểm thử và chất lượng thực tế của từng repository. Nếu package hiện tại chưa đáp ứng, ưu tiên bọc adapter mỏng để giữ hợp đồng ổn định, thay vì ghép chặt toàn bộ các repo ngay trong MVP.

## 17 Công việc triển khai đầu tiên

1. Chọn một đơn vị kinh doanh, một người duyệt và ba nhóm câu hỏi ưu tiên: FAQ, sản phẩm, giá hoặc chính sách.

2. Thu thập bảng sản phẩm hiện hành, chính sách có người duyệt và một bộ hội thoại đã loại bỏ dữ liệu không cần thiết.

3. Kiểm tài khoản Zalo Bot hoặc OA thực tế; xác nhận người dùng sẽ nhắn vào kênh nào và quyền cần thiết.

4. Lập deployment registry với các phương thức truy cập AI sẵn có; xác minh quyền dùng, budget và phạm vi dữ liệu cho từng phương thức.

5. Thực hiện spike nhận tin, lưu và tạo nháp trên dữ liệu mẫu trước khi nối sender.

6. Chốt baseline chất lượng, tốc độ và chi phí; điều chỉnh lịch tuần 2–6 bằng dữ liệu thực.

Ba thông tin ảnh hưởng lớn nhất đến phạm vi triển khai là **khách hiện nhắn vào Zalo cá nhân hay OA; lượng hội thoại và giờ cao điểm; sản phẩm hoặc dịch vụ cùng nguồn dữ liệu chuẩn**. Kế hoạch đã dùng các giả định rõ ràng để có thể bắt đầu chuẩn bị kỹ thuật, nhưng chưa xem các giả định đó là dữ kiện vận hành của doanh nghiệp.

**Kết quả cần đạt:** một nền tảng thay được model mà không viết lại nghiệp vụ, biết khi cần hỏi lại hoặc chuyển người, giải thích được căn cứ của bản nháp và chỉ gửi khi điều kiện thực tế còn hợp lệ. Mở rộng tự động hóa dựa trên bằng chứng pilot và nhu cầu kinh doanh.

## Nguồn tham khảo chính thức

Tài liệu được đối chiếu ngày 01 tháng 12 năm 2026. Các số liệu gói dịch vụ và chính sách có thể thay đổi; cần xác minh lại tại thời điểm triển khai. Các mục kiến trúc, lộ trình, chỉ tiêu và dự toán được trình bày là đề xuất của kế hoạch; không phải cam kết hiệu năng của nhà cung cấp.

**[S01]** [Zalo Bot Platform](https://bot.zaloplatforms.com/). Gói Basic, giới hạn công bố và trạng thái gói Pro.

**[S02]** [Zalo Platform hướng dẫn tạo Bot](https://docs.zaloplatforms.com/docs/BOT/create_bot). Danh tính bot, token, long polling và webhook.

**[S03]** [Zalo Business Solutions bảng giá OA](https://zalo.solutions/oa/pricing). Gói dịch vụ, OpenAPI, quota và phí ngoài gói.

**[S04]** [Zalo OA tin tư vấn](https://oa.zalo.me/home/documents/guides/tin-tu-van). Điều kiện tương tác, cửa sổ gửi và cửa sổ miễn phí.

**[S05]** [Zalo OA chính sách tương tác](https://oa.zalo.me/home/documents/vie/policy/tuong-tac-cua-oa-voi-nguoi-dung). Kiểm soát gửi tin và các biện pháp xử lý vi phạm.

**[S06]** [Zalo Help tài khoản tạm thời vô hiệu hóa](https://help.zalo.me/doc-tag/zalo-dien-thoai/page/2/). Bài hỗ trợ chính thức trong trang lưu trữ về công cụ tự động và bên thứ ba.

**[S07]** [Zalo OA giới thiệu webhook](https://docs.zaloplatforms.com/docs/OA/webhook/tong-quan). ACK, yêu cầu hiệu suất, retry và vô hiệu hóa webhook.

**[S08]** [Zalo OA xác thực và ủy quyền](https://docs.zaloplatforms.com/docs/OA/bat-dau/xac-thuc-va-uy-quyen-cho-ung-dung-new). Vòng đời token và refresh.

**[S09]** [Zalo OA sự kiện người dùng gửi tin](https://docs.zaloplatforms.com/docs/OA/webhook/tin-nhan/su-kien-nguoi-dung-gui-tin-nhan). Chữ ký, sender, recipient và message ID.

**[S10]** [Zalo Bot setWebhook](https://docs.zaloplatforms.com/docs/BOT/apis/setWebhook). HTTPS công khai và secret token header.

**[S11]** [Zalo Bot sendMessage](https://docs.zaloplatforms.com/docs/BOT/apis/sendMessage). chat_id, gửi văn bản và giới hạn nội dung.

**[S12]** [Zalo OA sự kiện gửi tin](https://docs.zaloplatforms.com/docs/OA/webhook/tin-nhan/su-kien-official-account-gui-tin-nhan-cho-nguoi-dung). Sự kiện outbound và admin_id.

**[S13]** [Zalo OA quyền chủ thể dữ liệu](https://docs.zaloplatforms.com/docs/OA/webhook/quan-ly/su-kien-nguoi-dung-zalo-thuc-hien-quyen-chu-the-du-lieu). Thông báo rút đồng ý, xóa và hạn chế xử lý.

**[S14]** [Claude Code programmatic execution](https://code.claude.com/docs/en/headless). Chạy không tương tác, JSON, schema và streaming.

**[S15]** [Claude Code legal and compliance](https://code.claude.com/docs/en/legal-and-compliance). Phân biệt OAuth, API key và chạy binary nguyên bản cho end user.

**[S16]** [Codex non interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode). codex exec, JSONL, schema và xác thực automation.

**[S17]** [Gemini CLI headless mode](https://geminicli.com/docs/cli/headless/). Envelope JSON, streaming và exit code.

**[S18]** [OpenAI migrate to Responses](https://developers.openai.com/api/docs/guides/migrate-to-responses). Giao thức Responses và hướng tích hợp API.

**[S19]** [Gemini OpenAI compatibility](https://aistudio.google.com/docs/openai). Tuyến tương thích và khuyến nghị API native.

**[S20]** [DeepSeek API quick start](https://api-docs.deepseek.com/). Giao diện tương thích và cách định danh model.

**[S21]** [Alibaba Cloud Qwen OpenAI compatibility](https://www.alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope). Tuyến tương thích trên Model Studio.

**[S22]** [Mistral conversations](https://docs.mistral.ai/inference/conversations). Chat Completions và Responses.

**[S23]** [LiteLLM supported providers](https://docs.litellm.ai/docs/providers). Danh sách nhà cung cấp, gateway và runtime.

**[S24]** [LiteLLM routing](https://docs.litellm.ai/docs/routing). Load balancing, retry, timeout, fallback và cooldown.

**[S25]** [LiteLLM input parameters](https://docs.litellm.ai/docs/completion/input). Khả năng tham số phụ thuộc model và xử lý tham số không hỗ trợ.

**[S26]** [Ollama OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility). Tập con API và phân biệt local với cloud.

**[S27]** [vLLM online serving](https://docs.vllm.ai/en/latest/serving/online_serving/). Giao diện phục vụ, loại model và chat template.

**[S28]** [AWS transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html). Dual write, duplicate message và thứ tự.

**[S29]** [PostgreSQL SELECT](https://www.postgresql.org/docs/current/sql-select.html). Khóa hàng và SKIP LOCKED cho bảng dạng queue.

**[S30]** [n8n webhook node](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/). Webhook và kích hoạt workflow.

**[S31]** [Dify model providers](https://docs.dify.ai/en/use-dify/workspace/model-providers). Quản lý và kết nối nhà cung cấp model.

[S01]: https://bot.zaloplatforms.com/
[S02]: https://docs.zaloplatforms.com/docs/BOT/create_bot
[S03]: https://zalo.solutions/oa/pricing
[S04]: https://oa.zalo.me/home/documents/guides/tin-tu-van
[S05]: https://oa.zalo.me/home/documents/vie/policy/tuong-tac-cua-oa-voi-nguoi-dung
[S06]: https://help.zalo.me/doc-tag/zalo-dien-thoai/page/2/
[S07]: https://docs.zaloplatforms.com/docs/OA/webhook/tong-quan
[S08]: https://docs.zaloplatforms.com/docs/OA/bat-dau/xac-thuc-va-uy-quyen-cho-ung-dung-new
[S09]: https://docs.zaloplatforms.com/docs/OA/webhook/tin-nhan/su-kien-nguoi-dung-gui-tin-nhan
[S10]: https://docs.zaloplatforms.com/docs/BOT/apis/setWebhook
[S11]: https://docs.zaloplatforms.com/docs/BOT/apis/sendMessage
[S12]: https://docs.zaloplatforms.com/docs/OA/webhook/tin-nhan/su-kien-official-account-gui-tin-nhan-cho-nguoi-dung
[S13]: https://docs.zaloplatforms.com/docs/OA/webhook/quan-ly/su-kien-nguoi-dung-zalo-thuc-hien-quyen-chu-the-du-lieu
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
[S24]: https://docs.litellm.ai/docs/routing
[S25]: https://docs.litellm.ai/docs/completion/input
[S26]: https://docs.ollama.com/api/openai-compatibility
[S27]: https://docs.vllm.ai/en/latest/serving/online_serving/
[S28]: https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html
[S29]: https://www.postgresql.org/docs/current/sql-select.html
[S30]: https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/
[S31]: https://docs.dify.ai/en/use-dify/workspace/model-providers
