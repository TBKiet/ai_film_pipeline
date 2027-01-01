---
name: feature-implementation
description: Quy trình triển khai tính năng mới end-to-end trong Phim Trường AI Việt, đảm bảo 0% hardcode chủ đề, đồng bộ DB/API/DAG/Frontend và kiểm thử đầy đủ.
---

# Feature Implementation — Phim Trường AI Việt

## Khi Nào Sử Dụng

- Khi thêm tính năng mới, endpoint REST/WS mới, loại node DAG mới, chế độ hậu kỳ FFmpeg mới hoặc nâng cấp màn hình Web Studio.

## Ngữ Cảnh Bắt Buộc

1. Đọc [PROJECT_RULES.md](../../../PROJECT_RULES.md) và `.agents/memory/current-state.md`.
2. Đọc [docs/ARCHITECTURE.md](../../../docs/ARCHITECTURE.md) và tài liệu `docs/01..08` tương ứng với phân hệ sắp sửa.
3. Đọc [GLOSSARY.md](../../../GLOSSARY.md) để đặt tên biến, bảng DB và nhãn UI tiếng Việt nhất quán.

## Quy Trình Từng Bước

1. **Thiết kế hợp đồng trước khi viết code:**
   - Xác định rõ dữ liệu nào là **data-driven** (phải lưu trong DB/`seeds/`/`brief_schema_json`, tuyệt đối không hardcode).
   - Xác định các file cần đồng bộ:
     - DB thay đổi → `apps/api/db/models.py` + migration mới trong `apps/api/alembic/versions/` (revision ID `< 32` ký tự) + `docs/04-database-and-api-spec.md`.
     - DAG thay đổi → `apps/api/modules/dag_engine/{catalog,validator,runners,executor}.py` + `packages/shared-schemas/dag_graph.schema.json` + `apps/web/src/types/studio.ts` + `StudioNodeCard.tsx`.
     - API thay đổi → Pydantic schemas + `apps/api/routers/<router>.py` + `apps/web/src/lib/api.ts`.
2. **Triển khai tầng Backend (`apps/api/`):**
   - Đặt logic nghiệp vụ vào đúng module trong `apps/api/modules/`; giữ router mỏng.
   - Bảo đảm bảo vệ IP (`is_secret_ip=True` che `r2_key`), `Settings.redact_secrets()` cho lỗi, và ghi `cost_ledger` nếu phát sinh chi phí GPU/LLM.
3. **Triển khai tầng Frontend (`apps/web/`):**
   - 100% nhãn hiển thị tiếng Việt tự nhiên; tuân thủ 2 chế độ (Đạo diễn mặc định ẩn thông số kỹ thuật ComfyUI; Kỹ thuật hiện đầy đủ).
   - Giữ TypeScript strict (`noImplicitAny`), cập nhật Zustand store (`useStudioStore.ts`) nếu có state dùng chung hoặc sự kiện WebSocket mới.
4. **Viết Test & Xác Minh:**
   - Bổ sung unit/e2e test trong `tests/sprint5/` (hoặc thư mục tương ứng) sử dụng `aiosqlite` in-memory + mock GPU/LLM adapter.
   - Chạy `pytest -c apps/api/pyproject.toml -q -m "not integration"`.
   - Chạy `cd apps/web && pnpm typecheck` (và `pnpm build` nếu sửa route/layout).
5. **Cập nhật bộ nhớ & Git:**
   - Nếu là cột mốc quan trọng, cập nhật `.agents/memory/current-state.md` (Rule 06).
   - Kiểm tra `git status`, stage đúng file thay đổi, commit và push (Rule 07).

## Checklist Chất Lượng

- [ ] 0% hardcode chủ đề/nhân vật/giọng đọc trong `apps/api/` và `apps/web/src/`.
- [ ] Không lộ bí mật hay `r2_key` của tài sản `is_secret_ip=True`.
- [ ] Schema Backend, `packages/shared-schemas/`, và Frontend `types/studio.ts` khớp 100%.
- [ ] Toàn bộ `pytest` nhanh và `pnpm typecheck` đều pass.
- [ ] Mọi file output (nếu sinh ra) nằm trong `outputs/` của repo.

## Đầu Ra Mong Đợi

Báo cáo tiếng Việt liệt kê: tính năng đã triển khai, danh sách file đã sửa/tạo, kết quả xác minh lệnh (`pytest`, `pnpm typecheck`/`build`), và commit đã push.
