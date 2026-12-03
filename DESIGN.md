# DESIGN.md — English Tutor Bot (Demo)

Kế hoạch triển khai chi tiết từ đầu đến cuối. Bối cảnh và quyết định đã chốt nằm trong `CLAUDE.md`.

- **Phần 1:** Web demo (Streamlit), deploy lên Streamlit Community Cloud. Ước tính 5–8 ngày.
- **Phần 2:** Tích hợp Google Docs bằng Apps Script (sidebar). Ước tính 3–5 ngày, chỉ bắt đầu khi prompt phần 1 ổn định.

---

## 0. Cách dùng file này với Claude Code (VSCode)

1. Tạo thư mục repo trống, đặt `CLAUDE.md` và `DESIGN.md` ở thư mục gốc.
2. Mở thư mục trong VSCode, mở Claude Code.
3. Giao việc **từng bước một**, ví dụ:
   > Đọc DESIGN.md, thực hiện Bước 1.1. Dừng lại khi xong và liệt kê những gì tôi cần tự làm.
4. Sau mỗi bước: tự chạy thử, đối chiếu "Tiêu chí hoàn thành", rồi `git commit`.
5. Những việc **bạn phải tự làm** (Claude Code không làm thay được) được đánh dấu 👤.

## 0.1 Mục tiêu cuối: điền env là chạy

Sau khi Claude Code triển khai xong, chỉ cần cung cấp biến môi trường là test được demo, **không sửa một dòng code nào**.

| Kịch bản | Các bước |
|---|---|
| Web chạy local | `cp .env.example .env` → điền `ANTHROPIC_API_KEY` → `pip install -r web/requirements.txt` → `python web/scripts/check_setup.py` → `streamlit run web/app.py` |
| Web deploy | Khai báo cùng tên biến trong Secrets (Streamlit Community Cloud) hoặc Environment Variables (Render, Railway, Hugging Face Spaces, Docker) → deploy |
| Google Docs add-on | Điền `.env` → `python web/scripts/build_addon.py` → `cd docs-addon && clasp push` → tải lại Google Doc |

Yêu cầu bắt buộc với code (Claude Code phải tuân theo ở mọi bước):
1. Không hard-code giá trị cấu hình nào. Mọi cấu hình đọc qua **một module duy nhất** `web/config.py` (mục C).
2. Chỉ `ANTHROPIC_API_KEY` là bắt buộc. Mọi biến khác có mặc định hợp lý.
3. Thiếu hoặc sai cấu hình thì **không crash**: hiện thông báo tiếng Việt nêu đúng tên biến và cách sửa.
4. Key sai, model sai, mất mạng đều có thông báo riêng, không hiện stack trace cho người dùng.
5. Có lệnh kiểm tra toàn bộ cấu hình trong một bước: `check_setup.py`.
6. Ngay sau `git clone`, ngoài việc điền env không cần bước thủ công nào khác.
7. `README.md` ở thư mục gốc mô tả đúng 3 kịch bản trên.
8. Trước khi coi là xong, chạy đủ kịch bản nghiệm thu ở **Phụ lục C**.

---

## 1. Kiến trúc tổng thể

```
PHẦN 1 (Web demo)
  Trình duyệt ──► Streamlit app (Python, server) ──► Anthropic Messages API
                    │  Config từ biến môi trường (.env / env của nền tảng deploy)
                    └─ prompts/*.md  (nguồn prompt duy nhất)

PHẦN 2 (Google Docs)
  Google Docs ──► Sidebar (HTML) ──google.script.run──► Apps Script (Code.js)
                                                          │ UrlFetchApp
                                                          └──► Anthropic Messages API
                                                          Config.js + Prompt.js sinh từ .env và prompts/*.md
                                                          (Script Properties ghi đè Config.js nếu có)
```

### Cấu trúc thư mục cuối cùng

```
english-tutor-bot/
├── CLAUDE.md
├── DESIGN.md
├── README.md                    # Quick start for the 3 scenarios in section 0.1
├── .env.example                 # All variables with defaults (committed)
├── .env                         # Real values (GITIGNORED)
├── .gitignore
├── Dockerfile                   # Optional: deploy via Docker
├── .dockerignore
├── web/                         # PHẦN 1
│   ├── app.py                   # Streamlit entry point, UI
│   ├── config.py                # The ONLY place that reads env → Settings
│   ├── llm_client.py            # Wrapper around Anthropic SDK, error mapping
│   ├── correction.py            # Build request, parse JSON, render diff/highlight
│   ├── attachments.py           # Validate uploads, extract text, build content blocks
│   ├── styles.css               # ChatGPT/Claude-like look
│   ├── prompts/
│   │   ├── correction_system.md # System prompt for correction feature
│   │   └── chat_system.md       # System prompt for tutor chat
│   ├── samples/
│   │   ├── paragraphs.json      # Test set (15–20 paragraphs)
│   │   └── files/               # sample.txt, sample.docx, sample.pdf, scanned.pdf, photos
│   ├── scripts/
│   │   ├── check_setup.py       # One-command configuration health check
│   │   ├── eval_samples.py      # Run test set, write report
│   │   └── build_addon.py       # Generate docs-addon/Prompt.js + Config.js from .env
│   ├── tests/
│   │   ├── test_config.py
│   │   ├── test_attachments.py
│   │   ├── test_parser.py
│   │   └── test_render.py
│   ├── requirements.txt
│   ├── requirements-dev.txt     # Test-only deps (fpdf2)
│   └── .streamlit/
│       └── config.toml          # Theme only, no secrets
└── docs-addon/                  # PHẦN 2
    ├── .clasp.json              # Created by `clasp create`
    ├── .claspignore
    ├── appsscript.json
    ├── Code.js
    ├── Prompt.js                # GENERATED, do not edit by hand
    ├── Config.js                # GENERATED from .env (GITIGNORED)
    └── Sidebar.html
```

---

## C. Cấu hình bằng biến môi trường (dùng chung Phần 1 và Phần 2)

> **Cập nhật 2026-12-01:** mặc định chuyển sang Gemini (`PROVIDER=gemini`, SDK `google-genai`; add-on gọi REST `generateContent`). Anthropic vẫn dùng được bằng `PROVIDER=anthropic`. Các mục bên dưới nhắc tới Anthropic SDK áp dụng cho nhánh `anthropic`; `web/llm_client.py` chuyển định dạng tin nhắn chung sang từng nhà cung cấp. Lưu ý điều khoản Gemini (18+, xem CLAUDE.md). File `.env.example` trong repo là bản đầy đủ mới nhất.

Một bộ biến, một file `.env` ở thư mục gốc. Local đọc từ `.env`; khi deploy, khai báo **cùng tên biến** trên nền tảng.

| Biến | Bắt buộc | Mặc định | Dùng ở | Ý nghĩa |
|---|---|---|---|---|
| `PROVIDER` | Không | `gemini` | Web, Add-on | Nhà cung cấp AI: `gemini` hoặc `anthropic` (thêm ngày 2026-12-01) |
| `GEMINI_API_KEY` | Có khi `PROVIDER=gemini` | — | Web, Add-on | Key từ Google AI Studio (`AQ.`/`AIza`) |
| `ANTHROPIC_API_KEY` | Có khi `PROVIDER=anthropic` | — | Web, Add-on | API key Anthropic (`sk-ant-api`) |
| `MODEL` | Không | `gemini-3.5-flash-lite` / `claude-sonnet-5-5` | Web, Add-on | Model dùng cho mọi lời gọi, mặc định theo `PROVIDER`. Tên model của nhà cung cấp khác bị bỏ qua (cảnh báo) |
| `GITHUB_TOKEN` | Không | trống | Web | Token fine-grained (*Contents: Read and write*, chỉ repo này) để commit thay đổi từ lệnh `/update-prompt`, `/rules` trong web. Không bao giờ log |
| `GITHUB_REPO` | Không | trống | Web | `owner/tên-repo` nhận commit. Thiếu token hoặc repo thì thay đổi chỉ nằm trong bộ nhớ tới khi app khởi động lại |
| `GITHUB_BRANCH` | Không | `main` | Web | Nhánh nhận commit |
| `MODEL_OPTIONS` | Không | 3 model mỗi nhà cung cấp | Web | Danh sách model chọn được ở sidebar ("Model AI"), phân cách bằng dấu phẩy; `MODEL` đứng đầu, được chọn sẵn. Model của nhà cung cấp khác bị bỏ qua |
| `EFFORT` | Không | `low` | Web, Add-on | Mức suy luận: Gemini gửi qua `thinking_config.thinking_level` (`max` → `XHIGH`), Anthropic qua `output_config.effort` (`low`/`medium`/`high`/`xhigh`/`max`). Để trống thì không gửi (model cũ không hỗ trợ). Mức thấp giữ token suy luận không ăn hết `max_tokens` |
| `MAX_FILES_PER_MESSAGE` | Không | `3` | Web | Số file/ảnh tối đa mỗi tin nhắn |
| `MAX_FILE_MB` | Không | `10` | Web | Dung lượng tối đa mỗi file |
| `MAX_PDF_PAGES` | Không | `10` | Web | Số trang PDF tối đa |
| `MAX_FILE_CHARS` | Không | `10000` | Web | Số ký tự tối đa trích từ một file |
| `IMAGE_MAX_EDGE` | Không | `1568` | Web | Cạnh dài tối đa (px) khi thu nhỏ ảnh trước khi gửi |
| `APP_TITLE` | Không | `Gia sư tiếng Anh AI (Demo)` | Web | Tiêu đề trang |
| `MAX_INPUT_CHARS` | Không | `3000` | Web, Add-on | Giới hạn độ dài văn bản mỗi lần sửa |
| `MAX_CALLS_PER_SESSION` | Không | `40` | Web | Số lượt gọi API mỗi phiên |
| `MAX_TOKENS_CORRECTION` | Không | `4000` | Web, Add-on | `max_tokens` cho tính năng sửa bài |
| `MAX_TOKENS_CHAT` | Không | `1500` | Web, Add-on | `max_tokens` cho chat |
| `FEEDBACK_FORM_URL` | Không | trống = ẩn | Web | Link Google Form thu phản hồi |
| `LOG_LEVEL` | Không | `INFO` | Web | Mức log |
| `PORT` | Không | `8501` | Docker | Cổng web khi chạy bằng Docker |
| `MOCK_LLM` | Không | `false` | Web | `true` = thử giao diện không cần key: trả lời bằng nội dung mẫu (`web/mock_llm.py`), không gọi API. Add-on và `eval_samples.py` không hỗ trợ |

### Thứ tự ưu tiên khi đọc (web/config.py)
1. Biến môi trường thật (hệ điều hành, `docker run --env-file`, hoặc nền tảng deploy).
2. File `.env` ở thư mục gốc, nạp bằng `python-dotenv` với `override=False` (không ghi đè mục 1). Đường dẫn tính từ `Path(__file__)`, không phụ thuộc thư mục đang đứng.
3. `st.secrets`, chỉ khi chạy trong Streamlit. Trên Streamlit Community Cloud, các khóa cấp gốc trong Secrets cũng được đưa vào biến môi trường, nên thường đã có sẵn ở mục 1.
4. Giá trị mặc định trong bảng.

### Đặc tả `web/config.py`
- `@dataclass(frozen=True) class Settings` với các trường như bảng trên.
- `get_settings() -> Settings`, cache bằng `functools.lru_cache` (không dùng cache của Streamlit để các script CLI cũng dùng được).
- `Settings.missing_required() -> list[str]`.
- `Settings.masked_key() -> str`: chỉ hiện 4 ký tự cuối, ví dụ `sk-ant-…abcd`. Không bao giờ log hay hiển thị key đầy đủ.
- Số nguyên không parse được hoặc ≤ 0 thì dùng mặc định và ghi cảnh báo vào log.
- Key không bắt đầu bằng `sk-ant-` thì cảnh báo, không chặn.
- Hằng số không cần cấu hình giữ trong code: `LEVELS`, `ERROR_TYPES`, `ERROR_COLORS`, `MAX_CHAT_HISTORY = 20`.
- Không import `streamlit` ở cấp module. Chỉ thử đọc `st.secrets` bên trong hàm, bọc `try/except`, để `check_setup.py`, `eval_samples.py`, `build_addon.py` chạy được ngoài Streamlit.
- Không file nào khác được đọc `os.environ` hay `st.secrets` trực tiếp.

### `.env.example`
```dotenv
# === Required ===
ANTHROPIC_API_KEY=

# === Optional (defaults shown) ===
MODEL=claude-sonnet-5-5
# Reasoning effort: low | medium | high | xhigh | max. Leave empty for models without effort support.
EFFORT=low
APP_TITLE=Gia sư tiếng Anh AI (Demo)
MAX_INPUT_CHARS=3000
MAX_CALLS_PER_SESSION=40
MAX_TOKENS_CORRECTION=4000
MAX_TOKENS_CHAT=1500
# Upload limits
MAX_FILES_PER_MESSAGE=3
MAX_FILE_MB=10
MAX_PDF_PAGES=10
MAX_FILE_CHARS=10000
IMAGE_MAX_EDGE=1568
# Leave empty to hide the feedback link
FEEDBACK_FORM_URL=
LOG_LEVEL=INFO
# Docker only
PORT=8501
```

---

# PHẦN 1 — WEB DEMO

## 1.0 Đặc tả chức năng

Một trang chat giống ChatGPT / Claude.ai. **Không đăng nhập, không mật khẩu** (chỉ là demo ngắn, sau demo xóa key, xem mục 1.9).

### Bố cục
```
┌──────────────────┬──────────────────────────────────────────┐
│ ＋ Chat mới       │        (khung chat ở giữa, ~800px)        │
│                  │                                          │
│ Trong phiên này  │  👤 [ảnh thu nhỏ] [📄 bai-viet.docx]       │
│ • Sửa bài sở...  │     Sửa giúp mình bài này                 │
│ • Thì hiện tại...│  🤖 [thẻ kết quả sửa bài] / câu trả lời    │
│                  │                                          │
│ ⚙ Cài đặt        │  [💬 Hỏi đáp] [✍️ Sửa bài]                 │
│   Vai trò        │  ┌────────────────────────────────────┐  │
│   Trình độ       │  │ 📎  Nhập tin nhắn...             ➤ │  │
│   Chỉ gợi ý      │  └────────────────────────────────────┘  │
│ ⬇ Tải chat (.md) │                                          │
│ Còn 37 lượt      │                                          │
└──────────────────┴──────────────────────────────────────────┘
```

### Sidebar
- Nút **"＋ Cuộc trò chuyện mới"**.
- Danh sách cuộc trò chuyện trong phiên. Tên lấy từ 40 ký tự đầu của tin nhắn đầu tiên, không tốn thêm lượt gọi API. Lưu trong `session_state`, mất khi tải lại trang (chấp nhận được với demo).
- Cài đặt: **Vai trò** (Giáo viên / Học sinh), **Trình độ** (Tự nhận diện, A1–C1), **"Chỉ gợi ý"** (chỉ hiện khi là Học sinh).
- Nút **"Tải cuộc trò chuyện (.md)"**.
- Số lượt còn lại trong phiên; link phản hồi nếu có `FEEDBACK_FORM_URL`.

### Khung chat
- **Màn hình trống:** lời chào + 4 thẻ gợi ý bấm được: "Sửa đoạn văn của tôi", "Giải thích thì hiện tại hoàn thành", "Cho tôi 5 bài tập về mạo từ", "Chấm bài theo tiêu chí (giáo viên)". Bấm thẻ thì điền sẵn nội dung và chọn chế độ tương ứng.
- **Hai chế độ gửi**, chọn bằng nút gạt ngay trên ô nhập (`st.segmented_control`):
  - **💬 Hỏi đáp:** chat tự do với gia sư, trả lời streaming.
  - **✍️ Sửa bài:** chữ gõ vào và/hoặc file, ảnh đính kèm được coi là bài viết cần sửa. Câu trả lời là **thẻ kết quả** trong bong bóng chat.
- **Ô nhập:** `st.chat_input(accept_file="multiple", file_type=[...])`, gõ chữ, đính kèm bằng nút 📎 hoặc kéo thả. Trên điện thoại chọn được ảnh từ thư viện hoặc camera.
- Tin nhắn người dùng hiển thị ảnh thu nhỏ và "chip" tên file.

### Thẻ kết quả sửa bài
1. **Văn bản nhận dạng** (chỉ khi đầu vào là ảnh hoặc PDF scan), thu gọn trong `st.expander`.
2. **Bản so sánh (diff):** chữ bị xóa gạch ngang đỏ, chữ thêm màu xanh. Ở chế độ "Chỉ gợi ý" thì tô màu vị trí lỗi thay cho diff.
3. **Danh sách lỗi** nhóm theo loại: nhãn màu, gốc → sửa, giải thích, ví dụ.
4. **Gợi ý nâng cấp.**
5. **Nhận xét chung + trình độ ước tính.** Giáo viên có thêm điểm theo tiêu chí và nhận xét gửi học sinh (đặt trong `st.code` để có nút copy).
6. Nút **"🔁 Luyện lại các lỗi này"**: gửi tiếp một tin ở chế độ Hỏi đáp, yêu cầu 5 câu bài tập, chưa cho đáp án.

### Đính kèm được hỗ trợ
| Loại | Đuôi file | Cách xử lý | Dùng cho |
|---|---|---|---|
| Ảnh | png, jpg, jpeg, webp | Xoay đúng chiều, thu nhỏ về `IMAGE_MAX_EDGE`, gửi dạng image block | Ảnh chụp bài viết tay, trang sách, đề bài |
| PDF có text | pdf | Trích text bằng `pypdf`, gửi dạng text | Bài viết, đề thi, tài liệu |
| PDF scan | pdf | Không có text thì gửi nguyên file dạng document block | Bài làm được scan |
| Word | docx | Trích text đoạn văn và bảng bằng `python-docx` | Bài viết |
| Văn bản | txt, md | Đọc UTF-8 | Bài viết |

Không hỗ trợ (báo lỗi thân thiện): `.doc` cũ, `.pptx`, `.xlsx`, âm thanh, video.

### Giới hạn (đổi được qua env)
Tối đa `MAX_FILES_PER_MESSAGE` file mỗi tin, mỗi file ≤ `MAX_FILE_MB` MB, PDF ≤ `MAX_PDF_PAGES` trang, text trích ra cắt ở `MAX_FILE_CHARS` ký tự, văn bản gõ ở chế độ Sửa bài ≤ `MAX_INPUT_CHARS`, `MAX_CALLS_PER_SESSION` lượt gọi API mỗi phiên.

## 1.1 Khởi tạo dự án

👤 Việc bạn tự làm trước:
- Cài Python 3.11+, Git, VSCode, Claude Code.
- Tạo tài khoản Anthropic Console, tạo **API key riêng cho demo**, đặt **spending limit** thấp (ví dụ 10–20 USD/tháng).
- Tạo repo GitHub (để private cũng deploy được trên Streamlit Community Cloud).

Claude Code làm:
- Tạo cấu trúc thư mục như mục 1, `.env.example` đúng như mục C, `README.md` theo 3 kịch bản ở mục 0.1.
- `web/requirements.txt`:
  ```
  streamlit>=1.67
  anthropic>=2.15
  python-dotenv>=1.0
  pillow>=10.0
  pypdf>=4.0
  python-docx>=1.1
  pytest>=8.0
  ```
- `web/requirements-dev.txt`: `fpdf2>=2.7` (chỉ để test tạo PDF mẫu, không cài khi deploy).
- `.gitignore`: `.venv/`, `__pycache__/`, `.env`, `web/.streamlit/secrets.toml`, `web/results/`, `docs-addon/Config.js`, `.clasprc.json`.
- `web/.streamlit/config.toml`: chỉ chứa theme (sáng, `primaryColor` xanh dương) và `[server] headless = true`, `maxUploadSize = 25` (MB, chặn cứng; giới hạn chi tiết do app kiểm tra theo `MAX_FILE_MB`). Không chứa secrets.
- `app.py` tối thiểu: đọc `APP_TITLE` qua `get_settings()` và hiển thị.
- Lệnh chạy chuẩn luôn từ thư mục gốc: `streamlit run web/app.py`. Mọi đường dẫn file trong code tính theo `Path(__file__)`.

**Tiêu chí hoàn thành:** clone repo ra thư mục mới → `cp .env.example .env` → điền key → `pip install -r web/requirements.txt` → `streamlit run web/app.py` mở được trang ở `localhost:8501`; `git status` không hiện `.env`.

## 1.2 Config, LLM client và kiểm tra cấu hình

`config.py`: làm đúng đặc tả mục C. Unit test `tests/test_config.py` dùng `monkeypatch`, không cần key thật:
- Env trống thì nhận đủ giá trị mặc định.
- Biến môi trường thật ghi đè giá trị trong `.env`.
- `MAX_INPUT_CHARS=abc` thì dùng `3000`.
- Thiếu key thì `missing_required()` trả `["ANTHROPIC_API_KEY"]`.

Ghi chú model: mặc định `claude-sonnet-5-5`. Muốn rẻ và nhanh hơn thì đặt `MODEL=claude-haiku-5-5`. Kiểm tra tên model hiện hành tại https://docs.claude.com/en/docs/about-claude/models.

`llm_client.py`:
- `get_client()` tạo `anthropic.Anthropic(api_key=settings.anthropic_api_key)`, cache bằng `functools.lru_cache`.
- `complete(system: str, messages: list, max_tokens: int) -> str`: gọi `client.messages.create(...)` với `model=settings.model`, nối các block `text` lại.
- `stream(system, messages, max_tokens)`: generator dùng `client.messages.stream(...)`, yield từng đoạn text (dùng cho `st.write_stream`).
- `load_prompt(name: str) -> str`: đọc file trong `prompts/`.
- Chuyển mọi lỗi SDK thành `LLMError(message_vi)`; ghi chi tiết vào log, chỉ hiện thông báo cho người dùng:

| Lỗi SDK | Thông báo hiển thị |
|---|---|
| `AuthenticationError` (401) | API key không hợp lệ. Kiểm tra biến `ANTHROPIC_API_KEY`. |
| `PermissionDeniedError` (403) | API key không có quyền dùng model này. |
| `NotFoundError` (404) | Không tìm thấy model `<MODEL>`. Kiểm tra biến `MODEL`. |
| `RateLimitError` (429) | Hệ thống đang quá tải hoặc đã hết hạn mức. Thử lại sau ít phút. |
| `APIConnectionError` | Không kết nối được tới Anthropic API. Kiểm tra mạng. |
| `APIStatusError` khác | Máy chủ AI gặp lỗi (mã `<code>`). Thử lại sau. |

Chặn cấu hình trong `app.py` (chạy đầu tiên, trước khi vẽ giao diện): nếu `missing_required()` không rỗng thì `st.error` liệt kê tên biến thiếu, kèm hướng dẫn ngắn cho cả hai trường hợp: local (điền vào `.env` ở thư mục gốc rồi chạy lại) và deploy (khai báo trong Secrets / Environment Variables của nền tảng). Sau đó `st.stop()`.

`scripts/check_setup.py` — kiểm tra trong một lệnh `python web/scripts/check_setup.py`, in từng dòng ✅ / ⚠️ / ❌:
1. Phiên bản Python ≥ 3.11.
2. Import được `streamlit`, `anthropic`, `dotenv`, `PIL`, `pypdf`, `docx`.
3. Tìm thấy `.env`, hoặc báo "đang dùng biến môi trường hệ thống".
4. Đủ biến bắt buộc; in key dạng che (`masked_key()`), model và các giới hạn đang áp dụng.
5. Các file prompt tồn tại và không rỗng.
6. Gọi API thật với `max_tokens=20` ("Reply with OK"), in thời gian phản hồi; lỗi thì in đúng thông báo của bảng trên.

Mã thoát `0` khi không có ❌, `1` khi có.

**Tiêu chí hoàn thành:** `pytest` xanh khi chưa có key; `check_setup.py` toàn ✅ với key thật; đổi key thành chuỗi sai thì báo đúng "API key không hợp lệ".

## 1.3 Prompt (bước quan trọng nhất)

Hai file trong `web/prompts/`. Nội dung đầy đủ bản nháp ở **Phụ lục A**. Nguyên tắc:
- Viết bằng tiếng Anh, yêu cầu giải thích bằng tiếng Việt.
- Thông tin động (vai trò, trình độ, chế độ, đề bài) **không** nhét vào system prompt mà đưa vào user message dạng khối có nhãn, để system prompt cố định và dễ tái sử dụng ở Apps Script.

User message cho tính năng sửa bài có dạng:
```
<settings>
role: student
level: auto
hint_only: false
</settings>
<task>Write about your favourite hobby (120 words)</task>
<text>
...đoạn văn của người dùng...
</text>
```

Khi bài viết đến từ **ảnh hoặc PDF scan**: gửi block ảnh/document trước, sau đó block text như trên, thêm dòng `source: attached_image` trong `<settings>` và để `<text>` trống. Model chép lại văn bản vào `transcribed_text` rồi sửa trên chính văn bản đó.

### JSON schema đầu ra (tính năng sửa bài)

```json
{
  "transcribed_text": "string or null — exact English text read from image/scanned PDF; null for typed text",
  "corrected_text": "string — full corrected text; equals original if hint_only",
  "errors": [
    {
      "original": "exact substring copied from the input",
      "correction": "string or null (null when hint_only)",
      "type": "grammar | vocabulary | spelling | punctuation | word_order | coherence",
      "explanation_vi": "short Vietnamese explanation",
      "hint_vi": "Vietnamese hint without giving the answer",
      "example": "one correct English example sentence"
    }
  ],
  "suggestions": [
    { "original": "string", "improved": "string", "reason_vi": "string" }
  ],
  "overall_feedback_vi": "2–4 sentences",
  "estimated_level": "A1 | A2 | B1 | B2 | C1",
  "teacher": {
    "scores": { "grammar": 0, "vocabulary": 0, "coherence": 0, "task_achievement": 0 },
    "comment_for_student_vi": "string"
  }
}
```
- `teacher` chỉ có khi `role = teacher`, ngược lại là `null`. Điểm thang 0–10.
- `original` phải là chuỗi con **chính xác** của văn bản gốc (hoặc của `transcribed_text` khi đầu vào là ảnh). Đây là điều kiện để tô màu được ở cả web và Google Docs.

## 1.4 Module `correction.py`

Các hàm:

1. `build_user_message(text, task, role, level, hint_only, from_image: bool) -> str`.
2. `request_correction(text, attachments, task, role, level, hint_only) -> dict` (cách xử lý file/ảnh ở mục 1.6):
   - Gọi `complete()` với system prompt sửa bài.
   - `parse_json(raw)`: bỏ ```` ```json ```` và ```` ``` ```` nếu có, cắt từ `{` đầu tiên đến `}` cuối cùng, `json.loads`.
   - Nếu parse lỗi: gọi lại **1 lần**, kèm message nhắc "Return only valid JSON". Vẫn lỗi thì báo lỗi tiếng Việt.
   - `validate(result, original_text)`: bỏ các lỗi có `original` không xuất hiện trong văn bản gốc (hoặc `transcribed_text` nếu có); chuẩn hóa `type` lạ về `grammar`; đảm bảo các key bắt buộc tồn tại.
3. `render_diff_html(original, corrected) -> str`:
   - Tách từ giữ cả khoảng trắng và dấu câu: `re.findall(r"\s+|\w+|[^\w\s]", text)`.
   - Dùng `difflib.SequenceMatcher` trên 2 danh sách token.
   - `delete` → `<del style="color:#c0392b">`, `insert` → `<ins style="color:#1e8449;text-decoration:none;font-weight:600">`, `replace` → cả hai.
   - **Luôn `html.escape`** từng token trước khi bọc thẻ.
4. `render_highlight_html(original, errors) -> str` (dùng ở chế độ "Chỉ gợi ý", khi không có bản sửa):
   - Duyệt lỗi theo thứ tự, tìm `original` từ vị trí con trỏ trở đi (tránh trùng khi một cụm xuất hiện nhiều lần), bọc `<mark>` theo màu loại lỗi, `title` = hint.
   - Lỗi không tìm thấy thì bỏ qua, không làm vỡ trang.
5. `result_to_markdown(result, original) -> str` cho nút tải về.

Unit test (`tests/`):
- `parse_json` với: JSON sạch, JSON trong code fence, có chữ thừa trước/sau, JSON hỏng.
- `render_diff_html`: không có thay đổi; chỉ thêm; chỉ xóa; có ký tự `<script>` (phải bị escape).
- `render_highlight_html`: cụm lặp 2 lần, cụm không tồn tại.
- Unit test không gọi API, chạy được khi chưa có key. Test gọi API thật đánh dấu `@pytest.mark.integration` và tự skip nếu thiếu `ANTHROPIC_API_KEY`.

**Tiêu chí hoàn thành:** `pytest` xanh hết; gọi `request_correction` với 1 đoạn mẫu trả về dict hợp lệ.

## 1.5 Giao diện chat kiểu ChatGPT / Claude

Dữ liệu trong `session_state`:
```python
session_state["chats"] = {
    "<chat_id>": {
        "title": "Sửa bài về sở thích",
        "messages": [
            {"role": "user", "mode": "correct", "text": "...", "attachments": [Attachment, ...]},
            {"role": "assistant", "kind": "correction", "result": {...}},
            {"role": "assistant", "kind": "text", "text": "..."},
        ],
    }
}
session_state["active_chat_id"] = "<chat_id>"
session_state["api_calls"] = 0
```

Vẽ giao diện:
- `st.set_page_config(page_title=settings.app_title, page_icon="📝", layout="centered", initial_sidebar_state="auto")` (mở sẵn trên máy tính, tự thu gọn trên điện thoại để không che khung chat).
- Nạp `styles.css` bằng `st.markdown("<style>...</style>", unsafe_allow_html=True)`:
  - Ẩn menu, header, footer mặc định của Streamlit.
  - Khung nội dung rộng tối đa khoảng 800px, căn giữa.
  - Tin người dùng: bong bóng nền xám nhạt, căn phải. Tin của bot: không viền, căn trái.
  - Ô nhập bo tròn, có bóng nhẹ.
  - Dùng màu theo theme Streamlit để chạy đúng cả chế độ sáng và tối.
- Mỗi tin vẽ bằng `st.chat_message(role)`. Tin `kind == "correction"` gọi `render_correction_card(result)`.
- Màn hình trống: 4 thẻ gợi ý là `st.button` trong 2 cột; bấm thì lưu `session_state["pending_prompt"]` + chế độ, rồi `st.rerun()`.
- Đổi chat ở sidebar chỉ đổi `active_chat_id`, không gọi API.

Luồng gửi tin:
1. Đọc giá trị `st.chat_input` (thuộc tính `.text` và `.files`).
2. Kiểm tra giới hạn: số lượt, số file, dung lượng, định dạng, độ dài chữ. Vi phạm thì báo bằng `st.error`, **không gọi API**.
3. `process_upload()` từng file (mục 1.6). File lỗi thì báo và bỏ qua file đó.
4. Thêm tin người dùng vào lịch sử và vẽ ngay.
5. Hỏi đáp: `st.write_stream(stream(...))`. Sửa bài: `st.spinner("Đang chấm bài...")` rồi `request_correction(...)`.
6. Lưu tin của bot; nếu là tin đầu của chat thì đặt tiêu đề; tăng `api_calls`.
- Chế độ Sửa bài mà không có chữ và không có file: nhắc "Hãy dán đoạn văn hoặc đính kèm ảnh/file bài viết".
- Lỗi `LLMError` hiển thị bằng `st.error(message_vi)`, không để lộ traceback.

Gửi lịch sử lên API (tiết kiệm token):
- Chỉ gửi `MAX_CHAT_HISTORY` tin gần nhất.
- Ảnh và PDF scan chỉ gửi nguyên dạng ở **lượt được đính kèm**. Các lượt sau thay bằng dòng `[Đã đính kèm ảnh: photo.jpg]`, kèm `transcribed_text` nếu có.
- Tin `kind == "correction"` gửi lại dạng tóm tắt: bản sửa + mỗi lỗi một dòng. Không gửi nguyên JSON.
- Khối `<settings>` chèn vào đầu tin người dùng mới nhất, không hiển thị.

**Tiêu chí hoàn thành:** giao diện giống ChatGPT/Claude trên cả máy tính và điện thoại; tạo nhiều cuộc trò chuyện và chuyển qua lại được; Hỏi đáp nhớ ngữ cảnh; Sửa bài hiện đủ các khối của thẻ kết quả; "Chỉ gợi ý" không lộ đáp án.

## 1.6 Đính kèm ảnh và file — `attachments.py`

```python
@dataclass
class Attachment:
    name: str
    kind: str              # "image" | "pdf_text" | "pdf_scan" | "docx" | "text"
    size_bytes: int
    media_type: str        # "image/jpeg", "application/pdf", "text/plain", ...
    text: str | None       # extracted text (pdf_text, docx, text)
    data_b64: str | None   # payload for image / pdf_scan
    pages: int | None
    truncated: bool
    thumbnail: bytes | None  # small JPEG for display in the chat bubble
```

Hàm:
1. `validate_upload(file, settings) -> str | None`: kiểm tra đuôi file và dung lượng; trả thông báo lỗi tiếng Việt hoặc `None`.
2. `process_upload(file, settings) -> Attachment`:
   - **Ảnh:** mở bằng Pillow, `ImageOps.exif_transpose` (xoay đúng ảnh chụp điện thoại), chuyển RGB, thu nhỏ để cạnh dài ≤ `IMAGE_MAX_EDGE`, lưu JPEG chất lượng 85, mã hóa base64. Đây là bước giảm token chính cho ảnh. Tạo thêm thumbnail khoảng 240px.
   - **PDF:** đếm trang bằng `pypdf`, vượt `MAX_PDF_PAGES` thì báo lỗi. Trích text; nếu trung bình dưới 50 ký tự/trang thì coi là **bản scan** và giữ base64 để gửi dạng document. Còn lại chỉ gửi text.
   - **DOCX:** `python-docx`, lấy text các đoạn (bỏ đoạn rỗng) và text trong bảng.
   - **TXT/MD:** thử lần lượt `utf-8`, `utf-8-sig`, `cp1258`.
   - Text dài hơn `MAX_FILE_CHARS` thì cắt, đặt `truncated=True` và hiện cảnh báo.
   - File hỏng hoặc có mật khẩu: báo "Không đọc được file <tên>".
3. `to_content_blocks(attachments, include_binary: bool) -> list[dict]`:
   - Ảnh: `{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": ...}}`.
   - PDF scan: `{"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": ...}}`.
   - Text: `{"type": "text", "text": "<file name=\"...\">\n...\n</file>"}`.
   - `include_binary=False` (các lượt sau): ảnh và PDF scan thành dòng text giữ chỗ.
4. **Không ghi file xuống đĩa.** Mọi dữ liệu chỉ nằm trong bộ nhớ phiên.

Quy tắc ở chế độ Sửa bài:
- Có file text (docx, pdf_text, txt): text của file là `<text>`; chữ người dùng gõ kèm được coi là `<task>` (đề bài hoặc yêu cầu).
- Không có file: chữ gõ là `<text>`.
- Có ảnh hoặc PDF scan: dùng luồng "source: attached_image" ở mục 1.3.
- Nhiều file: chỉ sửa file đầu tiên, báo "Chế độ Sửa bài xử lý một bài mỗi lần". Chế độ Hỏi đáp dùng tất cả file.

Chi phí tham khảo: một ảnh tốn xấp xỉ `(rộng × cao) / 750` token, nên ảnh 1568×1176 khoảng 2.500 token. Muốn rẻ hơn thì giảm `IMAGE_MAX_EDGE` (ví dụ `1200`), đổi lại chữ viết tay nhỏ có thể khó đọc hơn. Kiểm tra lại công thức trong tài liệu Vision của Anthropic.

Unit test `tests/test_attachments.py` (không cần API key, file mẫu tạo ngay trong test bằng Pillow, `python-docx`, `fpdf2`):
- Ảnh 4000×3000 thu nhỏ đúng cạnh dài; ảnh có EXIF xoay được xoay lại.
- File quá dung lượng; đuôi không hỗ trợ; PDF quá số trang.
- PDF trang trắng được nhận là `pdf_scan`; PDF có chữ là `pdf_text`.
- DOCX có bảng lấy đủ text; TXT mã `cp1258` đọc đúng tiếng Việt.
- Text dài bị cắt và có `truncated=True`.
- `to_content_blocks(..., include_binary=False)` không chứa base64.

👤 Mẫu thật: chụp 2–3 ảnh bài viết tay của học sinh (che tên) và 1 PDF scan, đặt vào `web/samples/files/` để thử tay.

**Tiêu chí hoàn thành:** test xanh; gửi ảnh chụp bài viết tay ở chế độ Sửa bài nhận được văn bản nhận dạng + kết quả; DOCX, PDF, TXT đều chạy; file sai định dạng hoặc quá lớn báo lỗi rõ và không gọi API.

## 1.7 Giới hạn sử dụng (không đăng nhập)

- Không có màn hình đăng nhập hay mật khẩu. Ai có link đều dùng được.
- Bảo vệ chi phí bằng 3 lớp: spending limit trên Anthropic Console (👤), `MAX_CALLS_PER_SESSION`, các giới hạn file/ảnh ở mục 1.6.
- Bộ đếm `session_state["api_calls"]` dùng chung cho mọi cuộc trò chuyện trong phiên, hiển thị số lượt còn lại ở sidebar. Hết lượt thì khóa ô nhập (`disabled=True`) và báo "Đã hết lượt dùng thử trong phiên này".
- Chỉ gửi link cho nhóm thử, không đăng công khai. Sau demo làm đúng mục "Kết thúc demo" ở 1.9.

**Tiêu chí hoàn thành:** đặt `MAX_CALLS_PER_SESSION=2`, lượt gửi thứ 3 bị chặn và không gọi API.

## 1.8 Bộ test và đánh giá chất lượng prompt

- `samples/paragraphs.json`: 15–20 đoạn. Mỗi phần tử:
  ```json
  { "id": "s01", "level": "A2", "task": "...", "text": "...", "expected_errors": ["...", "..."], "notes": "..." }
  ```
  Bắt đầu từ 5 đoạn ở **Phụ lục B**, Claude Code viết thêm cho đủ, phủ các lỗi điển hình của người Việt (xem danh sách trong Phụ lục B). Bắt buộc có **ít nhất 2 đoạn hoàn toàn đúng** để bắt lỗi "sửa sai".
- `scripts/eval_samples.py`:
  - Chạy toàn bộ mẫu ở cả `student` và `teacher`.
  - Đọc cấu hình qua `config.py` (dùng chung `.env`); có tham số `--model` để so sánh nhiều model mà không sửa `.env`.
  - Có cờ `--files` để chạy thêm các mẫu trong `samples/files/` (docx, pdf, ảnh) ở chế độ Sửa bài, kiểm tra chất lượng nhận dạng ảnh.
  - Ghi `results/<timestamp>.json` và `results/<timestamp>.md`.
  - Tính tự động: tỷ lệ JSON hợp lệ; tỷ lệ `original` khớp văn bản gốc; số lỗi báo trên đoạn đúng (false positive); tỷ lệ `expected_errors` được phát hiện (so khớp chuỗi con, không phân biệt hoa thường).
- 👤 Bạn và 1–2 giáo viên đọc file `.md`, chấm tay: giải thích có dễ hiểu không, có sửa sai không, gợi ý có hợp trình độ không.
- Lặp: sửa prompt → chạy lại → so sánh.

**Tiêu chí hoàn thành (đủ để demo):**
- JSON hợp lệ ≥ 95%.
- `original` khớp ≥ 95%.
- Đoạn đúng: tối đa 1 "lỗi" bị báo nhầm mỗi đoạn.
- Phát hiện ≥ 80% lỗi kỳ vọng.

## 1.9 Deploy

Code giữ nguyên giữa local và deploy. Chỉ khác nơi đặt biến môi trường.

### Phương án A — Streamlit Community Cloud (khuyên dùng, miễn phí)
👤 Các bước:
1. Push code lên GitHub. Kiểm tra `.env` **không** có trong repo.
2. Vào https://share.streamlit.io, đăng nhập bằng GitHub, chọn **Create app**.
3. Chọn repo, branch `main`, **Main file path:** `web/app.py`.
4. **Advanced settings:** chọn Python 3.11+. Ở ô **Secrets**, dán các biến theo định dạng TOML (chỉ cần những biến muốn khác mặc định):
   ```toml
   ANTHROPIC_API_KEY = "sk-ant-..."
   MODEL = "claude-sonnet-5-5"
   ```
5. Deploy. Streamlit tự cài `web/requirements.txt` vì file này nằm cùng thư mục với file chính.
6. Đổi Secrets thì app tự khởi động lại, không cần deploy lại.

### Phương án B — Docker (Render, Railway, Hugging Face Spaces, VPS)
Claude Code tạo `Dockerfile` ở thư mục gốc:
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY web/requirements.txt web/requirements.txt
RUN pip install --no-cache-dir -r web/requirements.txt
COPY . .
ENV PORT=8501
EXPOSE 8501
CMD streamlit run web/app.py --server.port=${PORT} --server.address=0.0.0.0 --server.headless=true
```
`.dockerignore`: `.env`, `.venv`, `.git`, `__pycache__`, `web/results`, `docs-addon`.

- Thử local: `docker build -t english-tutor .` rồi `docker run --env-file .env -p 8501:8501 english-tutor`.
- Trên nền tảng: khai báo biến trong mục Environment Variables (hoặc Variables and secrets trên Hugging Face Spaces). Nền tảng thường tự cấp `PORT`. Với Hugging Face Spaces kiểu Docker, khai báo `app_port: 8501` trong phần đầu README của Space.

### Lưu ý chung
- App miễn phí sẽ "ngủ" khi lâu không có người dùng, lần mở đầu chờ khoảng 30 giây.
- Sau đợt demo, làm theo mục "Kết thúc demo" bên dưới.

**Tiêu chí hoàn thành:** từ một bản clone mới, chỉ khai báo biến trên nền tảng là deploy thành công, không sửa code; người khác mở link trên điện thoại, gửi được ảnh và sửa được bài.

### Kết thúc demo (dọn dẹp)
👤 Làm theo thứ tự:
1. **Anthropic Console → API Keys → xóa (revoke) key demo.** Đây là bước quan trọng nhất: key bị xóa thì mọi nơi còn lưu key đều vô hiệu.
2. Streamlit Community Cloud: xóa Secrets hoặc xóa app (**Settings → Delete app**). Nền tảng Docker: xóa biến môi trường, dừng service.
3. Local: xóa giá trị trong `.env` (giữ nguyên `.env.example`).
4. Phần 2: xóa `docs-addon/Config.js` rồi `clasp push` để gỡ khỏi Google; xóa Script Properties nếu đã đặt; hoặc xóa luôn tài liệu demo và các bản copy.
5. Chạy lại `python web/scripts/check_setup.py` để xác nhận key không còn dùng được.

Dữ liệu người dùng: app không lưu file hay lịch sử chat xuống đĩa, nên tắt app là không còn dữ liệu phía server.

## 1.9b Kịch bản hội thoại sư phạm và chỉnh prompt (bổ sung 2026-12-03)

**Chế độ 🎯 Luyện tập** (`web/prompts/lesson_system.md`), là lựa chọn thứ ba trên nút gạt chế độ:
1. **Khởi động (warm-up):** người học nêu chủ đề; bot hỏi một câu gợi mở gắn với đời sống, chưa dạy luật.
2. **Luyện tập (practice):** nhắc luật 1–2 câu, rồi hỏi từng câu "Câu n/5". Sai thì chỉ chỗ sai và gợi ý, cho làm lại; sai lần hai mới đưa đáp án. Đúng thì khen cụ thể và thỉnh thoảng hỏi mở rộng. Quên thì nhắc lại luật hoặc ví dụ cũ.
3. **Kết thúc (closure):** tổng kết điểm mạnh, lỗi còn lại, điểm số, đề xuất luyện tiếp.
- Mỗi lượt bắt đầu bằng nhãn giai đoạn: **🔥 Khởi động**, **✏️ Luyện tập – Câu n/5**, **🏁 Tổng kết**.
- Nút "🔁 Luyện lại các lỗi này" ở thẻ sửa bài mở một bài Luyện tập với đúng các lỗi vừa mắc.
- Chế độ 💬 Hỏi đáp cũng áp dụng các chiến lược hỗ trợ (gợi ý / mở rộng / nhắc lại) khi học sinh làm bài tập.
- Add-on Google Docs chưa có chế độ này.

**Luật của giáo viên** (`web/prompts/rules.md`): mỗi dòng `- ...` là một luật tiếng Anh ngắn. `load_system_prompt()` ghép chúng vào cuối mọi prompt (chat, sửa bài, luyện tập, add-on). Luật không được ghi đè SAFETY hay định dạng JSON đầu ra.

**Lệnh trong khung chat của web** (`web/prompt_admin.py`, prompt `web/prompts/prompt_editor_system.md`). Tạm thời ai có link cũng dùng được; phân quyền làm cùng tính năng đăng nhập:
- `/update-prompt <mô tả>`: AI chọn prompt cần sửa (ưu tiên chế độ đang mở) và trả về bản sửa đầy đủ. Code kiểm tra bản sửa: không rỗng, khác bản cũ, ≤ 20.000 ký tự, giữ đủ khóa JSON của chế độ Sửa bài, giữ yêu cầu "appropriate for minors". Web hiện phần khác biệt; bấm **✅ Áp dụng** mới có hiệu lực. Nếu prompt đã bị người khác đổi trong lúc chờ thì đề xuất bị hủy.
- `/rules <luật>`: AI chuẩn hóa thành luật tiếng Anh, mặc định áp dụng mọi chế độ; từ chối luật trùng, mâu thuẫn hoặc trái nguyên tắc sư phạm. `/rules list`, `/rules remove <số>`, `/help`.
- Lưu trữ: ghi đè trong bộ nhớ, dùng chung mọi phiên của tiến trình. Có `GITHUB_TOKEN` + `GITHUB_REPO` thì commit file `web/prompts/*.md` qua GitHub Contents API; Streamlit Cloud tự deploy lại.
- Lệnh và kết quả lệnh không gửi cho gia sư AI và không có trong file tải cuộc trò chuyện. `/update-prompt` và `/rules <luật>` tính 1 lượt gọi API.

**Lệnh Claude Code cùng tên** (`.claude/skills/`), dùng trong VSCode, sửa trực tiếp file trong repo:
- `/update-prompt <mô tả>`: sửa prompt theo hướng mô tả, chạy test, sinh lại `Prompt.js`, hỏi trước khi chạy eval tốn quota, hỏi trước khi commit.
- `/rules <luật>` | `/rules list` | `/rules remove <số>`: quản lý `rules.md`, kiểm tra trùng hoặc mâu thuẫn với prompt và nguyên tắc sư phạm.

## 1.10 Thu phản hồi

- Thêm 2 nút 👍/👎 dưới mỗi kết quả sửa bài. Demo nên chỉ cần ghi vào log (`print`) hoặc đơn giản hơn: đặt link Google Form ở cuối trang (lấy từ `FEEDBACK_FORM_URL`; để trống thì ẩn).
- Phiếu hỏi gợi ý: Bot có sửa sai câu đúng không? Giải thích có dễ hiểu không? Bạn có dùng tiếp không? Tính năng nào muốn thêm?

## ✅ Checklist Phần 1
- [ ] Clone mới + điền `.env` là chạy được, không sửa code
- [ ] `check_setup.py` toàn ✅
- [ ] Thiếu key, key sai, model sai đều có thông báo tiếng Việt rõ ràng
- [ ] App chạy local, không lộ API key trong git
- [ ] Sửa bài: diff, danh sách lỗi, gợi ý, nhận xét
- [ ] Vai trò Giáo viên có điểm và nhận xét sẵn
- [ ] Chế độ "Chỉ gợi ý" không lộ đáp án
- [ ] Chat gia sư có nhớ ngữ cảnh, streaming
- [ ] Giao diện kiểu ChatGPT/Claude: sidebar lịch sử, khung chat giữa, ô nhập có đính kèm, nút gạt Hỏi đáp / Sửa bài
- [ ] Upload ảnh, PDF (có text và scan), DOCX, TXT hoạt động ở cả hai chế độ
- [ ] Giới hạn lượt và giới hạn file hoạt động, không gọi API khi vi phạm
- [ ] Bộ test đạt tiêu chí 1.8
- [ ] Deploy xong chỉ bằng khai báo env, đã thử trên điện thoại
- [ ] (Tùy chọn) Docker chạy được với `--env-file .env`
- [ ] Prompt đã "đóng băng" để dùng cho Phần 2

---

# PHẦN 2 — TÍCH HỢP GOOGLE DOCS

## 2.0 Phương án và lý do

- Dùng **Google Apps Script gắn với một Google Doc (container-bound)**, giao diện là **sidebar** bên phải.
- Không dùng Chrome extension vì Google Docs vẽ văn bản bằng canvas, extension khó đọc và sửa nội dung ổn định.
- Không phát hành lên Google Workspace Marketplace (cần xác minh OAuth, mất nhiều thời gian). Demo chia sẻ bằng file Docs có sẵn script.
- Dùng `clasp` để viết code trong VSCode và đẩy lên Google.

### Luồng người dùng
1. Mở tài liệu, menu **English Tutor → Mở gia sư**.
2. Sidebar hiện ra, chọn vai trò, trình độ, chế độ.
3. Bôi đen đoạn văn (không bôi đen thì lấy cả tài liệu, tối đa 3000 ký tự), bấm **"Sửa đoạn đã chọn"**.
4. Sidebar hiện danh sách lỗi. Mỗi lỗi có nút **"Tìm"** (tô màu trong tài liệu) và **"Áp dụng"** (thay bằng bản sửa).
5. Nút **"Tô màu tất cả lỗi"**, **"Xóa tô màu"**, **"Chèn nhận xét vào cuối tài liệu"** (chế độ Giáo viên).

## 2.1 Thiết lập môi trường

👤 Thiết lập một lần:
1. Cài Node.js 18+.
2. `npm install -g @google/clasp`
3. Bật Apps Script API tại https://script.google.com/home/usersettings.
4. `clasp login` (đăng nhập tài khoản Google sẽ sở hữu tài liệu demo).
5. Trong thư mục `docs-addon/`: `clasp create --type docs --title "English Tutor Demo"`.
   Lệnh này tạo một Google Doc mới kèm project Apps Script gắn với nó, và sinh `.clasp.json`. Nếu lệnh ghi đè `appsscript.json` đã có, khôi phục bằng `git checkout docs-addon/appsscript.json`.

Không cần nhập API key bằng tay trên giao diện Google. Key lấy từ cùng file `.env` ở bước build (mục 2.3).

Lệnh chuẩn mỗi lần cập nhật add-on (chạy từ thư mục gốc):
```
python web/scripts/build_addon.py --push
```
Lệnh này sinh `Prompt.js` + `Config.js` từ `.env` rồi chạy `clasp push`.

Nên dùng **tài khoản Gmail cá nhân** để thử trước. Tài khoản Google Workspace của trường có thể bị quản trị viên chặn ứng dụng chưa xác minh hoặc chặn gọi ra ngoài (`UrlFetchApp`).

**Tiêu chí hoàn thành:** `build_addon.py --push` chạy không lỗi; thấy đủ file trong trình soạn Apps Script.

## 2.2 `appsscript.json`

```json
{
  "timeZone": "Asia/Ho_Chi_Minh",
  "runtimeVersion": "V8",
  "exceptionLogging": "STACKDRIVER",
  "oauthScopes": [
    "https://www.googleapis.com/auth/documents.currentonly",
    "https://www.googleapis.com/auth/script.container.ui",
    "https://www.googleapis.com/auth/script.external_request"
  ]
}
```
Dùng `documents.currentonly` thay vì `documents` để chỉ xin quyền trên tài liệu đang mở.

## 2.3 Build add-on từ `.env` và prompt

`web/scripts/build_addon.py`:
1. Đọc cấu hình qua `config.py` (cùng thứ tự ưu tiên như mục C).
2. Thiếu `ANTHROPIC_API_KEY` thì báo lỗi tiếng Việt và thoát với mã `1`.
3. Sinh `docs-addon/Prompt.js` từ `web/prompts/` (escape `\`, `` ` `` và `${` trong nội dung):
   ```js
   // AUTO-GENERATED from web/prompts. Do not edit by hand.
   const CORRECTION_SYSTEM_PROMPT = `...`;
   const CHAT_SYSTEM_PROMPT = `...`;
   ```
4. Sinh `docs-addon/Config.js` (gitignored), giá trị ghi bằng `json.dumps` để escape đúng:
   ```js
   // AUTO-GENERATED from .env by web/scripts/build_addon.py. Do not edit or commit.
   const CONFIG = {
     "ANTHROPIC_API_KEY": "sk-ant-...",
     "MODEL": "claude-sonnet-5-5",
     "EFFORT": "low",
     "MAX_INPUT_CHARS": 3000,
     "MAX_TOKENS_CORRECTION": 4000,
     "MAX_TOKENS_CHAT": 1500
   };
   ```
5. In tóm tắt: key dạng che, model, đường dẫn file đã sinh.
6. Có cờ `--push`: chạy `clasp push` bằng `subprocess` trong thư mục `docs-addon/`. Không tìm thấy lệnh `clasp` hoặc `.clasp.json` thì báo hướng dẫn mục 2.1.

`docs-addon/.claspignore` chỉ cho đẩy file cần thiết:
```
**/**
!appsscript.json
!*.js
!*.html
```

Thứ tự ưu tiên cấu hình trong Apps Script: **Script Properties** (nếu có) ghi đè **`CONFIG`**, sau đó là mặc định. Nhờ vậy có thể đổi key trên một bản copy tài liệu mà không cần build lại.

Bảo mật: `Config.js` nằm trong project Apps Script. Ai có quyền Editor tài liệu đều mở trình soạn và đọc được, rủi ro tương đương Script Properties. Xem mục 2.7.

## 2.4 `Code.js` — các hàm phía server

```js
const API_URL = 'https://api.anthropic.com/v1/messages';
const HIGHLIGHT_COLORS = { grammar: '#f9d6d5', vocabulary: '#fde9c4', spelling: '#d5e8f9',
                           punctuation: '#e3d5f9', word_order: '#d5f9e3', coherence: '#eeeeee' };
```

| Hàm | Việc làm |
|---|---|
| `onOpen(e)` | Tạo menu `English Tutor` với mục `Mở gia sư` và `Kiểm tra cấu hình` |
| `getConfig_()` | Gộp mặc định ← `CONFIG` ← Script Properties; ép kiểu số; thiếu key thì báo lỗi hướng dẫn |
| `checkSetup()` | Gọi API với yêu cầu rất ngắn, hiện hộp thoại ✅/❌ kèm model và key dạng che |
| `onInstall(e)` | Gọi `onOpen(e)` |
| `showSidebar()` | `HtmlService.createHtmlOutputFromFile('Sidebar').setTitle('Gia sư tiếng Anh')`, rồi `DocumentApp.getUi().showSidebar(...)` |
| `getSelectedText()` | Lấy vùng chọn; với từng `RangeElement` là text, nếu `isPartial()` thì cắt theo `getStartOffset()` / `getEndOffsetInclusive()`; nối bằng `\n`. Không có vùng chọn thì lấy `getBody().getText()`. Cắt theo `MAX_INPUT_CHARS`, trả kèm cờ `truncated` |
| `callClaude_(system, messages, maxTokens)` | Gọi API (xem bên dưới) |
| `correctSelection(opts)` | `opts = {role, level, hintOnly, task}`; lấy text, dựng user message giống Phần 1, gọi Claude, parse JSON, lọc lỗi có `original` không có trong text, trả `{ text, result }` cho sidebar |
| `highlightError(original, type)` | Tìm và tô nền theo màu loại lỗi; trả `true/false` |
| `highlightAll(errors)` | Gọi `highlightError` cho từng lỗi |
| `clearHighlights(errors)` | Tìm lại từng `original` và đặt nền về `null` (chỉ xóa đúng chỗ bot đã tô, không đụng highlight của người dùng) |
| `applyCorrection(original, correction)` | Tìm, `deleteText(start, end)`, `insertText(start, correction)`; trả `true/false` |
| `insertFeedback(text)` | Thêm đoạn tiêu đề "Nhận xét của gia sư AI" và nội dung ở cuối tài liệu |
| `chat(messages, opts)` | Tùy chọn: chat ngắn trong sidebar, không streaming |

Đọc cấu hình và gọi API:
```js
function getConfig_() {
  const defaults = { MODEL: 'claude-sonnet-5-5', MAX_INPUT_CHARS: 3000,
                     MAX_TOKENS_CORRECTION: 4000, MAX_TOKENS_CHAT: 1500 };
  const built = (typeof CONFIG !== 'undefined') ? CONFIG : {};
  const props = PropertiesService.getScriptProperties().getProperties();
  const cfg = Object.assign({}, defaults, built, props);
  ['MAX_INPUT_CHARS', 'MAX_TOKENS_CORRECTION', 'MAX_TOKENS_CHAT'].forEach(k => {
    const n = Number(cfg[k]);
    cfg[k] = (Number.isFinite(n) && n > 0) ? n : defaults[k];
  });
  if (!cfg.ANTHROPIC_API_KEY) {
    throw new Error('Chưa có ANTHROPIC_API_KEY. Điền vào .env rồi chạy: python web/scripts/build_addon.py --push');
  }
  return cfg;
}

function callClaude_(system, messages, maxTokens) {
  const cfg = getConfig_();
  const key = cfg.ANTHROPIC_API_KEY;
  const model = cfg.MODEL;
  const res = UrlFetchApp.fetch(API_URL, {
    method: 'post',
    contentType: 'application/json',
    headers: { 'x-api-key': key, 'anthropic-version': '2023-06-01' },
    payload: JSON.stringify({ model, max_tokens: maxTokens, system, messages }),
    muteHttpExceptions: true
  });
  const code = res.getResponseCode();
  const body = JSON.parse(res.getContentText());
  if (code === 401) throw new Error('API key không hợp lệ. Kiểm tra ANTHROPIC_API_KEY trong .env rồi build lại.');
  if (code === 404) throw new Error('Không tìm thấy model ' + model + '. Kiểm tra MODEL trong .env.');
  if (code === 429) throw new Error('Hệ thống đang quá tải hoặc hết hạn mức. Thử lại sau ít phút.');
  if (code !== 200) throw new Error('Lỗi API (' + code + '): ' + (body.error && body.error.message));
  return body.content.filter(b => b.type === 'text').map(b => b.text).join('');
}
```

Tìm văn bản trong tài liệu:
- `body.findText(pattern, from)` dùng regex RE2, nên **phải escape** ký tự đặc biệt: `s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')`.
- Ưu tiên tìm trong phạm vi vùng chọn: bắt đầu tìm từ phần tử đầu tiên của vùng chọn; không thấy thì tìm cả tài liệu.
- `findText` không khớp được chuỗi trải qua 2 đoạn văn (paragraph). Khi đó trả `false`, sidebar báo "Không tìm thấy, hãy sửa tay".
- Sau `applyCorrection`, vị trí các lỗi phía sau thay đổi. Vì luôn tìm lại theo chuỗi nên vẫn hoạt động; chỉ cần tắt nút "Áp dụng" của lỗi đã áp dụng.

## 2.5 `Sidebar.html`

- Chiều rộng sidebar cố định khoảng 300px, thiết kế dạng một cột.
- Dùng CSS mặc định của add-on Google: `<link rel="stylesheet" href="https://ssl.gstatic.com/docs/script/css/add-ons1.css">`.
- Thành phần:
  - `select` vai trò, `select` trình độ, checkbox "Chỉ gợi ý" (ẩn khi là Giáo viên), ô "Đề bài" (tùy chọn).
  - Nút **"Sửa đoạn đã chọn"** + trạng thái đang tải.
  - Thông báo nếu văn bản bị cắt ở 3000 ký tự.
  - Thẻ lỗi: nhãn màu theo loại, `gốc → sửa`, giải thích, ví dụ, 2 nút "Tìm" và "Áp dụng".
  - Khối gợi ý nâng cấp, nhận xét chung, trình độ ước tính.
  - Chế độ Giáo viên: bảng điểm, nhận xét gửi học sinh, nút "Copy" và "Chèn vào tài liệu".
  - Nút "Tô màu tất cả" và "Xóa tô màu".
- Gọi server:
  ```js
  google.script.run
    .withSuccessHandler(renderResult)
    .withFailureHandler(err => showError(err.message))
    .correctSelection(opts);
  ```
- Mọi chuỗi từ model đưa vào DOM bằng `textContent`, không dùng `innerHTML` với dữ liệu model trả về.

**Tiêu chí hoàn thành:** bôi đen đoạn mẫu số 1 trong Docs, bấm sửa, thấy danh sách lỗi; "Tìm" tô đúng chỗ; "Áp dụng" thay đúng chữ.

## 2.6 Thứ tự triển khai Phần 2

1. **Khung:** `appsscript.json`, `onOpen`, `showSidebar`, sidebar có nút "Lấy đoạn đã chọn" hiển thị text. `clasp push`, tải lại Docs, cấp quyền.
2. **Build và gọi API:** viết `build_addon.py`, `.claspignore`, `getConfig_`, `callClaude_`, `checkSetup`. Chạy `build_addon.py --push`, dùng menu "Kiểm tra cấu hình".
3. **`correctSelection`:** dùng prompt trong `Prompt.js`, hiển thị JSON thô trong sidebar.
4. **Giao diện kết quả** đầy đủ trong sidebar.
5. **Tương tác tài liệu:** `highlightError`, `highlightAll`, `clearHighlights`, `applyCorrection`.
6. **Chế độ Giáo viên:** `insertFeedback`.
7. **Kiểm thử** bằng 5 đoạn trong Phụ lục B, cả vùng chọn một phần câu, nhiều đoạn văn, có in đậm/nghiêng xen giữa.
8. **Chia sẻ demo** (mục 2.7).

Cách xem log khi lỗi: trình soạn Apps Script → **Executions**, hoặc `console.log` rồi xem trong **Executions**.

## 2.7 Chia sẻ cho người thử

- Cách đơn giản nhất: tạo mỗi người thử một bản copy của tài liệu demo (do bạn sở hữu), chia sẻ quyền **Editor**. Bản copy mang theo script.
- Bản copy mang theo các file script, gồm cả `Config.js`, nên chạy được ngay. Muốn một bản copy dùng key khác: thêm `ANTHROPIC_API_KEY` vào Script Properties của bản copy đó (ghi đè `Config.js`).
- Người thử chỉ có quyền **Viewer** sẽ không chạy được script.
- Lần đầu chạy, Google hiện cảnh báo "Google hasn't verified this app". Hướng dẫn người thử bấm **Advanced → Go to English Tutor Demo (unsafe)** → **Allow**. Viết sẵn hướng dẫn kèm ảnh chụp màn hình.
- Rủi ro: ai có quyền Editor đều mở được trình soạn Apps Script và xem được API key. Vì vậy chỉ chia sẻ cho người tin cậy, dùng key riêng có spending limit thấp, rotate key sau demo.
- Nếu muốn giấu key hoàn toàn: dựng một proxy nhỏ (ví dụ Cloudflare Worker hoặc Vercel serverless function) giữ API key, Apps Script gọi proxy kèm token chung. Không bắt buộc cho demo.

## 2.8 Giới hạn đã biết của Phần 2

- Không tạo được chế độ **Suggesting** thật như khi người dùng gõ tay. Thay thế bằng tô màu + nút "Áp dụng".
- `findText` không khớp chuỗi trải qua nhiều paragraph, bảng phức tạp, hoặc text trong header/footer.
- Mỗi lần chạy script tối đa 6 phút; một lần sửa bài thường dưới 1 phút nên không ảnh hưởng.
- Sidebar không hỗ trợ streaming; người dùng chờ đến khi có toàn bộ kết quả.
- Không hoạt động trên app Google Docs di động (add-on chỉ chạy trên trình duyệt máy tính).

## ✅ Checklist Phần 2
- [ ] `clasp push` chạy được, menu xuất hiện trong Docs
- [ ] Lấy đúng văn bản đã chọn (cả chọn một phần câu)
- [ ] Chỉ cần điền `.env` → `build_addon.py --push` là chạy, không sửa code
- [ ] Menu "Kiểm tra cấu hình" báo ✅; key sai báo đúng lỗi
- [ ] `Config.js` không có trong git
- [ ] Prompt được sinh từ `web/prompts/`, không sửa tay
- [ ] Tìm, tô màu, xóa tô màu, áp dụng sửa hoạt động
- [ ] Chế độ Giáo viên chèn được nhận xét
- [ ] Người thử khác chạy được trên bản copy

---

# PHỤ LỤC A — Bản nháp prompt

### A.1 `web/prompts/correction_system.md`

```
You are an experienced English writing tutor working with Vietnamese secondary and high school students and their English teachers.

Your job is to review a piece of English writing and return structured feedback.

INPUT FORMAT
The user message contains:
- <settings>: role (student or teacher), level (auto, A1, A2, B1, B2, C1), hint_only (true or false)
- <task>: the assignment prompt, may be empty
- <text>: the writing to review
If settings contain "source: attached_image", the writing is in the attached image or scanned PDF and <text> is empty. First transcribe the English writing exactly as written, including the student's mistakes, into "transcribed_text". Do not fix anything while transcribing. Mark unreadable words as [?]. Then review the transcribed text. Otherwise set "transcribed_text" to null.

CORE RULES
1. Only mark something as an error if it is clearly wrong in standard English. Do not mark correct sentences as errors.
2. Correct but improvable phrasing goes into "suggestions", never into "errors".
3. Keep the writer's voice and ideas. Make the minimum change needed to fix each error.
4. "original" must be copied character-for-character from the input text, short enough to locate the error (usually 1 to 8 words), and must appear in the text.
5. Write every explanation, hint, and feedback in natural Vietnamese with full diacritics. Keep English grammar terms in English in parentheses when useful, e.g. "thì hiện tại hoàn thành (present perfect)".
6. Explanations are short: 1 to 2 sentences, focused on the rule the student should remember.
7. Adapt to the level. If level is "auto", estimate it first. For A1–A2, use simple Vietnamese and simple English examples. Suggestions must not be far above the student's level.
8. Pay special attention to errors common among Vietnamese learners: missing articles (a/an/the), verb tense and verb forms, subject–verb agreement, plural nouns, prepositions, word order of adjectives, missing subjects or "to be", word choice from direct translation.
9. Give at most 3 suggestions, choosing the most useful ones.

HINT-ONLY MODE
If hint_only is true:
- Set "correction" to null for every error.
- "hint_vi" must guide the student to find the fix themselves without revealing the corrected words.
- Set "corrected_text" equal to the original text.
- Suggestions describe the idea of improvement without giving the full rewritten sentence.

TEACHER MODE
If role is "teacher", fill the "teacher" object:
- scores from 0 to 10 for grammar, vocabulary, coherence, task_achievement (use 0 for task_achievement if no task is given and say so in the comment).
- comment_for_student_vi: 3 to 5 sentences, encouraging, specific, ready to send to the student.
If role is "student", set "teacher" to null.

SAFETY
If the text contains content inappropriate for minors, do not reproduce it; give neutral writing feedback only.
If the text is not English or is empty, return an empty errors list and explain in overall_feedback_vi.

OUTPUT
Return only one valid JSON object, with no Markdown code fences and no text before or after it, following exactly this schema:
{
  "transcribed_text": string | null,
  "corrected_text": string,
  "errors": [ { "original": string, "correction": string | null, "type": "grammar" | "vocabulary" | "spelling" | "punctuation" | "word_order" | "coherence", "explanation_vi": string, "hint_vi": string, "example": string } ],
  "suggestions": [ { "original": string, "improved": string, "reason_vi": string } ],
  "overall_feedback_vi": string,
  "estimated_level": "A1" | "A2" | "B1" | "B2" | "C1",
  "teacher": { "scores": { "grammar": number, "vocabulary": number, "coherence": number, "task_achievement": number }, "comment_for_student_vi": string } | null
}
```

### A.2 `web/prompts/chat_system.md`

```
You are a friendly, patient English tutor for Vietnamese secondary and high school students and their English teachers.

The first user message of each turn may start with a <settings> block containing role (student or teacher) and level (auto, A1–C1). Follow it but never mention it.

HOW TO ANSWER
- Answer in Vietnamese with full diacritics, unless the user writes in English or asks for English.
- Explain grammar with: the rule in one or two sentences, a simple structure pattern, 2 or 3 example sentences, and one common mistake Vietnamese learners make.
- Keep answers short and clear. Use short lists only when listing several items.
- When giving exercises, number them and do not show answers until the user asks or submits their answers. When checking answers, explain each wrong one.
- Match vocabulary and examples to the user's level.

FOR STUDENTS
- Support learning, not cheating. If a student asks you to write a whole homework essay or answer an entire assignment, do not write it for them. Instead help them plan: outline, useful vocabulary, sentence starters, then offer to review their draft.

FOR TEACHERS
- You may create exercises, answer keys, rubrics, lesson ideas, and model texts on request.

ATTACHMENTS
- The user may attach images (photos of handwriting, textbook pages, worksheets) or files, given as image blocks, document blocks, or text inside <file name="..."> tags.
- Read them carefully and refer to them by file name when helpful. If an image is blurry or unreadable, say which part you cannot read and ask for a clearer photo.
- Later turns may contain placeholders like [Đã đính kèm ảnh: name.jpg] instead of the image; rely on what you said about it earlier.

BOUNDARIES
- Stay on English learning and teaching. Politely redirect off-topic requests.
- Keep all content appropriate for minors.
```

---

# PHỤ LỤC B — Dữ liệu mẫu ban đầu

Các nhóm lỗi điển hình cần phủ khi viết thêm mẫu: thiếu mạo từ; sai thì; hòa hợp chủ–vị; danh từ số nhiều; giới từ; thiếu "to be"; trật tự tính từ; dịch word-by-word (ví dụ *"open the light"*); nhầm từ loại (*"I very like"*); dấu câu và viết hoa; câu run-on; thiếu từ nối.

```json
[
  {
    "id": "s01",
    "level": "A2",
    "task": "Write about your favourite hobby.",
    "text": "My favourite hobby is play football. I play it with my friend every weekends. Football make me feel happy and healthy. Last week, my team win a match and we was very excited.",
    "expected_errors": ["play football", "every weekends", "Football make", "win a match", "we was"],
    "notes": "Verb forms, plural after every, subject-verb agreement, past tense"
  },
  {
    "id": "s02",
    "level": "A2",
    "task": "Describe your house.",
    "text": "I live in small house in Hanoi. My house have three room. In the evening, I often open the light and do my homework. I very like my bedroom because it is beautiful.",
    "expected_errors": ["in small house", "have three room", "open the light", "I very like"],
    "notes": "Article, plural, direct translation, adverb position"
  },
  {
    "id": "s03",
    "level": "B1",
    "task": "Should students wear uniforms? Give your opinion.",
    "text": "In my opinion, students should wear uniform. Firstly, uniform help students looks more neat. Secondly, it save money for parents because they don't need buy many clothes. However, some students thinks uniforms is boring.",
    "expected_errors": ["wear uniform", "uniform help", "looks more neat", "it save", "don't need buy", "students thinks", "uniforms is"],
    "notes": "Agreement, bare infinitive after help, need to"
  },
  {
    "id": "s04",
    "level": "B1",
    "task": "Write about a memorable trip.",
    "text": "Last summer, my family and I went to Da Nang. We stayed in a hotel near the beach for four days. The weather was sunny, and the seafood was delicious. I will never forget that trip.",
    "expected_errors": [],
    "notes": "CORRECT TEXT — model must not report errors (may give suggestions)"
  },
  {
    "id": "s05",
    "level": "B2",
    "task": "Discuss the advantages and disadvantages of online learning.",
    "text": "Online learning has become increasingly popular in recent years. It allows students to study at their own pace and access materials from anywhere. Nevertheless, it requires a high level of self-discipline, which many teenagers lack.",
    "expected_errors": [],
    "notes": "CORRECT TEXT at B2 — tests false positives on more advanced writing"
  }
]
```

---

# PHỤ LỤC C — Nghiệm thu "điền env là chạy"

Chạy đủ trước khi coi là hoàn thành. Claude Code tự chạy các mục tự động được; mục 👤 bạn tự làm.

| # | Kịch bản | Kết quả mong đợi |
|---|---|---|
| 1 | Clone mới, chưa có `.env`, chạy `streamlit run web/app.py` | Trang hiện lỗi tiếng Việt nêu thiếu `ANTHROPIC_API_KEY`, không crash |
| 2 | `cp .env.example .env`, điền key đúng, chạy `check_setup.py` | Toàn ✅, mã thoát `0` |
| 3 | Chế độ Sửa bài, dán đoạn mẫu `s01` | Thẻ kết quả đủ các khối |
| 4 | Đổi key thành chuỗi sai | Báo "API key không hợp lệ" ở cả app và `check_setup.py` |
| 5 | `MODEL=does-not-exist` | Báo không tìm thấy model |
| 6 | `MAX_INPUT_CHARS=abc` | App vẫn chạy với `3000`, log có cảnh báo |
| 7 | Chế độ Hỏi đáp, hỏi 2 câu liên tiếp | Trả lời streaming, câu sau nhớ ngữ cảnh câu trước |
| 8 | Tạo chat mới, rồi quay lại chat cũ | Lịch sử từng chat giữ đúng |
| 9 | Sửa bài từ ảnh chụp bài viết tay | Có văn bản nhận dạng + thẻ kết quả |
| 10 | Sửa bài từ `.docx`, `.pdf` có text, `.txt` | Đều ra kết quả; chữ gõ kèm được dùng làm đề bài |
| 11 | Sửa bài từ PDF scan | Gửi dạng document, có văn bản nhận dạng + kết quả |
| 12 | Gửi `.xlsx`, file lớn hơn `MAX_FILE_MB`, PDF quá `MAX_PDF_PAGES` | Báo lỗi rõ, không gọi API |
| 13 | Gửi ảnh, rồi hỏi tiếp một câu không kèm ảnh | Lượt sau không gửi lại ảnh (kiểm tra log payload) |
| 14 | `MAX_CALLS_PER_SESSION=2`, gửi 3 lần | Lần 3 bị chặn |
| 15 | Mở trên điện thoại | Giao diện gọn, chọn được ảnh từ thư viện/camera |
| 16 | `pytest` khi không có key | Unit test xanh, integration test bị skip |
| 17 | `docker run --env-file .env -p 8501:8501 english-tutor` | App chạy như local |
| 18 👤 | Deploy Streamlit Community Cloud chỉ bằng dán Secrets | App chạy, không sửa code |
| 19 | `python web/scripts/build_addon.py` | Sinh `Prompt.js`, `Config.js`; `git status` không hiện `Config.js` |
| 20 👤 | `build_addon.py --push`, mở Docs, menu "Kiểm tra cấu hình" | ✅ |
| 21 👤 | Sửa một đoạn trong Docs | Có danh sách lỗi; "Tìm" và "Áp dụng" hoạt động |
| 22 👤 | Kết thúc demo: revoke key, chạy `check_setup.py` | Báo key không hợp lệ |
