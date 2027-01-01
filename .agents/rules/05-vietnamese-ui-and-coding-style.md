---
trigger: model_decision
description: Kích hoạt khi viết mã nguồn Frontend (Next.js, React, TypeScript, Tailwind) hoặc Backend (Python, FastAPI, SQLAlchemy, Pydantic) và thiết kế copywriting giao diện tiếng Việt.
---

# Rule 05 — Quy Chuẩn UI 100% Tiếng Việt & Phong Cách Viết Code

1. **Ngôn Ngữ Giao Diện 100% Tiếng Việt Tự Nhiên:**
   - Mọi nhãn nút bấm, tiêu đề, thông báo lỗi, tooltip và trạng thái đều viết tiếng Việt tự nhiên theo ngôn ngữ làm phim (*Cảnh*, *Gói Phong Cách*, *Ảnh Khung Hình*, *Cổng Duyệt*, *Tạm dừng GPU*).
   - **Tách 2 Chế Độ Hiển Thị:**
     - *Chế độ Đơn giản / Đạo diễn (Mặc định):* Ẩn `CFG`, `Steps`, `Denoise`, `Sampler`, `Seed`, `Prompt EN`. Dùng ngôn ngữ dễ hiểu (*Độ bám ảnh mẫu*, *Nhịp chuyển động*, *Độ đậm chất VN*).
     - *Chế độ Kỹ thuật (Pro):* Mở đầy đủ thông số ComfyUI, Prompt EN biên dịch, Seed, trọng số LoRA và log SSH/FFmpeg.
2. **Frontend (Next.js + React + TypeScript + Tailwind):**
   - Sử dụng TypeScript strict mode (`noImplicitAny`, chia sẻ schema chuẩn từ `packages/shared-schemas/`).
   - Mọi Form nhập liệu theo chủ đề phải dùng component `<DynamicBriefForm schema={theme.brief_schema_json} />` — không viết component riêng cho từng chủ đề.
   - Quản lý trạng thái toàn cục (Node Graph, Editor Segments, GPU Live Telemetry) bằng **Zustand**; cập nhật tiến độ real-time qua WebSocket có cơ chế tự reconnect.
   - Đảm bảo Responsive sạch sẽ và cỡ chữ tối thiểu dễ đọc (`>= 12px`).
3. **Backend (Python 3.11+ + FastAPI + SQLAlchemy Async):**
   - Kiến trúc modular rõ ràng theo `apps/api/modules/` (**11 modules:** `themes_packs`, `dag_engine`, `llm_director`, `script_stage`, `cinematic_editor`, `video_qa`, `lip_sync`, `vast_ssh`, `comfy_client`, `editor_ffmpeg`, `lora_trainer`).
   - Mọi request/response đều kiểm định bằng **Pydantic v2**; mọi thay đổi DB đều đi qua **Alembic migration**.
   - Gọi LLM luôn đi qua interface `LLMProviderAdapter` (mặc định **OpenAI API** theo `ADR-009`, giữ `GeminiRESTAdapter` dự phòng), có retry backoff và ghi log chi phí token vào `cost_ledger` / `episodes.total_llm_cost_usd`.
   - Mọi tiến trình nặng (ComfyUI, FFmpeg render, Train LoRA) chạy bất đồng bộ qua `PersistentJobQueue`, không block event loop của FastAPI.
4. **Kiểm Chứng Trước Khi Xong Task:**
   - Luôn chạy type-check (`tsc --noEmit` / lint), kiểm tra cú pháp/test đơn vị cho các module vừa sửa trước khi báo hoàn thành.
