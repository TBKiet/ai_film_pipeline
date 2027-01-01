---
name: vnfilm-code-review
description: Review mã nguồn chuyên biệt cho dự án Phim Trường AI Việt (AI Film Pipeline), kiểm tra 0% hardcode chủ đề, bảo vệ IP Vault, DAG typed ports/STALE, Vast.ai STOP-only, FFmpeg -14 LUFS và UI tiếng Việt 2 chế độ.
---

# VnFilm Code Review

## Khi Nào Sử Dụng

- Trước khi commit/push một thay đổi mã nguồn đáng kể trên `apps/api/`, `apps/web/`, `packages/` hoặc `workers/`.
- Khi người dùng yêu cầu review PR, branch, commit hoặc kiểm tra sự tuân thủ `PROJECT_RULES.md`.
- Lưu ý: Có thể kết hợp với skill tổng quát `.agents/skills/code-review/SKILL.md` khi cần review 2 trục Standards/Spec bằng sub-agent.

## Ngữ Cảnh Bắt Buộc

1. Đọc [PROJECT_RULES.md](../../../PROJECT_RULES.md) và `.agents/memory/project-context.md` (ADR Log).
2. Lấy diff cần review (`git diff`, `git status -s`) và xác định nhóm module bị chạm tới.

## Quy Trình Từng Bước

1. **Xác định phạm vi diff:** Liệt kê toàn bộ file thay đổi thuộc Backend (`apps/api`), Frontend (`apps/web`), Schemas (`packages/shared-schemas`), Worker (`workers/vast-a100-comfy`) hoặc Seeds (`seeds/`).
2. **Kiểm tra 5 Bất Biến Lõi:**
   - **0% Hardcode Chủ Đề:** Không có tên sự kiện lịch sử, chủ đề, nhân vật, trang phục hoặc tên giọng đọc cố định trong `apps/api/` và `apps/web/src/`.
   - **Bảo vệ IP & Bí mật:** Không trả `r2_key` khi `is_secret_ip=True`, không lưu LoRA mật xuống `/data`, không lộ secret ra log/exception (phải qua `Settings.redact_secrets()`), không commit `.env` hoặc media nặng.
   - **Bản quyền Clean-Room:** Không sao chép code từ Elastic 2.0 / AGPL / GPL; không bật `MMAudio` hoặc `FLUX.1 [dev]` làm mặc định thương mại.
   - **Vast.ai STOP-Only:** Không có lệnh tự động `DESTROY` instance Vast.ai; luôn xóa `/dev/shm/vault_loras` trước khi `STOP`.
   - **Lưu Output:** Mọi output mới ghi vào `outputs/` trong repo, không ghi ra `~/Downloads` hay `~/Desktop`.
3. **Kiểm tra theo lớp kỹ thuật chạm tới:**
   - **DAG (`dag_engine` / `graph/`):** Đúng 5 màu cổng, `data_kind`, chặn cycle, tính `input_hash` đầy đủ, lan truyền `STALE` theo BFS, đồng bộ `catalog.py` ↔ `dag_graph.schema.json` ↔ `studio.ts`.
   - **DB (`db/` / `alembic/`):** Có Alembic migration (revision ID `< 32` ký tự), tương thích `asyncpg`, đồng bộ `docs/04-database-and-api-spec.md`.
   - **FFmpeg (`editor_ffmpeg` / `video_qa`):** Không phá hủy file gốc, `-c copy` có `-avoid_negative_ts make_zero -movflags +faststart`, Master Render đạt `-14 LUFS` & `48000 Hz` stereo.
   - **UI (`apps/web`):** 100% tiếng Việt tự nhiên, ẩn thông số kỹ thuật ComfyUI ở Chế độ Đạo diễn, dùng `<DynamicBriefForm />`.
4. **Kiểm tra xác minh thực tế:** Đảm bảo đã chạy `pytest -c apps/api/pyproject.toml -q -m "not integration"` và `cd apps/web && pnpm typecheck`.

## Checklist Chất Lượng

- [ ] 0 vi phạm bất biến trong `PROJECT_RULES.md`.
- [ ] Không có lỗi logic, rò rỉ tài nguyên, hoặc mất đồng bộ schema Backend ↔ Frontend.
- [ ] Có test bao phủ hành vi mới / regression test cho bug vừa sửa.
- [ ] Mọi phát hiện được phân loại rõ: `Blocker` (phải sửa) vs `Suggestion` (nên cải thiện), kèm đường dẫn file & dòng cụ thể.

## Đầu Ra Mong Đợi

Báo cáo ngắn gọn bằng tiếng Việt gồm:
1. Tóm tắt phạm vi review.
2. Danh sách `Blocker` (kèm file, lý do vi phạm rule/ADR nào, cách sửa đề xuất).
3. Danh sách `Suggestion` (nếu có).
4. Kết luận sẵn sàng commit/push hay cần chỉnh sửa trước.
