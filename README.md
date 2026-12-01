# Gia sư tiếng Anh AI (Demo)

Bot chat AI giúp giáo viên và học sinh Việt Nam sửa bài viết tiếng Anh, giải thích lỗi bằng tiếng Việt và luyện tập lại đúng lỗi vừa mắc.

- **Phần 1 — Web demo** (`web/`): trang chat kiểu ChatGPT/Claude, chế độ 💬 Hỏi đáp và ✍️ Sửa bài, đính kèm ảnh/PDF/DOCX/TXT.
- **Phần 2 — Google Docs add-on** (`docs-addon/`): sidebar sửa đoạn văn ngay trong Google Docs.

Bối cảnh và quyết định: [CLAUDE.md](CLAUDE.md). Kế hoạch chi tiết: [DESIGN.md](DESIGN.md).

**Chỉ cần điền biến môi trường là chạy, không sửa code.** Chỉ `ANTHROPIC_API_KEY` là bắt buộc.

---

## 1. Web chạy local

Cần Python 3.11+.

```bash
cp .env.example .env                 # Windows PowerShell: Copy-Item .env.example .env
# Mở .env, điền ANTHROPIC_API_KEY=sk-ant-...
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r web/requirements.txt
python web/scripts/check_setup.py    # phải toàn ✅
streamlit run web/app.py             # mở http://localhost:8501
```

Luôn chạy lệnh từ thư mục gốc repo.

## 2. Web deploy

> **Chỉ muốn thử giao diện, chưa có key?** Khai báo `MOCK_LLM = "true"` thay cho `ANTHROPIC_API_KEY`. App chạy đủ các màn hình với câu trả lời mẫu, không tốn tiền. Khi có key thì xóa dòng này.

### Streamlit Community Cloud (khuyên dùng, miễn phí)

1. Push repo lên GitHub (kiểm tra `.env` **không** có trong repo).
2. Vào https://share.streamlit.io → **Create app** → chọn repo, branch `main`, **Main file path:** `web/app.py`.
3. **Advanced settings:** chọn Python 3.11+ và dán vào ô **Secrets** (chỉ cần các biến muốn khác mặc định):
   ```toml
   ANTHROPIC_API_KEY = "sk-ant-..."
   MODEL = "claude-sonnet-5-5"
   ```
4. Deploy. Đổi Secrets thì app tự khởi động lại.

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

Tải lại Google Doc → menu **English Tutor → Kiểm tra cấu hình** (phải ✅) → **Mở gia sư**.

> Ai có quyền Editor tài liệu đều đọc được API key trong trình soạn Apps Script. Chỉ chia sẻ cho người tin cậy, dùng key riêng có spending limit thấp.

---

## Biến môi trường

Thứ tự ưu tiên: biến môi trường thật > file `.env` ở thư mục gốc > `st.secrets` > mặc định. Giá trị sai (không phải số, ≤ 0) thì dùng mặc định và ghi cảnh báo vào log.

| Biến | Bắt buộc | Mặc định | Dùng ở | Ý nghĩa |
|---|---|---|---|---|
| `ANTHROPIC_API_KEY` | Có | — | Web, Add-on | API key Anthropic |
| `MODEL` | Không | `claude-sonnet-5-5` | Web, Add-on | Model dùng cho mọi lời gọi (rẻ hơn: `claude-haiku-5-5`) |
| `EFFORT` | Không | `low` | Web, Add-on | Mức suy luận `low`/`medium`/`high`/`xhigh`/`max`; để trống nếu model không hỗ trợ |
| `APP_TITLE` | Không | `Gia sư tiếng Anh AI (Demo)` | Web | Tiêu đề trang |
| `MAX_INPUT_CHARS` | Không | `3000` | Web, Add-on | Giới hạn độ dài văn bản mỗi lần sửa / mỗi tin nhắn |
| `MAX_CALLS_PER_SESSION` | Không | `40` | Web | Số lượt gọi API mỗi phiên |
| `MAX_TOKENS_CORRECTION` | Không | `4000` | Web, Add-on | `max_tokens` cho tính năng sửa bài |
| `MAX_TOKENS_CHAT` | Không | `1500` | Web, Add-on | `max_tokens` cho chat |
| `MAX_FILES_PER_MESSAGE` | Không | `3` | Web | Số file/ảnh tối đa mỗi tin nhắn |
| `MAX_FILE_MB` | Không | `10` | Web | Dung lượng tối đa mỗi file |
| `MAX_PDF_PAGES` | Không | `10` | Web | Số trang PDF tối đa |
| `MAX_FILE_CHARS` | Không | `10000` | Web | Số ký tự tối đa trích từ một file |
| `IMAGE_MAX_EDGE` | Không | `1568` | Web | Cạnh dài tối đa (px) khi thu nhỏ ảnh |
| `FEEDBACK_FORM_URL` | Không | trống = ẩn | Web | Link Google Form thu phản hồi |
| `LOG_LEVEL` | Không | `INFO` | Web | Mức log |
| `PORT` | Không | `8501` | Docker | Cổng web khi chạy bằng Docker |
| `MOCK_LLM` | Không | `false` | Web | `true` = thử giao diện không cần key, trả lời bằng nội dung mẫu, không gọi API |

> Chỉ dùng API key từ Anthropic Console (`sk-ant-api...`). Token từ `claude setup-token` (`sk-ant-oat...`) là token gói Claude cá nhân, điều khoản không cho dùng trong ứng dụng phục vụ người khác.

## Kiểm thử và đánh giá prompt

```bash
pip install -r web/requirements-dev.txt
pytest web/tests                              # unit test, không cần key; test gọi API thật tự skip nếu thiếu key
python web/scripts/eval_samples.py            # chạy 18 đoạn mẫu × 2 vai trò, ghi web/results/<thời gian>.md
python web/scripts/eval_samples.py --files    # thêm mẫu ảnh/PDF/DOCX trong web/samples/files
python web/scripts/eval_samples.py --model claude-haiku-5-5   # so sánh model khác mà không sửa .env
```

## Kết thúc demo

1. **Anthropic Console → API Keys → revoke key demo** (quan trọng nhất).
2. Streamlit Cloud: xóa Secrets hoặc xóa app. Docker: xóa biến môi trường, dừng service.
3. Local: xóa giá trị trong `.env`.
4. Add-on: xóa `docs-addon/Config.js` rồi `clasp push`; xóa Script Properties nếu đã đặt.
5. Chạy lại `python web/scripts/check_setup.py` để xác nhận key không còn dùng được.

App không ghi file hay lịch sử chat xuống đĩa; tắt app là không còn dữ liệu phía server.
