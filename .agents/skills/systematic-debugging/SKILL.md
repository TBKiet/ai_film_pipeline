---
name: systematic-debugging
description: Quy trình gỡ lỗi có hệ thống cho Phim Trường AI Việt (FastAPI, DAG Dataflow Engine, SQLAlchemy/Alembic, Vast.ai SSH/ComfyUI, FFmpeg/Video QA và Next.js WebSocket).
---

# Systematic Debugging — Phim Trường AI Việt

## Khi Nào Sử Dụng

- Khi test `pytest` fail, `pnpm typecheck`/`pnpm build` lỗi, API trả lỗi 4xx/5xx, DAG node kẹt `STALE`/`ERROR`, WebSocket mất sự kiện, FFmpeg xuất sai AV-sync/lệch phụ đề, hoặc ComfyUI trên Vast.ai gặp OOM/SSH drop.

## Ngữ Cảnh Bắt Buộc

1. Đọc [docs/ARCHITECTURE.md](../../../docs/ARCHITECTURE.md) để khoanh vùng đúng module trong 11 backend modules hoặc 7 routes frontend.
2. Đọc [docs/TESTING.md](../../../docs/TESTING.md) để nắm lệnh chạy test nhanh cho đúng vùng lỗi.
3. Không bao giờ in bí mật từ `.env` ra log hoặc phản hồi; luôn redact credentials.

## Quy Trình Từng Bước

1. **Tái hiện lỗi tất định (Reproduce):**
   - Với lỗi Backend/DAG/FFmpeg/QA: viết hoặc chạy 1 lệnh `pytest -c apps/api/pyproject.toml -q tests/... -k <case>` đi thẳng vào lỗi (dùng in-memory `aiosqlite` & mock adapter, không tiêu GPU/API tiền thật).
   - Với lỗi Frontend: chạy `cd apps/web && pnpm typecheck` hoặc tái hiện đúng payload JSON từ `apps/web/src/lib/api.ts`.
2. **Khoanh vùng theo đúng ranh giới tầng:**
   - **Tầng DAG (`apps/api/modules/dag_engine/`):** Kiểm tra `validator.py` (cổng/cycle/`data_kind`), `executor.py` (`input_hash`, `external_context`, `propagate_stale_bfs`, `asyncio.Lock`), `job_queue.py` (`classify_error`, `lease_expires_at`).
   - **Tầng DB (`apps/api/db/`, `alembic/`):** Kiểm tra mismatch `models.py` vs migration, lỗi `asyncpg` multi-statement, hoặc revision ID dài `>= 32` ký tự.
   - **Tầng Media/FFmpeg (`editor_ffmpeg/assembler.py`, `video_qa/`):** Kiểm tra lệnh FFmpeg sinh ra qua `preview-command`, kiểm tra `ffprobe` fps/sample rate (`48000 Hz`)/duration, kiểm tra `black_frames` / `av_sync_drift` / `subtitle_overlaps`.
   - **Tầng Vast.ai & ComfyUI (`vast_ssh/`, `comfy_client/`):** Kiểm tra SSH tunnel `127.0.0.1:8188`, `GET /api/v1/gpu/vram`, đảm bảo không dùng `--highvram`, kiểm tra upload ảnh/video lên `/upload/image` trước khi queue workflow.
   - **Tầng WebSocket (`ws_manager.py`, `apps/web/src/lib/api.ts`):** Kiểm tra `seq`, `last_seq` replay và heartbeat `"ping"`/`"pong"`.
3. **Xác định nguyên nhân gốc (Root Cause):** Đọc code thực tế tại điểm lỗi, chứng minh giả thuyết bằng log/test trước khi sửa.
4. **Sửa tối thiểu & thêm Regression Test:**
   - Vá đúng nguyên nhân gốc, không hack che triệu chứng và không vi phạm 0% hardcode chủ đề.
   - Giữ lại test tái hiện lỗi thành regression test trong `tests/`.
5. **Xác minh toàn diện:**
   - Chạy lại test mục tiêu + toàn bộ `pytest -c apps/api/pyproject.toml -q -m "not integration"`.
   - Nếu chạm Frontend/shared schema: chạy `cd apps/web && pnpm typecheck`.

## Checklist Chất Lượng

- [ ] Có bằng chứng tái hiện lỗi trước khi sửa và bằng chứng pass sau khi sửa.
- [ ] Đã thêm regression test trong `tests/` cho bug Backend.
- [ ] Không để lại code debug thừa, secret lộ ra log, hay file rác ngoài `.scratch/`/`outputs/`.
- [ ] Nếu có tương tác máy Vast.ai, đã xóa `/dev/shm/vault_loras` và chỉ `STOP` (không `DESTROY`).

## Đầu Ra Mong Đợi

Tóm tắt tiếng Việt gồm: (1) Triệu chứng & cách tái hiện, (2) Nguyên nhân gốc (file & dòng), (3) Thay đổi đã sửa, (4) Kết quả chạy test xác minh.
