# Gia sư tiếng Anh AI (Demo)

Bot chat AI giúp giáo viên và học sinh Việt Nam sửa bài viết tiếng Anh, giải thích lỗi bằng tiếng Việt và luyện tập lại đúng lỗi vừa mắc.

- **Phần 1 — Web demo** (`web/`): trang chat kiểu ChatGPT/Claude, ba chế độ 💬 Hỏi đáp, ✍️ Sửa bài, 🎯 Luyện tập (khởi động → luyện từng câu có gợi ý → tổng kết), đính kèm ảnh/PDF/DOCX/TXT.
- **Phần 2 — Google Docs add-on** (`docs-addon/`): sidebar sửa đoạn văn ngay trong Google Docs.

Bối cảnh và quyết định: [CLAUDE.md](CLAUDE.md). Kế hoạch chi tiết: [DESIGN.md](DESIGN.md).

**Chỉ cần điền biến môi trường là chạy, không sửa code.** Nhà cung cấp AI chọn bằng `PROVIDER`: `gemini` (mặc định) hoặc `anthropic`. Chỉ key của nhà cung cấp đang chọn là bắt buộc.

> ⚠️ **Điều khoản Gemini API:** người dùng phải từ 18 tuổi, và không được dùng trong ứng dụng "directed towards or likely to be accessed by individuals under the age of 18". Ở gói miễn phí, Google có thể dùng dữ liệu gửi lên để cải thiện sản phẩm và cho người xem xét. Với học sinh dưới 18 tuổi, dùng `PROVIDER=anthropic`.

---

## 1. Web chạy local

Cần Python 3.11+.

```bash
cp .env.example .env                 # Windows PowerShell: Copy-Item .env.example .env
# Mở .env, điền GEMINI_API_KEY=... (hoặc PROVIDER=anthropic + ANTHROPIC_API_KEY=sk-ant-api...)
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r web/requirements.txt
python web/scripts/check_setup.py    # phải toàn ✅
streamlit run web/app.py             # mở http://localhost:8501
```

Luôn chạy lệnh từ thư mục gốc repo.

## 2. Web deploy

> **Chỉ muốn thử giao diện, chưa có key?** Khai báo `MOCK_LLM = "true"`. App chạy đủ các màn hình với câu trả lời mẫu, không tốn tiền. Khi có key thì xóa dòng này.

### Streamlit Community Cloud (khuyên dùng, miễn phí)

1. Push repo lên GitHub (kiểm tra `.env` **không** có trong repo).
2. Vào https://share.streamlit.io → **Create app** → chọn repo, branch `main`, **Main file path:** `web/app.py`.
3. **Advanced settings:** chọn Python 3.11+ và dán vào ô **Secrets** (chỉ cần các biến muốn khác mặc định):
   ```toml
   GEMINI_API_KEY = "AQ...."
   ```
   Hoặc dùng Anthropic:
   ```toml
   PROVIDER = "anthropic"
   ANTHROPIC_API_KEY = "sk-ant-api03-..."
   ```
4. Deploy. Sửa Secrets thì app tự áp dụng sau khoảng 1 phút (Streamlit báo "Changes take around a minute to propagate"), không cần reboot. Tab đang mở cũng nhận giá trị mới ở lần thao tác tiếp theo, hoặc tải lại trang.
5. **Link gửi người dùng thử:** thêm `/~/+/` vào cuối, ví dụ `https://<tên-app>.streamlit.app/~/+/`. Link này mở thẳng app, không có khung bao của Streamlit Cloud (badge "Created by", "Hosted with Streamlit"). Badge nằm ở trang bao ngoài nên CSS trong app không ẩn được. Đây là đường dẫn nội bộ của Streamlit Cloud, không có trong tài liệu chính thức. Nếu app đang "ngủ", mở link thường một lần để đánh thức.

### Docker (Render, Railway, Hugging Face Spaces, VPS)

```bash
docker build -t english-tutor .
docker run --env-file .env -p 8501:8501 english-tutor
```

Trên nền tảng: khai báo cùng tên biến trong **Environment Variables** (Hugging Face: *Variables and secrets*). Nền tảng thường tự cấp `PORT`. Với Hugging Face Spaces kiểu Docker, thêm `app_port: 8501` vào phần đầu README của Space.

## 3. Google Docs add-on

Thiết lập một lần (chi tiết: DESIGN.md mục 2.1):

```bash
npm install -g @google/clasp
# Bật Apps Script API: https://script.google.com/home/usersettings
clasp login
cd docs-addon && clasp create --type docs --title "English Tutor Demo" && cd ..
git checkout docs-addon/appsscript.json   # nếu clasp create ghi đè file này
```

Mỗi lần cập nhật (từ thư mục gốc):

```bash
python web/scripts/build_addon.py --push   # sinh Prompt.js + Config.js từ .env và web/prompts, rồi clasp push
```

Tải lại Google Doc → menu **English Tutor → Kiểm tra cấu hình** (phải ✅) → **Mở gia sư**. Add-on dùng cùng `PROVIDER` và key với web.

> Ai có quyền Editor tài liệu đều đọc được API key trong trình soạn Apps Script. Chỉ chia sẻ cho người tin cậy, dùng key riêng có giới hạn chi tiêu thấp.

---

## Biến môi trường

Thứ tự ưu tiên: biến môi trường thật > file `.env` ở thư mục gốc > `st.secrets` > mặc định. Giá trị sai (không phải số, ≤ 0, model của nhà cung cấp khác) thì dùng mặc định và ghi cảnh báo vào log.

| Biến | Bắt buộc | Mặc định | Dùng ở | Ý nghĩa |
|---|---|---|---|---|
| `PROVIDER` | Không | `gemini` | Web, Add-on | Nhà cung cấp AI: `gemini` hoặc `anthropic` |
| `GEMINI_API_KEY` | Có khi `PROVIDER=gemini` | — | Web, Add-on | Key từ https://aistudio.google.com/apikey (bắt đầu `AQ.` hoặc `AIza`) |
| `ANTHROPIC_API_KEY` | Có khi `PROVIDER=anthropic` | — | Web, Add-on | Key từ https://console.anthropic.com (bắt đầu `sk-ant-api`) |
| `MODEL` | Không | `gemini-3.5-flash-lite` / `claude-sonnet-5-5` | Web, Add-on | Model mặc định theo nhà cung cấp. Mạnh hơn: `gemini-4-hydrogen`; rẻ hơn với Anthropic: `claude-haiku-5-5` |
| `MODEL_OPTIONS` | Không | Gemini: `gemini-3.5-flash-lite, gemini-4-hydrogen, gemini-4-carbon`; Anthropic: `claude-sonnet-5-5, claude-haiku-5-5, claude-opus-5-5` | Web | Danh sách model người dùng chọn được ở sidebar (phân cách bằng dấu phẩy). `MODEL` luôn đứng đầu và được chọn sẵn |
| `EFFORT` | Không | `low` | Web, Add-on | Mức suy luận `low`/`medium`/`high`/`xhigh`/`max` (Gemini: `thinking_level`; Anthropic: `effort`). Để trống thì không gửi |
| `APP_TITLE` | Không | `Gia sư tiếng Anh AI (Demo)` | Web | Tiêu đề trang |
| `MAX_INPUT_CHARS` | Không | `3000` | Web, Add-on | Giới hạn độ dài văn bản mỗi lần sửa / mỗi tin nhắn |
| `MAX_CALLS_PER_SESSION` | Không | `40` | Web | Số lượt gọi API mỗi phiên |
| `MAX_TOKENS_CORRECTION` | Không | `4000` | Web, Add-on | Số token đầu ra tối đa cho tính năng sửa bài |
| `MAX_TOKENS_CHAT` | Không | `1500` | Web, Add-on | Số token đầu ra tối đa cho chat |
| `MAX_FILES_PER_MESSAGE` | Không | `3` | Web | Số file/ảnh tối đa mỗi tin nhắn |
| `MAX_FILE_MB` | Không | `10` | Web | Dung lượng tối đa mỗi file |
| `MAX_PDF_PAGES` | Không | `10` | Web | Số trang PDF tối đa |
| `MAX_FILE_CHARS` | Không | `10000` | Web | Số ký tự tối đa trích từ một file |
| `IMAGE_MAX_EDGE` | Không | `1568` | Web | Cạnh dài tối đa (px) khi thu nhỏ ảnh |
| `FEEDBACK_FORM_URL` | Không | trống = ẩn | Web | Link Google Form thu phản hồi |
| `LOG_LEVEL` | Không | `INFO` | Web | Mức log |
| `PORT` | Không | `8501` | Docker | Cổng web khi chạy bằng Docker |
| `MOCK_LLM` | Không | `false` | Web | `true` = thử giao diện không cần key, trả lời bằng nội dung mẫu, không gọi API |
| `GITHUB_TOKEN` | Không | trống | Web | Token GitHub (fine-grained, quyền *Contents: Read and write* chỉ trên repo này) để lưu lâu dài thay đổi từ lệnh `/update-prompt`, `/rules` trong web |
| `GITHUB_REPO` | Không | trống | Web | Repo nhận commit, dạng `owner/tên-repo` |
| `GITHUB_BRANCH` | Không | `main` | Web | Nhánh nhận commit (nhánh Streamlit Cloud đang deploy) |

> Không dùng token của các gói chat cá nhân: `claude setup-token` (`sk-ant-oat...`), Gemini/ChatGPT Plus. App tự phát hiện và báo khi key sai loại.

## Kiểm thử và đánh giá prompt

```bash
pip install -r web/requirements-dev.txt
pytest web/tests                              # unit test, không cần key; test gọi API thật tự skip nếu thiếu key
python web/scripts/eval_samples.py            # chạy 18 đoạn mẫu × 2 vai trò, ghi web/results/<thời gian>.md
python web/scripts/eval_samples.py --files    # thêm mẫu ảnh/PDF/DOCX trong web/samples/files
python web/scripts/eval_samples.py --model gemini-3.5-flash-lite   # so sánh model khác mà không sửa .env
```

## Chỉnh hành vi của gia sư AI

Prompt nằm trong `web/prompts/` (`chat_system.md`, `correction_system.md`, `lesson_system.md`). Luật bổ sung của giáo viên nằm trong `rules.md` và được ghép vào mọi prompt.

### Gõ lệnh ngay trong khung chat của web

```text
/help
/update-prompt Ở chế độ Luyện tập, cho 8 câu thay vì 5 và luôn có 1 câu viết tự do
/rules Luôn khen một điểm làm tốt trước khi chỉ lỗi
/rules list
/rules remove 2
```

- `/update-prompt`: AI đề xuất bản sửa prompt (xem được chi tiết thay đổi), bấm **✅ Áp dụng** mới có hiệu lực.
- `/rules`: AI chuẩn hóa thành luật tiếng Anh ngắn, thêm ngay.
- AI từ chối yêu cầu trái nguyên tắc sư phạm (làm bài hộ, lộ đáp án ở chế độ "Chỉ gợi ý", nội dung không phù hợp vị thành niên). Code cũng chặn bản sửa làm mất định dạng JSON của chế độ Sửa bài.
- Thay đổi có hiệu lực ngay cho **mọi người dùng**. Có `GITHUB_TOKEN` + `GITHUB_REPO` thì thay đổi được commit vào repo (lưu lâu dài, xem và hoàn tác được trong lịch sử git). Không có thì mất khi app khởi động lại.
- ⚠️ Hiện **ai có link cũng dùng được** các lệnh này. Phân quyền giáo viên / học sinh sẽ làm cùng tính năng đăng nhập.
- Sau khi app commit lên GitHub, nhớ `git pull` ở máy trước khi sửa tiếp. Add-on Google Docs nhận prompt mới sau `python web/scripts/build_addon.py --push`.

### Trong Claude Code (dành cho lập trình viên)

Các lệnh cùng tên `/update-prompt` và `/rules` trong Claude Code (VSCode) sửa thẳng file trong repo, chạy test, sinh lại `docs-addon/Prompt.js` rồi hỏi trước khi commit.

## Kết thúc demo

1. **Thu hồi key demo** (quan trọng nhất): Google AI Studio → API Keys → xóa key; hoặc Anthropic Console → API Keys → revoke.
2. Streamlit Cloud: xóa Secrets hoặc xóa app. Docker: xóa biến môi trường, dừng service.
3. Local: xóa giá trị trong `.env`.
4. Add-on: xóa `docs-addon/Config.js` rồi `clasp push`; xóa Script Properties nếu đã đặt.
5. Chạy lại `python web/scripts/check_setup.py` để xác nhận key không còn dùng được.

App không ghi file hay lịch sử chat xuống đĩa; tắt app là không còn dữ liệu phía server.
