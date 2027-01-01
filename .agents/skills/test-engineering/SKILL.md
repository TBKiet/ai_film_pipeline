---
name: test-engineering
description: Quy trình viết và bảo trì bộ test tự động cho Phim Trường AI Việt (pytest-asyncio, in-memory SQLite, mock GPU/LLM adapters, FFmpeg synthetic fixtures và zero-hardcode guard tests).
---

# Test Engineering — Phim Trường AI Việt

## Khi Nào Sử Dụng

- Khi cần viết unit test, API E2E test, regression test hoặc kiểm thử bảo vệ bất biến kiến trúc trong `tests/`.

## Ngữ Cảnh Bắt Buộc

1. Đọc [docs/TESTING.md](../../../docs/TESTING.md) để nắm cấu trúc `tests/sprint0` → `tests/sprint5` và lệnh chạy chuẩn.
2. Đọc `apps/api/pyproject.toml` (`asyncio_mode = "auto"`, `markers = ["integration: ..."]`).
3. Xem nhanh các bài test mẫu cùng loại trong `tests/sprint5/` để giữ phong cách nhất quán.

## Quy Trình Từng Bước

1. **Chọn đúng tầng kiểm thử (Seam):**
   - **Logic thuần** (validator DAG, prompt compiler, `audio_timing`, `cinematic_editor`, `video_qa`): gọi trực tiếp hàm/class với input fixture rõ ràng.
   - **API + DB + WebSocket E2E:** khởi tạo `create_app(settings, auto_create_schema=True, llm_adapter=FakeLLM(), gpu_backend=FakeGPU(), work_dir=tmp_path)` với `DATABASE_URL="sqlite+aiosqlite:///:memory:"`.
   - **Media / FFmpeg:** sinh video/audio tổng hợp nhỏ gọn bằng `ffmpeg` trong `tmp_path` rồi kiểm chứng đầu ra bằng `ffprobe` / `analyze_video_temporal_quality`.
   - **Integration gọi model thật (VieNeu-TTS...):** gắn `@pytest.mark.integration` để không làm chậm hoặc làm fail bộ test mặc định.
2. **Bảo vệ các bất biến bắt buộc:**
   - Khi thêm module/file mới có nguy cơ dính chuỗi chủ đề hoặc giọng đọc cố định, đảm bảo test quét 0% hardcode vẫn bao phủ và pass.
   - Khi thêm endpoint trả `style_pack_assets`, viết assertion kiểm tra `r2_key` bị che khi `is_secret_ip=True`.
   - Khi thêm lỗi hoặc retry logic, kiểm tra `Settings.redact_secrets()` không làm lộ credential.
3. **Chạy và xác minh:**
   - Chạy file test mới: `pytest -c apps/api/pyproject.toml -q tests/<path_to_test>.py`.
   - Chạy toàn bộ bộ test nhanh: `pytest -c apps/api/pyproject.toml -q -m "not integration"`.

## Checklist Chất Lượng

- [ ] Test chạy tất định, nhanh (giây, không phút), không gọi mạng ngoài/GPU/API tốn tiền.
- [ ] Không sửa hay phụ thuộc dữ liệu ngoài `tmp_path` hoặc thư mục `seeds/` có sẵn.
- [ ] Assert vào hành vi đầu ra cụ thể (status code, payload, `input_hash`, trạng thái `STALE`, `LUFS`, `av_sync_drift`...), không chỉ assert "không crash".
- [ ] Toàn bộ bộ test hiện có vẫn xanh 100%.

## Đầu Ra Mong Đợi

File test mới/cập nhật trong `tests/` kèm kết quả chạy thực tế `pytest -c apps/api/pyproject.toml -q -m "not integration"`.
