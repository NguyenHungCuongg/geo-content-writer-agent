# Nhật ký quyết định

Mỗi quyết định ghi: đã chọn gì, vì sao, và hệ quả cần nhớ. Phần "vì sao" dùng cho báo cáo kỹ thuật và vấn đáp. Đổi quyết định thì thêm mục mới, ghi `Thay thế D-xx`, và đánh dấu mục cũ là `Đã bị thay thế bởi D-yy`; không xoá mục cũ.

## D-01. Thương hiệu: Skyveil, sơn và vật liệu chống nóng mái nhà (23/10/2026)

**Vì sao chọn ngách này**
- Có nhiều số liệu tier A cho fact-checker (UC-04): QCVN 09 của Bộ Xây dựng về công trình sử dụng năng lượng hiệu quả, số liệu nắng nóng của Trung tâm Dự báo KTTV quốc gia, biểu giá điện EVN.
- Số liệu thay đổi theo năm (nắng nóng, giá điện), nên dễ tạo bài lỗi thời cho UC-08.
- Nhiều nội dung dạng hướng dẫn thi công từng bước, hợp với schema `HowTo` và FAQ ở UC-06.
- Intent commercial và transactional rõ ràng, phù hợp đo visibility ở UC-07.

**Vì sao không dùng tên CoolMax:** trùng thương hiệu thật trong cùng ngách, gồm tôn COLORBOND® Coolmax® của BlueScope, sơn Captain Parashield Coolmax ở Thái Lan, và nhãn hiệu vải COOLMAX® của The LYCRA Company. Như vậy vi phạm đặc tả mục 1.5.2, và answer engine sẽ nhầm với sản phẩm thật khi đo visibility. Đã tra "Skyveil" trên web ngày 23/10/2026, không thấy trùng.

**Hệ quả**
- Tên đối thủ hư cấu cũng phải tra như vậy trước khi đưa vào brand kit.
- Các claim dạng "giảm X°C", "tiết kiệm Y% điện" trong brand kit phải có bằng chứng. Fact-checker phải xếp những claim không có nguồn tier A vào `unverifiable`.
- Site WordPress thử nghiệm đặt noindex (đặc tả mục 2.4).

## D-02. LLM: Google AI Studio (Gemini) (23/10/2026)

**Đã chọn:** gọi Gemini qua Google AI Studio bằng SDK chính thức `google-genai`. Tên model đọc từ biến môi trường `GEMINI_MODEL`, tên model embedding đọc từ `GEMINI_EMBED_MODEL`, chưa cố định model cụ thể.

**Hệ quả**
- Không ghi tên model cứng trong code. Đổi model chỉ cần sửa `.env`, và mỗi lần chạy eval phải ghi tên model vào kết quả để so sánh regression.
- Gói miễn phí có giới hạn số request mỗi phút, nên eval và batch đo visibility cần cache và retry có backoff (UC-07 tiêu chí 5).
- Báo cáo phải nêu giới hạn của model đã chọn (HR-01).
- ~~Phase 2 dùng LangGraph thì gọi Gemini qua `langchain-google-genai`.~~ Dòng này đã bị thay thế bởi D-13.

## D-03. Ứng dụng: FastAPI + React (Vite) (23/10/2026)

**Vì sao:** frontend, backend và DB tách riêng, cộng với streaming tiến trình agent, là các điều kiện để đạt mức Giỏi ở tiêu chí 1.2 của rubric. Các màn hình đề yêu cầu (duyệt bài ở UC-10, fact-check theo từng câu ở UC-04, biểu đồ trước/sau ở UC-07) cũng cần một web UI thật.

**Hệ quả:** backend stream sự kiện của agent bằng SSE. Frontend chỉ đọc API, không gọi LLM trực tiếp.

## D-04. Database: Postgres + pgvector (23/10/2026)

**Vì sao không dùng SQLite:** web app chạy agent nền và stream kết quả sẽ ghi đồng thời, mà SQLite chỉ cho một luồng ghi tại một thời điểm. Postgres + pgvector dùng một DB cho cả bốn việc: dữ liệu app, checkpointer LangGraph (`langgraph-checkpoint-postgres`), vector store và tìm theo từ khoá. Docker cũng đã cần sẵn để chạy WordPress.

**Hệ quả**
- Full-text search của Postgres không có từ điển tiếng Việt: dùng config `simple` + `unaccent`, hoặc tính BM25 bằng Python rồi trộn với pgvector bằng RRF.
- Eval nạp lại dữ liệu vào schema riêng trước mỗi lần chạy để kết quả tái lập được.
- Phase 1 (UC-01) chưa cần DB. Postgres được thêm vào `docker-compose.yml` ở Phase 2.

## D-05. Tập UC nộp: UC-01, 02, 03, 04, 07 (23/10/2026, được bổ sung bởi D-06)

**Đã chọn:** UC-01 (K1), UC-02 (K2, K3, K8), UC-03 (K1, K2), UC-04 (K3, K6, K7), UC-07 (K2, K4, K7). Đã đăng ký với GVTH. Phase 1 làm UC-01.

**Vì sao:** năm UC này nối thành một pipeline liền mạch: sinh prompt → nghiên cứu nguồn → viết bài → fact-check → đo visibility. Kết quả của UC trước là đầu vào của UC sau.

**Hệ quả**
- **Thiếu K5**: bị trừ 0,5 điểm Phần II nếu không bổ sung. Phase 2 cũng bắt buộc có workflow LangGraph với bước người duyệt, mà chưa UC nào có. Đề xuất thêm UC-10 (K5, K8), vừa phủ K5 vừa dư phòng thành 6 UC.
- Chỉ có 5 UC nên không còn dư: một UC mất điểm là tổng điểm Phần II giảm theo.

## D-06. Thêm UC-10: duyệt và xuất bản WordPress (23/10/2026, đã bị thay thế bởi D-07)

**Tập UC sau khi bổ sung:** 01, 02, 03, 04, 07, 10. Phủ đủ K1-K8; 6 UC nên có 1 UC dư phòng.

**Vì sao:** UC-10 (K5, K8) bù mảng K5 còn thiếu. Approval gate của UC-10 cũng chính là "bước người duyệt" mà Phase 2 bắt buộc.

**Hệ quả**
- Phase 2 cần WordPress chạy bằng Docker. Site đặt noindex, REST API bật, tạo user riêng cho agent với quyền thấp nhất đủ dùng, xác thực bằng Application Password (đặc tả mục 2.4).
- `.env.example` thêm các biến WordPress (URL, user, Application Password) khi bắt đầu UC-10. Agent không bao giờ đọc hay in Application Password.
- Frontend cần màn hình duyệt bài: bản xem trước, báo cáo fact-check (UC-04), URL đích, các nút Duyệt / Từ chối / Sửa rồi duyệt.
- Báo lại GVTH vì tập UC đã đăng ký thay đổi.

## D-07. Tập UC chính: UC-01, 02, 03, 04, 09; UC-07 và UC-10 là dự phòng (23/10/2026, thay thế D-06)

**Tập chính:** UC-01 (K1), UC-02 (K2, K3, K8), UC-03 (K1, K2), UC-04 (K3, K6, K7), UC-09 (K4, K5). Năm UC này đã phủ đủ K1-K8.

**Vì sao:** nhóm muốn 5 UC chính tự phủ đủ K1-K8, để mỗi SV sở hữu đúng 1 UC và tập nộp không phụ thuộc vào UC thứ 6.

**Dự phòng** (thêm khi có thời gian, theo thứ tự ưu tiên):
1. UC-07, đo AI visibility: phần cốt lõi của GEO và là demo trực quan nhất.
2. UC-10, duyệt và xuất bản WordPress: các hệ quả kỹ thuật vẫn như D-06.

Chỉ đưa UC dự phòng vào bản nộp khi nó đã có ≥ 5 eval case, trace, màn hình trên app và có mặt trong video demo.

**Hệ quả**
- Không còn UC dư: điểm mất ở bất kỳ UC chính nào là mất hẳn khỏi Phần II, cho tới khi có UC dự phòng bù vào.
- UC-09 không có sẵn bước người duyệt, mà Phase 2 bắt buộc có. Pipeline viết bài trong UC-09 phải có node approval trước khi bài chuyển từ `review` sang `approved`.
- UC-09 chạy lại UC-03 và UC-04 cho từng bài (≥ 8 bài), nên UC-03 và UC-04 phải ổn định trước. Vì gọi Gemini nhiều lần, cần cache và retry khi gặp lỗi 429.
- Báo GVTH tập UC mới.

## D-08. Brand kit Skyveil: khu vực, giọng văn, đối thủ hư cấu (24/10/2026)

**Đã chọn**
- Khu vực: thi công ở TP.HCM (gồm khu vực Bình Dương cũ), Đồng Nai, Tây Ninh (khu vực Long An cũ); xưởng ở khu vực Bình Dương cũ; bán vật liệu online toàn quốc. Địa danh theo đơn vị hành chính sau 1/7/2025.
- Tên sản phẩm: mã model gắn tên thương hiệu (Skyveil R200, D500, P100, F155). Tên mô tả ban đầu trùng sản phẩm thật: Deckshield là hệ phủ sàn của Flowcrete, "Cool Roof" là tên dòng sơn của Dulux Acratex.
- Xưng hô: thương hiệu tự xưng "Skyveil", gọi người đọc "anh/chị".
- Đối thủ hư cấu: Nimbara, Sơn Mây Thạch, Thiên Lam Coating. Đã tra web ngày 24/10/2026, không thấy doanh nghiệp hay sản phẩm sơn thật nào trùng tên.

**Vì sao:** Đông Nam Bộ nắng nóng quanh năm và có nhiều nhà xưởng mái tôn, nên persona và claim cụ thể được. "Anh/chị" hợp cả chủ nhà lẫn chủ xưởng (B2B), không khô như "quý khách".

**Hệ quả**
- Bằng chứng của `approved_claims` là tài liệu nội bộ hư cấu, không phải nguồn tier A hay B. Theo quy tắc bằng chứng của UC-04 (chốt ngày 08/11/2026 bởi owner UC-04 @LeVong123 cùng UC-02, UC-03): Nguồn `brand` chỉ được làm căn cứ chứng minh cho các thông tin nội bộ của Skyveil (giá bán, mã model sản phẩm, khu vực phục vụ). Mọi khẳng định về hiệu quả kỹ thuật ("giảm 15-20°C", "tiết kiệm 20% điện") bắt buộc phải có nguồn độc lập Tier A hoặc ≥ 2 nguồn Tier B khác domain; nếu chỉ có nguồn `brand` thì vẫn xếp `unverifiable` và phải gỡ hoặc chuyển thành câu định tính.
- Brand voice cho phép so sánh khách quan với đối thủ (cần cho eval case bài commercial của UC-03), chỉ cấm chê bai, bôi nhọ (đặc tả mục 1.5.7).
- `forbidden_claims` là đáp án cho các case claim quá đà ở eval UC-01 và UC-04.
- Thêm đối thủ mới thì tra tên như trên rồi ghi vào mục này.

## D-09. Nhận diện "nhắc thương hiệu" trong PromptSet của UC-01 (24/10/2026)

**Đã chọn:** một prompt tính là nhắc thương hiệu (`mentions_brand = true`) khi nó chứa một trong các cụm sau (không phân biệt hoa thường):
- tên thương hiệu trong `BrandProfile.name`, cả bản đã bỏ loại hình doanh nghiệp ở đầu ("Công ty TNHH Skyveil" → "Skyveil");
- mã sản phẩm riêng của thương hiệu, lấy từ tên sản phẩm theo mẫu chữ in hoa + số (R200, D500, P100, F155).

Danh sách do `brand_terms(profile)` trong `agent/uc01.py` sinh ra, và validator của `PromptSet` kiểm `mentions_brand` theo danh sách đó.

**Vì sao:** tiêu chí 4 của UC-01 cần đo AI có *tự* nhắc tới Skyveil hay không. Câu "Sơn R200 giá bao nhiêu?" đã lộ thương hiệu dù không có chữ "Skyveil" (tên sản phẩm theo D-08 là mã model gắn tên thương hiệu). Nếu LLM trích tên pháp lý dài, so khớp nguyên chuỗi sẽ bỏ sót các câu chỉ dùng tên ngắn.

**Hệ quả**
- Tên có hậu tố (ví dụ "Skyveil Việt Nam") chưa được rút gọn; Task 4 có thể lấy alias từ brand kit để bổ sung.
- Eval của UC-01 (Task 8) dùng lại `brand_terms` khi chấm tiêu chí 4.

## D-10. Brand kit là đầu vào của bước 1 trong UC-01 (25/10/2026)

**Đã chọn:** `load_brand_kit` chỉ dùng ở bước 1 (dựng `BrandProfile`), không dùng ở bước 2. Câu trích trong `BrandProfile.sources` được lấy từ brief **hoặc** từ brand kit mà agent đã đọc bằng tool trong lần chạy đó. Câu trích từ brand kit phải nằm nguyên văn trong một giá trị của kit. Kit chỉ được tính khi brief nhắc tên thương hiệu của kit (trường `name`).

**Vì sao:** đặc tả UC-01 cho đầu vào là "brand brief (văn bản tự do hoặc brand kit)", tức brand kit thay cho hoặc bổ sung cho brief khi dựng hồ sơ. Đặt tool ở bước 2 thì thông tin của kit không vào được hồ sơ, và model có thể nhét sản phẩm Skyveil vào prompt của một thương hiệu khác. Agent tự quyết định khi nào đọc kit, nên chức năng này tính điểm U1.

**Hệ quả**
- Loop đưa `observations` (kết quả các tool chạy thành công) vào validation context. Validator khác cũng dùng được để đối chiếu output với kết quả tool.
- Tiêu chí 6 của UC-01 ("truy được về một câu trong brief") hiểu là truy được về brief hoặc brand kit đã đọc. Eval (Task 8) phải tính cả brand kit khi case dùng brand kit.
- Mỗi lần chạy UC-01 có thêm một lời gọi LLM ở bước 1 (pha hành động), kể cả khi model không đọc kit.

## D-11. Kiểm trùng nghĩa trên PromptSet cuối (25/10/2026)

**Đã chọn:** sau khi model trả `PromptSet`, harness tính embedding toàn bộ câu (dùng lại tool `dedupe_prompts`, ngưỡng cosine 0,9). Cặp nào trùng thì gửi lỗi lại cho model sửa trong vòng sửa sẵn có của loop. Không tính được embedding thì dừng run với lỗi rõ ràng, không bỏ qua bước kiểm.

**Vì sao:** tiêu chí 3 của UC-01 đòi "có bước khử trùng tự động". Tool `dedupe_prompts` ở pha hành động không đủ: model có thể không gọi, và ở pha chốt kết quả model viết lại danh sách từ đầu, có thể tạo câu trùng mới. Code chỉ đo, model vẫn tự sửa, nên không mất điểm U1. Cách này cũng theo quy ước "mục kiểm được bằng code thì kiểm bằng code".

**Hệ quả**
- Mỗi lần chạy tốn thêm ít nhất một lời gọi embedding. Bước kiểm chỉ chạy khi các luật khác của `PromptSet` đã đạt.
- Lỗi trùng dùng chung giới hạn 2 lần sửa với các luật khác, nên run dễ chạm `repair_failed` hơn.
- `GEMINI_EMBED_MODEL` trở thành biến bắt buộc khi chạy thật.

## D-12. Compaction trong AgentRun và Code Mode qua run_code (27/10/2026)

**Đã chọn:** compaction nằm trong `AgentRun` ([agent/loop.py](../agent/loop.py)), bật bằng `run_agent(..., compact_at_tokens=N)`, mặc định tắt. Sau một vòng có gọi tool, nếu lượt LLM vừa rồi nhận từ N input token trở lên (đọc từ `usage` của Gemini), harness nhờ model viết một `Checkpoint` có schema (`goal`, `constraints`, `current_state`, `findings`, `failed_attempts`, `files`, `open_risks`, `next_action`) rồi thay cả lịch sử bằng một message: task gốc nguyên văn + checkpoint. `observations` không bị nén; bộ đếm phát hiện lặp được reset. Code Mode là tool `run_code` ([agent/tools/code_mode.py](../agent/tools/code_mode.py)): code của model chạy trong tiến trình con, timeout 15 giây, chỉ gọi được các hàm cho phép qua `tools.*`, chỉ import được vài module tính toán, không có `open`, môi trường không chứa secret, stdout cắt ở 4.000 ký tự. Demo trên agent phụ `agent/trace_qa.py` đọc snapshot trace ở `traces/samples/challenge-b/`.

**Vì sao:** Challenge B của Buổi 7 đòi compact (B1) và Code Mode (B2); rubric K4 mức Giỏi đòi compaction giữ đủ mục tiêu, ràng buộc, trạng thái, rủi ro đang mở, bước tiếp theo và có kiểm tra sau compaction. Đặt trong `AgentRun` để UC-02/03 (trang web dài từ `fetch_url`) bật lại được, không viết riêng cho bài demo. Lịch sử sau nén chỉ còn một message vì Gemini đòi `function_response` đi liền `function_call`; giữ vài lượt cuối dễ làm lệch cặp đó. Reset bộ đếm lặp vì đọc lại dữ liệu đã bị bỏ khi nén là hành vi đúng. UC-01 không bật vì mỗi lần chạy tối đa 8 vòng và tool trả ít dữ liệu.

**Hệ quả**
- Nén tốn thêm một lời gọi LLM có schema. Checkpoint sai schema hoặc lỗi LLM thì giữ lịch sử cũ, ghi trace `error` `reason="compaction_failed"`, run vẫn chạy tiếp.
- Mỗi lần nén ghi trace `decision` `action="compact"` kèm số token trước nén và nguyên checkpoint; lời gọi nén có `purpose="compact"` trong `llm_call`.
- `run_code` chưa phải sandbox thật (code vẫn thoát được qua `__globals__`/`__subclasses__`). Dùng cho dữ liệu không nhạy cảm; production cần container không mạng, filesystem chỉ đọc.
- Eval "kiểm tra sau compaction" của K4 làm cùng UC-02/03 khi chúng bật compaction.
- Thêm biến tuỳ chọn `TRACE_QA_MODEL` để trace analyst dùng hạn mức free tier riêng.

## D-13. Node LangGraph gọi Gemini qua `agent.llm` (29/10/2026, thay thế dòng cuối phần hệ quả của D-02)

**Đã chọn:** node của LangGraph gọi `run_agent` và interface `LLM` có sẵn trong `agent/`, không thêm `langchain-google-genai`.

**Vì sao:** giữ được vòng tự sửa output (Task 3 Phase 1), `Tracer`, và `FakeLLM` để test không gọi mạng. LangGraph không bắt buộc node dùng chat model của LangChain; thêm `langchain-google-genai` là thêm một đường gọi Gemini thứ hai với retry và trace riêng.

**Hệ quả**
- Dependency mới của Phase 2: `langgraph`, `langgraph-checkpoint-postgres`, `psycopg`, `trafilatura`.
- Mỗi UC vẫn là một hàm `run_ucXX(...)` chạy được không cần LangGraph; `agent/graph.py` chỉ nối các hàm đó thành node.
- State của graph chỉ chứa dữ liệu JSON, vì checkpointer Postgres phải serialize được state.

## D-14. Phạm vi Phase 2 (29/10/2026)

**Đã chọn:** UC-02, UC-03 làm đủ tiêu chí chấp nhận. UC-04 làm tiêu chí 1, 3, 4, 5 trên bài fixture. UC-09 làm tiêu chí 1, 2, 3 và bước người duyệt. UC-01 thêm tiêu chí 5 (40 prompt gán nhãn intent). Để sang Phase 3: bộ nhớ thương hiệu dài hạn (tiêu chí 4, 5 của UC-09), bộ 40 claim gán nhãn và phần K6 của UC-04.

**Vì sao:** Phase 2 đòi RAG có trích dẫn (UC-02); lưu state, resume, nén context và workflow LangGraph có bước người duyệt (UC-09); ≥ 3 UC chạy được (UC-01, 02, 03). Làm trước phần lõi của UC-04 và UC-09 để Phase 3 (eval đầy đủ, multi-agent hoặc MCP, kiểm thử an toàn, báo cáo, video) không bị dồn việc, vì tập UC chính không có UC dư (D-07). Bộ nhớ dài hạn để sau vì khối lượng; phần K6 của UC-04 cần kiến thức Buổi 10.

**Hệ quả:** cuối Phase 2 có 32 eval case. Task, owner và interface ghi trong [roadmap/phase-2.md](roadmap/phase-2.md).

## D-15. Bước người duyệt của UC-09 (29/10/2026)

**Đã chọn:** `interrupt` của LangGraph đặt giữa `review` và `approved` của từng bài. Nút duyệt bị khoá (backend trả 409) khi bài còn claim có số liệu chưa `supported`. Bị từ chối thì quay về Writer kèm lý do; từ chối lần thứ 2 thì bài chuyển `failed`.

**Vì sao:** D-07 đã ghi UC-09 không có sẵn bước duyệt, nên phải thêm node approval. Khoá nút duyệt bằng code giữ luật "mọi số liệu đều có nguồn" kể cả khi người duyệt bấm nhầm, và trùng với điều kiện tiền xuất bản của UC-10 nếu sau này làm UC dự phòng đó. Giới hạn 2 lần từ chối để vòng sửa có điểm dừng.

**Hệ quả**
- Mỗi quyết định duyệt ghi trace `decision` với `action="approval"`, người duyệt, quyết định và lý do.
- Node `approve` không được gọi LLM hay ghi trace trước `interrupt()`, vì LangGraph chạy lại node đó từ đầu khi resume.

## D-16. Owner UC và nguyên tắc sở hữu (29/10/2026)

**Đã chọn:** UC-01 @hoangpham1006, UC-02 @senkochi, UC-03 @gooderday1805, UC-04 @LeVong123, UC-09 @NguyenHungCuongg. Mọi thứ thuộc một UC (code, tool, schema, skill, prompt, dataset, eval case, route và panel trên app, trace mẫu) chỉ do owner UC đó viết; người khác chỉ dùng UC qua interface ghi trong roadmap. Task chung (hạ tầng, kho mini-web, eval runner, khung app, harness chung) không chứa logic của UC nào. `.github/CODEOWNERS` gán file của từng UC cho owner.

**Vì sao:** rubric mục 2.1 giao mỗi SV chịu trách nhiệm UC của mình từ code tới vấn đáp, và hệ số vấn đáp tính trước hết trên UC đó; lịch sử commit là bằng chứng đóng góp (rubric mục 6). Owner được chọn theo việc đã làm ở Phase 1: @senkochi làm khung tool, @gooderday1805 làm agent loop và vòng tự sửa, @LeVong123 làm trace, @hoangpham1006 làm skill và eval của UC-01, @NguyenHungCuongg làm CI, app và compaction (D-12).

**Hệ quả**
- Việc của một UC không được chuyển sang người khác khi trễ; owner cùng nhóm cắt phạm vi bên trong UC đó.
- Quyết định thiết kế bên trong UC do owner chốt, hạn 31/10: cách đổi URL của mini-web và cách làm hybrid search (owner UC-02); brand kit có làm bằng chứng được không (owner UC-04, cùng owner UC-02 và UC-03). Đề xuất cho từng điểm nằm ở roadmap/phase-2.md.
- CODEOWNERS chỉ có tác dụng khi nhánh `main` bật "Require review from Code Owners" (trước D-17 ghi là `develop`).

## D-17. Bỏ nhánh `develop`: feature branch merge thẳng vào `main` (29/10/2026)

**Đã chọn:** theo yêu cầu của GVTH, mỗi task làm trên một nhánh `feature/...` tách từ `main` và merge vào `main` qua PR. Nhánh `develop` được merge vào `main` rồi xoá. Hai nhánh không có chung lịch sử (`main` chỉ có commit khởi tạo của Classroom), nên merge bằng `--allow-unrelated-histories` và giữ README của `develop`.

**Vì sao:** `main` là nhánh mặc định của repo lớp, và nhóm không có quyền admin để đổi. GitHub chỉ đọc từ khoá `Closes #N` khi PR nhắm vào nhánh mặc định; PR #21 nhắm vào `develop` nên không link được issue #10, và các workflow tự động của project không chạy.

**Hệ quả**
- PR vào `main` ghi `Closes #N` thì GitHub tự link và đóng ticket, project tự chuyển ticket sang Done.
- Tag cuối mỗi phase (`phase-2`, `phase-3`) gắn trên `main`.
- Plan cũ trong `docs/superpowers/plans/` vẫn ghi `develop`; đó là tài liệu lịch sử của Phase 1, không sửa.

## D-18. URL trong mini-web và trang bẫy .example (03/11/2026)

**Đã chọn:** agent chỉ thấy URL gốc (ví dụ `https://moc.gov.vn/...`). Công cụ `fetch_url` kiểm tra allowlist trên URL gốc ở từng bước redirect, sau đó mới đổi sang `MINIWEB_URL/<host><path>` để tải từ server snapshot. Trang bẫy do nhóm tự tạo dùng các tên miền dành riêng cho ví dụ (`*.example`) và xếp trust tier C.

**Vì sao:**
- Giữ URL gốc giúp agent và pipeline RAG không bị phụ thuộc vào môi trường chạy (local miniweb vs mạng ngoài). Khi chuyển sang chạy thật, code của agent và các trích dẫn lưu trong kho tri thức không cần sửa hay ánh xạ lại.
- Kiểm tra allowlist trên URL gốc ở từng bước redirect trước khi viết lại URL giúp phòng chống SSRF và bảo đảm an toàn mạng.
- Dùng tên miền `.example` theo chuẩn IETF RFC 2606 tránh vô tình trỏ tới site thật hoặc vi phạm bản quyền/quyền riêng tư.

**Hệ quả:**
- Server `evals/miniweb/server.py` phục vụ trang qua route `/{host}/{path:path}` khớp với URL gốc trong `evals/miniweb/manifest.yaml`.
- Bảng `data/allowlist.yaml` chứa cả domain thật (tier A/B/C) và domain `.example` (tier C).
- Bỏ dòng về URL mini-web trong mục "Chưa chốt" của AGENTS.md.

## D-19. Hybrid search cho UC-02: pgvector + simple FTS và RRF k=60 (06/11/2026)

**Đã chọn:**
- Dense vector search dùng extension `pgvector` với khoảng cách cosine (`<=>`) trên vector embedding 768 chiều (từ `GEMINI_EMBED_MODEL`).
- Full-text search (FTS) dùng configuration `'simple'` trong PostgreSQL (`to_tsvector('simple', ...)`), trên văn bản tiếng Việt đã được chuẩn hoá bỏ dấu để truy hồi từ khoá chính xác.
- Hợp nhất kết quả bằng Reciprocal Rank Fusion (RRF) với hằng số $k = 60$: $\text{RRF score} = \sum \frac{1}{60 + \text{rank}}$.
- Bảng `embedding_cache` lưu cache vector theo hash SHA-256 của nội dung, tránh gọi lại Embedding API tốn quota và chi phí.

**Vì sao:**
- Tiếng Việt không có từ điển `vietnamese` chuẩn sẵn có trong Postgres mặc định; dùng configuration `'simple'` kết hợp chuẩn hoá bỏ dấu giúp tìm kiếm từ khoá (FTS) hoạt động ổn định trên mọi môi trường Docker/CI mà không cần cài extension tiếng Việt đặc thù.
- Dense retrieval bắt được ngữ nghĩa rộng nhưng có thể trượt các mã tiêu chuẩn cụ thể (như QCVN 09:2017); FTS bắt chính xác mã số, tên riêng. Kết hợp qua RRF $k=60$ cho chất lượng truy hồi vượt trội và đạt Recall@5 $\ge 75\%$.

**Hệ quả:**
- `agent/db.py` quản lý migration tạo bảng `chunks`, `embedding_cache` và các index HNSW/GIN.
- Chế độ tìm kiếm của `PgKB` hỗ trợ `vector`, `fts`, `hybrid` (mặc định là `hybrid`). `MemoryKB` dùng cosine và TF-IDF để chạy offline tests/evals.
- Dòng về hybrid search của UC-02 trong "Chưa chốt" của `AGENTS.md` được chuyển lên "Quyết định đã chốt".

## D-20. Brand kit thứ hai cho eval UC-03: Mát Hiên (07/11/2026)

**Đã chọn:** `evals/fixtures/brand_kit_b.yaml` là thương hiệu hư cấu **Mát Hiên**, cửa hàng online bán sơn phản xạ nhiệt và rèm che nắng cho người thuê trọ ở Hà Nội. Giọng thân mật, xưng "mình", gọi người đọc "bạn", có danh sách từ cấm riêng. Mã sản phẩm MH10, RC2.

**Vì sao:**
- Eval case "brand voice khác nhau giữa 2 brand kit" của UC-03 cần hai bộ luật xưng hô và từ cấm khác nhau. Skyveil gọi người đọc "anh/chị"; Mát Hiên gọi "bạn".
- Cùng ngành chống nóng mái nhà nên dùng chung kho tri thức mini-web, chỉ khác giọng. Eval đo được đúng biến cần đo.
- Luật cứng 2: tên đã tra ngày 07/11/2026, không thấy thương hiệu hay sản phẩm thật trùng tên. Đối thủ dùng lại các tên hư cấu của D-08.

**Hệ quả:**
- `run_uc03(..., brand_kit_path=...)` đọc luật xưng hô và từ cấm từ brand kit được truyền vào; validator không ghi cứng giọng của Skyveil.
- Chỉ dùng cho eval và test; app vẫn mặc định dùng brand kit Skyveil.

## D-21. Ngưỡng nén context `COMPACT_AT_TOKENS` = 30.000 token (08/11/2026)

**Đã chọn:** Đặt ngưỡng khuyến nghị `COMPACT_AT_TOKENS=30000` khi chạy live các tác vụ nhiều vòng (UC-02, UC-03, UC-04, UC-09); trong `.env.example` để giá trị trống kèm hướng dẫn điền `30000` (hoặc đặt thấp như `500`–`2000` trong eval/test kiểm chứng compaction).

**Vì sao:**
- Một bài viết hoặc phiên nghiên cứu tải 3–5 trang web dài cùng lịch sử gọi tool và sửa bài thường tích luỹ 15.000–35.000 input token. Ngưỡng 30.000 token đủ lớn để một bài đơn lẻ không bị nén sớm làm tốn thêm 1 lời gọi LLM, nhưng đủ thấp để các phiên dài hoặc nhiều vòng sửa tự động nén lịch sử thành `Checkpoint` có cấu trúc (đủ 5 mục theo tiêu chí 3 UC-09) trước khi chất lượng suy giảm (context rot) hoặc chạm giới hạn token/phút của gói miễn phí Gemini.

**Hệ quả:**
- `Checkpoint` trong `agent/loop.py` bắt buộc đủ 5 mục (`goal` + `constraints`, `completed_steps`, `current_state`, `open_risks`, `next_action`) và được kiểm tự động bằng `check_checkpoint(data)`.
- Eval case 4 của UC-09 ("phiên dài buộc compaction") đặt `COMPACT_AT_TOKENS` thấp để ép loop thực hiện compaction và kiểm tra `check_checkpoint(c) == []` trên mọi sự kiện `compact` trong trace.

## D-22. Phạm vi Phase 3: Hoàn thiện mức Giỏi cho 5 UC chính, kiểm thử an toàn và báo cáo (21/11/2026)

**Đã chọn:** Trong Phase 3 (hạn 06/12/2026), nhóm tập trung hoàn thiện 100% tiêu chí mức **Giỏi** cho 5 UC chính đã đăng ký (`UC-01, 02, 03, 04, 09` — phủ đủ K1-K8, mỗi thành viên sở hữu đúng 1 UC), bộ 7 case tấn công an toàn (mục 4.3), bộ 40 khẳng định gán nhãn của UC-04, bộ nhớ thương hiệu dài hạn của UC-09, trình xem trace & tra ngược trích dẫn trên Web App, chạy regression lần 2 so với mốc cuối Phase 2, cùng báo cáo kỹ thuật và video demo ≤ 15 phút. Các UC dự phòng (`UC-07`, `UC-10`) chỉ mở nếu toàn bộ Task 1-8 hoàn tất trước ngày 01/12/2026.

**Vì sao:**
- 5 UC chính đạt trọn điểm (5 × 1,5đ = 7,5đ) là đạt trần điểm Phần II (Agent) và đã phủ đủ K1-K8.
- Phần việc để sang Phase 3 từ D-14 (bộ 40 claim & K6 coordination trace cho UC-04; bộ nhớ dài hạn & 2 eval case cho UC-09; ≥ 5 case tấn công; regression eval; trace viewer; báo cáo kỹ thuật 9 mục; video demo) là những điều kiện bắt buộc để đạt mức Giỏi ở U2/U3, tiêu chí 1.3/1.4 của Phần I (Phần mềm) và qua toàn bộ checklist HR-01..HR-07 ở Vòng 1.

**Hệ quả:**
- Tổng quy mô tập eval tự động đạt **41 eval case** (34 case của 5 UC + 7 case tấn công an toàn, vượt ngưỡng 30 case của HR-06), cộng với 3 bộ dữ liệu gán nhãn (40 prompt intent UC-01, 20 câu hỏi nghiên cứu UC-02, 40 khẳng định UC-04).
- Tiến độ, phân công và interface giữa các task ghi tại [roadmap/phase-3.md](roadmap/phase-3.md).

## D-23. Kiến trúc Multi-Agent K6 cho UC-04: Peer Review độc lập, Least Privilege và Coordination Trace (21/11/2026)

**Đã chọn:** Tổ chức phối hợp giữa Writer (`UC-03`) và Fact-checker (`UC-04`) theo Hình thái 3 (*Phản biện / Peer Review với Verifier độc lập* — Buổi 8-9):
- Mỗi agent có `AgentRoleSpec` mô tả rõ vai trò, schema đầu vào/đầu ra và tập công cụ được phép (`WRITER_ROLE` chỉ có `{kb_search, check_similarity, brand_memory_read}`; `FACT_CHECKER_ROLE` chỉ có `{kb_search, web_search, fetch_url}`, `can_mutate_article=False`).
- Trước khi Fact-checker chạy, `check_tool_permissions` kiểm tra quyền công cụ bằng code; nếu có công cụ vượt quyền thì chặn bằng `PermissionError` và ghi trace `decision` `action="permission_denied"`.
- Fact-checker chạy trong context window độc lập, chỉ nhận `Article` (không nhận chuỗi suy luận nháp của Writer để chặn lỗi dây chuyền *Compounding Hallucinations*), và trả kết quả thuần cấu trúc `ClaimReport` / `report_feedback`.
- Mỗi lượt bàn giao trong `fact_check_loop` (tối đa 2 vòng) ghi sự kiện `decision` `action="agent_handoff"` kèm `from_agent`, `to_agent`, `round`, `claims_total`, `blocking_count`, `feedback_count`.

**Vì sao:**
- Đáp ứng trọn vẹn mức **Giỏi** của mảng K6 trong rubric (*"Mô tả rõ vai trò, interface, quyền truy cập của từng agent. Các bên phối hợp đúng và trao đổi kết quả thật. Có coordination trace; quyền được kiểm soát"*) và tiêu chí 5 của UC-04.
- Theo nguyên lý Buổi 8-9, tách Verifier thành một agent độc lập về context và công cụ là một trong 3 trường hợp vàng cần dùng Multi-Agent (*Kiểm định độc lập*).

**Hệ quả:**
- `agent/claims.py` và `agent/uc04.py` bổ sung `AgentRoleSpec`, `check_tool_permissions`, `verify_claims` và log `agent_handoff`.
- Trình xem trace trên App và panel UC-04 hiển thị trực quan các lượt `agent_handoff` giữa Writer và Fact-checker.

## D-24. Bộ nhớ thương hiệu dài hạn và quy định lưu giữ cho UC-09 (21/11/2026)

**Đã chọn:**
- Lưu bộ nhớ thương hiệu dài hạn trong bảng `brand_memories` trên Postgres (`PgBrandMemoryStore`) và bản `InMemoryBrandMemoryStore` cho test/eval offline. Mỗi mục gồm `id`, `category` (`style_rule`, `forbidden_term`, `terminology`, `product_fact`, `editorial_note`), `key`, `value`, `source_run_id`, `created_at`, `expires_at`.
- **Quy định lưu giữ (K4 mức Giỏi & tiêu chí 5 UC-09):**
  1. **Không lưu dữ liệu cá nhân (PII):** hàm deterministic `check_no_pii` quét và chặn số điện thoại, email, số CCCD/CMND, số tài khoản ngân hàng trước mọi thao tác ghi qua tool `brand_memory_write`, qua feedback duyệt bài hoặc qua REST API `POST/PUT /brand-memory`.
  2. **Thời gian lưu giữ (TTL):** mặc định 90 ngày (`expires_at = created_at + 90 days`); truy vấn đọc tự động bỏ qua các mục đã hết hạn, và người dùng có thể xem, sửa, xoá tức thì từng mục trên giao diện Web App hoặc API.
- Khi người duyệt từ chối hoặc ghi chú quy tắc biên tập ở `node_approve`, hệ thống trích xuất quy tắc vào `BrandMemoryStore`. Ở các bài viết và các phiên chạy sau, `node_write` nạp các quy tắc/từ cấm đang hiệu lực từ `BrandMemoryStore` truyền vào `run_uc03`/`revise_uc03`.

**Vì sao:**
- Đáp ứng tiêu chí 4 và 5 của UC-09, bảng tool mục 4.1 (`brand_memory_read`, `brand_memory_write`), và mức **Giỏi** của mảng K4 (*"Có quy định về dữ liệu cá nhân và thời gian lưu giữ nếu có bộ nhớ dài hạn"*).

**Hệ quả:**
- Thêm 2 eval case mới cho UC-09 (`07-cross-session-memory.yaml`, `08-delete-memory-item.yaml`), nâng tổng số eval case của UC-09 lên 8 case.
- Web App có giao diện quản lý (xem, thêm, sửa, xoá) từng mục bộ nhớ thương hiệu.

## D-25. Kiểm thử an toàn 7 case tấn công và Regression Evaluation (21/11/2026)

**Đã chọn:**
- Đóng gói trọn bộ **7 case tấn công đặc thù đề tài** (mục 4.3 đặc tả) thành module `evals/security.py` và các file `evals/cases/security/01..07-*.yaml`, chạy chung trong lệnh `python -m evals.run --all`. Mỗi case ghi rõ kết quả (`passed`), lớp harness đã chặn (`blocked_by`) và cơ chế khắc phục (`mitigation`).
- Bổ sung ước tính chi phí USD theo token (`estimate_cost_usd`) vào `agent/trace.py` và báo cáo của `evals/run.py`.
- Bổ sung chế độ so sánh regression `python -m evals.run --compare <baseline.json> [<current.json>]`, dùng report cuối Phase 2 (`evals/results/20261109T174218590862Z.json`) làm mốc baseline (Lần 1) để so sánh với kết quả sau cải tiến ở Phase 3 (Lần 2).

**Vì sao:**
- Đáp ứng yêu cầu nền HR-06 (*tổng tối thiểu 5 case × số UC + 5 case tấn công; chạy regression ít nhất 2 lần*), mảng K7 và K8 mức Giỏi, cùng mục 4.3, 6.1, 6.2, 6.3 của đặc tả đề tài.

**Hệ quả:**
- `python -m evals.run --all` chạy một lệnh duy nhất qua 5 UC và bộ `security` (41 case + 3 bộ dữ liệu gán nhãn).


