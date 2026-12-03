# CLAUDE.md — Project Context

> File này tóm tắt bối cảnh và các quyết định đã chốt. Claude Code tự đọc file `CLAUDE.md` ở thư mục gốc repo mỗi phiên làm việc.
> Kế hoạch triển khai chi tiết nằm trong `DESIGN.md`. Luôn đọc `DESIGN.md` trước khi bắt đầu một bước mới.

## 1. Dự án là gì

Bot chat AI hỗ trợ **giáo viên và học sinh Việt Nam** học tiếng Anh:
- Chỉnh sửa tài liệu, đoạn văn tiếng Anh (ngữ pháp, từ vựng, chính tả, dấu câu, mạch lạc).
- Giải thích lỗi bằng tiếng Việt, kèm ví dụ đúng.
- Gợi ý cách viết hay hơn, phù hợp trình độ (khung CEFR A1–C1).
- Hướng dẫn học tập: bài luyện lại đúng lỗi vừa mắc, mẹo ôn tập.

## 2. Phạm vi: CHỈ LÀ DEMO

- Mục tiêu: chứng minh ý tưởng, cho vài giáo viên và học sinh dùng thử, thu phản hồi.
- **Không làm:** đăng nhập/mật khẩu, tài khoản người dùng, cơ sở dữ liệu, lưu file hay lịch sử chat lâu dài, RAG, theo dõi tiến bộ, dashboard lớp học, app di động, phát hành Marketplace.
- Kết thúc demo: revoke API key và xóa env (xem `DESIGN.md` mục 1.9).
- Ưu tiên: chất lượng prompt > giao diện đẹp > tính năng phụ.

## 3. Các quyết định đã chốt

| Chủ đề | Quyết định | Lý do |
|---|---|---|
| Hình thức demo | Trang web **một khung chat giống ChatGPT / Claude.ai**: sidebar lịch sử chat, ô nhập có đính kèm, nút gạt chế độ 💬 Hỏi đáp / ✍️ Sửa bài; kết quả sửa bài là thẻ trong bong bóng chat | Quen thuộc, chia sẻ bằng link, hiển thị lỗi trực quan |
| Đính kèm | Ảnh (png, jpg, webp), PDF (có text hoặc scan), DOCX, TXT/MD. Ảnh thu nhỏ trước khi gửi; PDF có text chỉ gửi text; ảnh không gửi lại ở các lượt sau | Hỗ trợ ảnh chụp bài viết tay, tiết kiệm token |
| Không chọn | App di động (quá tốn công), CLI (người dùng cuối không dùng được) | — |
| Stack phần 1 | Python + Streamlit. Nhà cung cấp AI chọn bằng `PROVIDER`: **Gemini (mặc định, SDK `google-genai`)** hoặc Anthropic (SDK `anthropic`). Mọi lời gọi đi qua `web/llm_client.py` với một định dạng tin nhắn chung | Nhanh nhất để có web chạy được. Chuyển mặc định sang Gemini ngày 2026-12-01 theo yêu cầu chủ dự án |
| Rủi ro Gemini | Điều khoản Gemini API yêu cầu người dùng từ 18 tuổi, cấm app hướng tới người dưới 18; gói miễn phí cho Google dùng dữ liệu. Chủ dự án đã được báo và chấp nhận. Khi demo với học sinh dưới 18 tuổi, dùng `PROVIDER=anthropic` | Tuân thủ điều khoản nhà cung cấp |
| Chạy ở đâu | Phát triển local, sau đó **deploy lên Streamlit Community Cloud** (dự phòng: Docker trên Render/Railway/HF Spaces) | Cần link để gửi người dùng thử |
| Cấu hình | **Mọi config và token qua biến môi trường**: `.env` ở local, Secrets / Environment Variables khi deploy. Chỉ `ANTHROPIC_API_KEY` bắt buộc, còn lại có mặc định | Điền env là test được ngay, không sửa code |
| API key | Chỉ ở phía server, **không bao giờ** ở frontend hay trong git. Chỉ dùng API key thật (AI Studio / Anthropic Console), không dùng token gói chat cá nhân | Bảo mật, điều khoản |
| Chi phí | Đặt spending limit trên Anthropic Console; giới hạn độ dài input | Phòng link bị lan rộng |
| Truy cập | **Không đăng nhập, không mật khẩu.** Bảo vệ chi phí bằng spending limit + giới hạn lượt/file; sau demo revoke key và xóa env | Demo ngắn, ít token |
| Phần 2 | Tích hợp Google Docs bằng **Google Apps Script (container-bound) + sidebar** | Chrome extension khó đọc/sửa Docs vì Docs render bằng canvas |
| Công cụ phần 2 | `clasp` để code Apps Script trong VSCode | Làm việc local, dùng được Claude Code |
| Tái sử dụng | Prompt viết 1 lần ở phần 1 (`web/prompts/`), script `build_addon.py` sinh `Prompt.js` + `Config.js` từ prompt và `.env` | Một nguồn prompt, một file `.env` cho cả hai phần |
| Chế độ chat | 💬 Hỏi đáp (`chat_system.md`), ✍️ Sửa bài (`correction_system.md`), 🎯 Luyện tập (`lesson_system.md`: Khởi động → Luyện tập từng câu → Tổng kết; gợi ý khi sai, hỏi mở rộng khi đúng, nhắc lại khi quên). Luật của giáo viên trong `web/prompts/rules.md` được ghép vào mọi prompt | Kịch bản hội thoại sư phạm (2026-12-03) |
| Sửa prompt / luật | Lệnh `/update-prompt`, `/rules`, `/help` gõ ngay trong khung chat web (`web/prompt_admin.py`). **Tạm thời ai có link cũng dùng được**; phân quyền giáo viên/học sinh làm cùng tính năng đăng nhập sau. Thay đổi áp dụng ngay cho mọi người; lưu lâu dài bằng commit lên GitHub khi có `GITHUB_TOKEN` + `GITHUB_REPO`. Lệnh Claude Code cùng tên (`.claude/skills/`) cho lập trình viên | Yêu cầu chủ dự án 2026-12-03. Ổ đĩa Streamlit Cloud không lưu lâu dài nên dùng GitHub làm nơi lưu, không cần cơ sở dữ liệu |

## 4. Thứ tự làm việc

Đích cuối: sau khi triển khai xong, chỉ cần điền env là chạy được demo (xem `DESIGN.md` mục 0.1 và Phụ lục C).

1. **Phần 1 — Web demo** (Streamlit): setup → config + LLM client → prompt → `correction.py` → giao diện chat → đính kèm ảnh/file → giới hạn lượt → bộ test → deploy → kết thúc demo.
2. **Phần 2 — Google Docs add-on** (Apps Script): chỉ bắt đầu khi prompt ở phần 1 đã ổn định.

## 5. Quy ước bắt buộc khi viết code

- Mọi tên biến, hàm, file, comment, commit message, config: **tiếng Anh**. Không dùng tiếng Việt không dấu trong code.
- Nội dung hiển thị cho người dùng (UI text, giải thích lỗi): **tiếng Việt có dấu**.
- Prompt hệ thống viết bằng tiếng Anh; yêu cầu model trả lời giải thích bằng tiếng Việt.
- Không hard-code API key, model name hay giới hạn. Mọi cấu hình đọc qua `web/config.py` (`get_settings()`); không file nào khác đọc `os.environ` hay `st.secrets` trực tiếp.
- Thiếu hoặc sai cấu hình phải hiện thông báo tiếng Việt nêu đúng tên biến, không crash, không lộ stack trace.
- Không bao giờ in hay log API key đầy đủ; chỉ dạng che 4 ký tự cuối.
- Thêm biến cấu hình mới thì cập nhật đồng thời: bảng mục C trong `DESIGN.md`, `.env.example`, `config.py`, `README.md`.
- Mỗi bước trong `DESIGN.md` có "Tiêu chí hoàn thành". Chỉ chuyển bước khi đạt.
- Giữ code đơn giản, ít file. Đây là demo, không over-engineer.

## 6. Nguyên tắc sư phạm (đưa vào prompt)

- Bot là công cụ hỗ trợ học, **không làm bài hộ**. Giáo viên là người chấm cuối cùng.
- Chế độ Học sinh có tùy chọn **"Chỉ gợi ý"**: chỉ ra vị trí và loại lỗi + gợi ý, không đưa đáp án.
- Không "sửa sai" câu vốn đúng. Câu đúng nhưng có thể hay hơn thì đưa vào mục gợi ý, không phải mục lỗi.
- Nội dung phù hợp học sinh vị thành niên.

## 7. Nguồn tham khảo

- Gemini API docs: https://aistudio.google.com/docs (models, thinking, api-key, terms)
- Anthropic API docs: https://docs.claude.com/en/api/overview
- Danh sách model hiện hành: https://docs.claude.com/en/docs/about-claude/models
- Streamlit Community Cloud: https://docs.streamlit.io/deploy/streamlit-community-cloud
- Apps Script (Docs): https://developers.google.com/apps-script/guides/docs
- clasp: https://github.com/google/clasp
