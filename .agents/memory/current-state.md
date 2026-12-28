# Project Memory — Trạng Thái Hiện Tại (Current State)

> Cập nhật lần cuối: `2026-12-29`
> Trạng thái tổng thể: **HOÀN TẤT V1 + NÂNG CẤP KHÓA NHÂN VẬT `Qwen-Image-Edit-2511` (`CHARACTER_LOCK`) + QA CHẶN THIẾU KEYFRAME + ĐÃ XUẤT BẢN MASTER V4 "ĐÊM MƯA LỀU CHÕNG — KỲ THI TÚ TÀI (THỜI NGUYỄN)" (`1080×1920 @ 16fps`, `20.900s`, `-14.20 LUFS`, `true peak -0.99 dBTP`, phụ đề `~55px` cao >15%, `0` máy Vast.ai chạy, số dư `$4.22`)**

---

## 1. Những Gì Đã Hoàn Thành

### Sprint 0 — Kiểm chứng Chất lượng & Kinh tế trên Vast.ai A100 80GB
- [x] Đồng bộ **11/11 Base Models sạch bản quyền Apache 2.0/MIT (`70.43 GB`)** lên Cloudflare R2 `vnfilm-models-mirror` (cold-start thực tế `175.9s – 225.5s`, egress `$0`).
- [x] Sản xuất thành công tập phim mẫu 20 giây thật (*"Đêm trước giờ nổ súng — Đồi A1 (1954)"*) bằng `Qwen-Image v1` + `Wan 2.2 14B MoE I2V` + `VieNeu-TTS v3 Turbo` (48kHz) + `MMAudio` + FFmpeg (`LOSSLESS` `84 ms` & `MASTER_RENDER` `-14.28 LUFS` `2117 ms`), đẩy lên R2 `vnfilm-studio-vault` (`exports/ep01_doi_a1_1954/`), chứng minh chi phí steady-state **`~$0.0988 / tập` (`< $0.10/tập`)**.
- [x] Đóng gói bộ **55 ảnh tư liệu sạch + Auto-Caption `vn_dbp1954_style`** tại R2 `datasets/vn-dien-bien-phu-1954/v0.1-alpha/dataset_v01.tar.gz` (chờ nạp thêm credit Vast.ai để chạy ~20 phút `ai-toolkit` train `Image LoRA v0.1`).
- [x] Toàn bộ máy thuê Vast.ai đã xóa trắng RAM-Disk và Destroy sạch (**`0` máy chạy, `$0.00/giờ`**).

### Sprint 1 — Backend Lõi, PostgreSQL 16 & DAG Dataflow Engine
- [x] **Monorepo Shared Schemas:** Tạo bộ JSON Schema dùng chung tại `packages/shared-schemas/` (`dag_graph.schema.json`, `dynamic_brief.schema.json`, `edit_segments.schema.json`).
- [x] **PostgreSQL 16 ORM + Alembic Migration + Generic Seeder (0% Hardcode):**
  - 15 bảng SQLAlchemy 2.0 Async (`apps/api/db/models.py`, `session.py`) khớp 100% `docs/04-database-and-api-spec.md`.
  - Alembic migration `0001_initial_schema` (`apps/api/alembic/sql/0001_initial_schema.sql`, `versions/0001_initial_schema.py`) đã kiểm chứng `upgrade -> idempotent seed (hoc-duong-viet-nam & lich-su-thoi-chien) -> downgrade -> upgrade` trực tiếp trên **PostgreSQL 16 thật**.
- [x] **DAG Dataflow Engine (`apps/api/modules/dag_engine/`):**
  - Đủ **5 cổng màu định kiểu** (`text`, `style`, `image`, `video`, `audio`), **9 khối sáng tạo chuẩn** (`script`, `stylepack`, `ref_image`, `prompt_card`, `ai_director`, `gen_keyframe`, `gen_video`, `gen_audio`, `post_export`), hỗ trợ rẽ nhánh Fan-In nhiều dây Video vào `post_export.in_vid`.
  - Kiểm định chống sai màu cổng / chống cycle / báo lỗi tiếng Việt khi thiếu cổng bắt buộc.
  - **Lazy Upstream** đệ quy, **cache SHA-256 `input_hash`** (`0đ GPU` khi trùng cache), **lan truyền `STALE` theo BFS** khi sửa config/dây nối, và **gom pha GPU `P0_LLM → P1_IMAGE → P2_VIDEO → P3_AUDIO → P4_FFMPEG`** khi chạy `run-all`.
- [x] **Vast.ai SSH Orchestrator (`apps/api/modules/vast_ssh/orchestrator.py`):**
  - `AsyncSSHRemoteExecutor` (Local Port Forwarding `127.0.0.1:<port> -> 127.0.0.1:8188`), giải mã AES-256-GCM LoRA trong RAM máy điều khiển stream thẳng vào `/dev/shm/vault_loras`, kiểm trần `Daily Budget Cap`, và **Auto-Idle Stop** bắt buộc xóa trắng RAM-Disk trước khi `STOP`/`DESTROY`.
- [x] **FastAPI REST `/api/v1` + WebSocket (`apps/api/main.py`, `ws_manager.py`, `apps/api/routers/`):**
  - Đủ 4 nhóm router: `themes_packs` (bảo vệ IP che `r2_key` khi `is_secret_ip=True`), `episodes_dag` + Cổng Duyệt 1–2, `gpu_vast`, `editor` (LosslessCut init, preview-command, Snapshot-to-Ref, export Lossless/Master) và `WS /ws/episodes/{episode_id}`.
- [x] **Kiểm thử tự động:** **24/24 `pytest` XANH** (`tests/sprint0` + `tests/sprint1`, bao gồm bài kiểm tra 0% hardcode chủ đề trên toàn bộ mã nguồn `apps/api/`).

---

### Sprint 2 — Giao Diện Web Studio 100% Tiếng Việt (`apps/web`)
- [x] **Khởi tạo Next.js 15 (App Router) + React 19 + TypeScript (strict) + Tailwind CSS v4 + Zustand + `@xyflow/react` + `lucide-react`** tại `apps/web/` (font `Be Vietnam Pro`, `Merriweather`, `JetBrains Mono`; giao diện *Cinematic Darkroom* nền `#0b0d10` nhấn vàng ấm tungsten `#e5a04b`).
- [x] **API Client, WebSocket Auto-Reconnect & Store (`src/lib/api.ts`, `src/store/useStudioStore.ts`, `src/types/studio.ts`):** Kết nối đủ REST `/api/v1`, tự kết nối lại `WS /ws/episodes/{id}` theo exponential backoff kèm heartbeat `"ping"` 25s, công tắc **Chế độ Đạo diễn / Chế độ Kỹ thuật**.
- [x] **StudioShell & Trạm Điều Khiển Vast.ai A100 SSH (`src/components/layout/StudioShell.tsx`, `src/components/gpu/GpuControlBar.tsx`):** Thanh 5 tab cố định, chọn tập phim, trạng thái WebSocket, modal tìm/thuê offer A100 80GB đạt chuẩn Rule 03, nút Bật / Tạm dừng (xóa RAM-Disk) / Hủy máy.
- [x] **Tab 1 — Bảng Luồng Node Graph (`/graph`, `src/components/graph/`):** `@xyflow/react` đủ 5 màu cổng định kiểu (`text`, `style`, `image`, `video`, `audio`), kho 9 khối sáng tạo, hiệu ứng dây chạy `.wire-running`, nút `▶ Chạy` trên từng khối, **Inspector 3 tầng** (*Input Đang Nhận → Cấu Hình → Output Sinh Ra*), và **Trợ lý Đạo diễn AI** (`DirectorChatDrawer`).
- [x] **Tab 2 — Kịch Bản & Form Động (`/brief`, `src/components/brief/DynamicBriefForm.tsx`):** Tự sinh form từ `themes.brief_schema_json` (**0% hardcode chủ đề** — đã quét tự động 18 file trong `apps/web/src/`), bộ đếm nhịp lời dẫn 15–20s.
- [x] **Tab 3 — Cổng Duyệt 1 & 2 (`/review`), Tab 4 — Phòng Cắt Dựng (`/editor`) & Tab 5 — Phòng Lab (`/lab`):** Kết nối trực tiếp tới `PATCH /shots/{id}/approve-*`, `POST /editor/init|preview-command|export`, và `GET /versions/{ver_id}/ontologies`.
- [x] **Kiểm chứng Sprint 2:** `pnpm typecheck` (0 lỗi), `pnpm build` (9/9 routes prerendered), kiểm tra tự động `0% hardcode chủ đề` trên `apps/web/src/`, `24/24 pytest` XANH, và live smoke check `uvicorn` + `next start` trả về HTTP 200 cho cả 5 route.

---

### Sprint 3 — Phòng Cắt Dựng Kiểu LosslessCut Đầy Đủ (Tab 4)
- [x] **Backend `editor_ffmpeg` (`apps/api/modules/editor_ffmpeg/assembler.py`):** Bổ sung `extract_waveform_peaks` (mono PCM 8kHz chuẩn hóa `[0..1]`), `export_smart_cut` (`SMART_CUT` cắt chính xác từng frame), và đổi tỷ lệ nền mờ thông minh (`9:16 ↔ 16:9 ↔ 1:1` dùng `split + scale + crop + boxblur`) trong `export_master`.
- [x] **Router `/api/v1/episodes/{id}/editor/*` (`apps/api/routers/editor.py`):** Lưu/trả `waveform_peaks_json` + stream `subtitle`, tôn trọng cờ bật/tắt `streams_json`, hỗ trợ xuất đủ 3 chế độ (`LOSSLESS`, `SMART_CUT`, `MASTER_RENDER`), và bổ sung `GET /editor/media` phát trực tiếp MP4 preview cho trình duyệt.
- [x] **Frontend 4 vùng LosslessCut (`apps/web/src/components/editor/` & `/editor/page.tsx`):**
  - `SafeZonePreview`: trình phát `<video>` thật, phụ đề VN trực tiếp theo playhead, **Lưới An Toàn TikTok 9:16**, thanh điều khiển `-0.2s / Phát / +0.2s / Vào (I) / Ra (O) / Tách / Chụp làm Ref`.
  - `LosslessTimeline`: Timeline **Zoom `1.0x – 4.0x`**, dấu kim cương **`◆` I-Frame**, nút **Hít I-Frame**, thanh phân đoạn Giữ/Bỏ (sọc chéo), biểu đồ sóng âm **Audio Waveform Peaks**, thanh playhead đỏ.
  - `StreamsAndExportPanel`: bật/tắt độc lập từng luồng (`Video`, `VO`, `SFX`, `BGM`, `.SRT`), sửa trực tiếp phụ đề đoạn đang chọn, chỉnh **LUT 35mm / Hạt phim / Safe Zone `MarginV`**, hộp **Lệnh FFmpeg Trực Tiếp**.
  - Phím tắt chuẩn LosslessCut (`Space`, `I`, `O`, `←`/`→` bước `0.1s` hoặc `0.04s` với `Shift`), đổi thứ tự `↑`/`↓` không phá hủy.
- [x] **Kiểm chứng Sprint 3:** **26/26 `pytest`** XANH (gồm `tests/sprint3/test_01_losslesscut_waveform_smartcut_and_api.py`), **0% hardcode chủ đề** trên **66 tệp** (`apps/api` + `apps/web/src`), `pnpm typecheck` & `pnpm build` sạch.

---

### Sprint 4 — Phòng Lab Tinh Chỉnh & Huấn Luyện LoRA 1-Click (Tab 5 `/lab`)
- [x] **Mở rộng Backend API (`apps/api/routers/themes_packs.py`):**
  - Bổ sung `DELETE /versions/{ver_id}/ontologies/{ontology_id}`, `GET /tuning/evaluations` (lọc theo `episode_id` & `dataset_only`, kèm tổng hợp điểm trung bình & số ứng viên Dataset), `GET/POST /tuning/lora-jobs` & `GET /tuning/lora-jobs/{job_id}` (dùng `build_aitoolkit_config(..., output_folder_remote="/dev/shm/vault_loras")` và tự tạo `StylePackAsset` `is_secret_ip=True` bị che `r2_key` khi trả về).
- [x] **Frontend Phòng Lab 3 tab con (`apps/web/src/components/lab/` & `/lab/page.tsx`):**
  - `OntologyEditorPanel`: thêm mới, bật/tắt `is_active`, xóa mục Từ điển Văn hóa VN → EN + luật cấm.
  - `EvaluationPanel`: chấm sao `1–5`, chọn thẻ lỗi nhanh, tick **Đưa vào Dataset LoRA**, thống kê điểm trung bình & số lượng ứng viên.
  - `LoraTrainingPanel`: cấu hình `IMAGE_LORA` (`ai-toolkit`) / `VIDEO_LORA` (`musubi-tuner`), tạo job hàng đợi A100 hoặc chạy thử mô phỏng 0đ GPU kèm **biểu đồ SVG Loss Curve**.
  - Nút **Chốt Bản Chuẩn (`GOLDEN`)** gọi `POST /style-packs/{id}/versions/{ver_id}/promote`.
- [x] **Kiểm chứng Sprint 4:** **27/27 `pytest`** XANH (`tests/sprint0` → `tests/sprint4`), **0% hardcode chủ đề** trên **69 tệp** (`apps/api` + `apps/web/src`), `pnpm typecheck` & `pnpm build` sạch.

---

### Sprint 5 — Sản Xuất Hàng Loạt (Batch Factory) & Mở Rộng Đa Chủ Đề 0% Hardcode
- [x] **Backend Batch Factory (`apps/api/routers/episodes_dag.py`):**
  - `POST /api/v1/series/{series_id}/episodes/batch-create` (`1..20` tập/lô, kiểm định `dynamic_brief_values` theo `brief_schema_json` từng tập, tùy chọn `require_golden`).
  - `POST /api/v1/episodes/batch-run` (`KEYFRAME_ONLY` hoặc `FULL_PIPELINE`, tự kích hoạt **Auto-Idle Stop** xóa RAM-Disk & dừng GPU sau khi chạy xong lô, trả chi phí trung bình mỗi tập).
- [x] **Frontend Tab 6 (`/batch`) & Trình Tạo Chủ Đề Động (`apps/web/src/components/batch/ThemePackCreatorModal.tsx`):**
  - Tạo **Chủ đề (`Theme`) + `brief_schema_json` + Gói Phong Cách (`Style Pack`) + Phiên bản đầu** trực tiếp từ Web UI (không sửa 1 dòng code hay SQL).
  - Giao diện tạo lô 10–20 tập, nút *"Điền nhanh 10 tập mẫu"*, chạy gom pha Keyframe Cổng 1 hoặc chạy đêm `FULL_PIPELINE` + tự Stop GPU.
- [x] **Kiểm chứng Sprint 5:** **28/28 `pytest`** XANH (`tests/sprint0` → `tests/sprint5`, bao gồm kiểm chứng tạo Theme #3 mới hoàn toàn + chạy lô 10 tập liên tiếp), **0% hardcode chủ đề** trên **71 tệp** mã nguồn (`apps/api` + `apps/web/src`), `pnpm typecheck` & `pnpm build` sạch (10/10 routes).

### Bản Vá Toàn Diện DAG Dataflow Engine (`2026-12-28`)
- [x] **Truyền dữ liệu thật qua mọi dây nối & cảnh báo trung thực:** Nạp thật LoRA (`ramDiskFilename` bảo vệ IP, `lora_strength`), ảnh Ref (`in_ref`), prompt chuyển động (`gen_video.in_prompt` + nhánh live ComfyUI `wan22_a14b_i2v_api.json`), và giọng đọc từ dây `in_style` trên `gen_audio`; chế độ `REAL_STUDIO_HYBRID` gắn cờ `is_sample_media=True` & `warning_vi` rõ ràng. Xóa hardcode `base_seed: 19540313` (đổi sang `420000`, thêm vào bài test chống hardcode) và bỏ giọng mặc định cứng `"Thiện Minh"`.
- [x] **`input_hash` trung thực & phá vòng lặp ẩn qua DB:** Đưa `external_context` (`dynamic_brief_values`, seeded shots `source_node_id IS NULL`, `PromptOntology` đang bật, `Theme.default_guardrails_json`, `approved_keyframes`) vào SHA-256 `input_hash`; `script` chỉ đọc seeded shots (`source_node_id IS NULL`); `ai_director` lưu đầy đủ `scene_desc_vi` vào bảng `Shot`.
- [x] **AI Phân Cảnh chia cảnh thật theo `shot_count`:** Thêm `split_script_into_shots` tất định + hỗ trợ chia cảnh qua LLM (`_split_script_with_llm`) khi tập mới chưa có seeded shots.
- [x] **Cache theo từng cảnh, nối ngược Cổng Duyệt & Fan-In đồng đều:** Cache SHA-256 cấp cảnh (`shotHash`) trong `gen_keyframe`/`gen_video` kèm `PartialNodeExecutionError` giữ cảnh đã xong; `PATCH /shots/{id}/approve-*` khi đổi `selected_render_id` tự đánh dấu `STALE` cho nhánh con + WS broadcast và `gen_video` dùng đúng render đã duyệt; tăng `ShotRender.version_no` thực tế; mở rộng Fan-In (`allow_multiple=True`) cho `gen_audio.in_vid` và `post_export.in_aud`; thêm `data_kind`/`accepted_data_kinds` ở cả Backend và Frontend (`graph/page.tsx`) để chặn nối thô `script.out_script → gen_keyframe.in_prompt`.
- [x] **Vận hành bền bỉ & gom pha lô thực sự:** Khóa `asyncio.Lock` theo từng tập; `run-all` cô lập lỗi theo nhánh độc lập (không chặn nhánh không liên quan); `propagate_stale_bfs` giữ nguyên `ERROR`/`error_vi`; `episode.status` chỉ tiến đơn điệu trên nhánh nối tới `post_export`; `batch-run` gom pha thật ở cấp lô (`P0_LLM → P1_IMAGE → P2_VIDEO → P3_AUDIO → P4_FFMPEG`) và tìm động khối `gen_keyframe` theo `type` (bỏ hardcode `"node_gen_kf"`).
- [x] **Kiểm chứng sau vá:** **35/35 `pytest`** XANH (gồm `tests/sprint5/test_03_dag_audit_fixes.py`), `pnpm typecheck` & `pnpm build` sạch (10/10 routes).

### Bản Vá LIVE ComfyUI A100 & Trải Nghiệm Node Graph (`2026-12-28`)
- [x] **Upload remote cho ComfyUI (`apps/api/modules/comfy_client/client.py`):** Bổ sung `upload_image()` và `upload_video()` lên `/upload/image` (`type=input`) trước khi queue `wan22_a14b_i2v_api.json` / `mmaudio_sfx_api.json` / ảnh Ref của `qwen_image_keyframe_api.json`.
- [x] **Workflow JSON đầy đủ & bypass an toàn:** `qwen_image_keyframe_api.json` nhận `__STEPS__`, `__DENOISE__` và node tùy chọn ảnh Ref (`LoadImage` + `VAEEncode` tự bypass sạch khi rỗng); `wan22_a14b_i2v_api.json` thêm node tùy chọn `VIDEO_LORA` (high/low noise tự bypass khi rỗng) và `__FPS__`; `workflow_loader.py` hỗ trợ `_meta.defaults` & `_wire_or_bypass_optional_ref_image`.
- [x] **Nhánh LIVE ComfyUI cho `gen_audio`:** `LiveStudioGPUBackend.generate_audio` gọi trực tiếp `vieneu_tts_v3_api.json` + `mmaudio_sfx_api.json` khi cổng SSH Tunnel ComfyUI đang mở.
- [x] **Cổng Duyệt 1 an toàn theo nhánh (Mẫu 2):** `_sync_domain_records`, `_compute_external_context` và `_run_gen_video` đối chiếu theo `(source_node_id, shot_index)` để 2 nhánh song song cùng `shot_index=1` không ghi đè ảnh duyệt của nhau.
- [x] **Gate Pause & Media Preview trực quan trên Graph:** Thêm `stop_after_phase` vào `run-all` + nút **"Chạy tới Cổng 1"**; thêm `GET /episodes/{id}/nodes/{node_id}/media`; hiển thị lưới ảnh Keyframe, `<video>`, `<audio>` và cảnh báo dữ liệu mẫu ngay trên `StudioNodeCard.tsx` và `NodeInspectorPanel.tsx`; thêm form Chế độ Đạo diễn cho `ref_image`, `ai_director.shot_count`, `gen_keyframe`, `gen_video` và bỏ fallback cứng `"Thiện Minh"`; bổ sung chặn `allow_multiple` và chu trình (cycle) trực tiếp trong `isValidConnection` ở `graph/page.tsx`.
- [x] **Kiểm chứng:** **38/38 `pytest`** XANH (gồm `tests/sprint5/test_04_live_comfy_and_graph_ux.py`), `pnpm typecheck` & `pnpm build` sạch (10/10 routes).

### Xử Lý 3 Edge-Case & Kho Tài Nguyên Tập Trung (`/assets`, `2026-12-28`)
- [x] **Tải ảnh Ref từ R2 trước khi upload ComfyUI:** Thêm `R2StorageClient.download_file()` (`r2_storage.py`); `LiveStudioGPUBackend.generate_keyframes` tự tải `ref_r2` từ R2 vault về đĩa tạm trước khi `comfy.upload_image(...)`.
- [x] **MMAudio live theo từng clip:** `LiveStudioGPUBackend.generate_audio` gọi `mmaudio_sfx_api.json` cho từng clip video local với đúng thời lượng riêng rồi ghép lại bằng `_assemble_per_slot_audio_ffmpeg`.
- [x] **Chọn xem nhiều clip trong Inspector `gen_video`:** Thêm bộ nút `Cảnh 1..N` trong `NodeInspectorPanel.tsx` khi `clip_count > 1`.
- [x] **Tab `7. Kho Tài Nguyên` (`/assets`):** Backend bổ sung `GET /episodes/{id}/assets`, `POST /episodes/{id}/assets/upload` (hỗ trợ tự gắn vào khối `ref_image` + lan truyền `STALE`), `GET/DELETE /episodes/{id}/assets/files/{category}/{filename}` và giữ nguyên che `r2_key` với `is_secret_ip=True`. Frontend thêm trang `/assets` quản lý tập trung kịch bản, phụ đề `.SRT`, ảnh Ref, audio (VO/SFX/upload), ảnh Keyframe, video clip/xuất phim và tài sản Style Pack (xem trước inline, tải lên, lọc, tìm kiếm, chép key, tải về, xóa).
- [x] **Kiểm chứng:** **40/40 `pytest`** XANH (gồm `tests/sprint5/test_05_r2_ref_mmaudio_and_assets_hub.py`), `pnpm typecheck` & `pnpm build` sạch (**11/11 routes**).

### Nâng Cấp UI Toàn Diện 5 Hạng Mục (`2026-12-28`)
- [x] **Thẻ Node mới (`StudioNodeCard.tsx`):** Rộng `340–380px`, cỡ chữ `13–14px`, tag vai trò rõ màu (`Tự nhập` / `AI · LLM` / `Chạy GPU` / `FFmpeg · CPU`), mô tả 1 dòng, 2 cột `ĐẦU VÀO ↔ ĐẦU RA` rõ ràng với chấm cổng `14px` + trạng thái (`Đã nối / Cần nối * / Tùy chọn`), hiển thị nội dung thật ngay trên thẻ (`script`, `stylepack`, `ref_image`, thumbnail/video/audio).
- [x] **Inspector `420px` có thu gọn (`NodeInspectorPanel.tsx`):** Ô nhập thoáng `13–14px`, `ref_image` hỗ trợ tải ảnh từ máy / chọn từ Kho Tài Nguyên + lưới preview có nút xóa; `script` có bộ đếm từ 15–20s + nút mở rộng khung soạn thảo; `stylepack` có tóm tắt chủ đề/bản chuẩn + liên kết nhanh sang `/lab`.
- [x] **Thanh Tab 2 nhóm & luồng chuẩn (`StudioShell.tsx`, `brief/page.tsx`, `lab/page.tsx`):** Nhóm 1 (*Sản xuất 1 tập*): `1. Kịch Bản` → `2. Bảng Luồng` → `3. Cổng Duyệt` → `4. Cắt Dựng & Xuất` | Nhóm 2 (*Quản trị & mở rộng*): `5. Phong Cách & Lab` (đã tích hợp `+ Tạo Chủ đề / Gói Phong Cách mới`) → `6. Kho Tài Nguyên` → `7. Sản Xuất Lô`. Bổ sung `PATCH /api/v1/episodes/{id}` đồng bộ ngược kịch bản/gói phong cách vào đồ thị và cho `/brief` mặc định sửa tập đang mở kèm nút `+ Tạo tập mới`.
- [x] **Bộ chọn tập Popover (`EpisodeSwitcher.tsx`):** Thay `<select>` cũ bằng nút thẻ Tập + chấm màu trạng thái, popover tìm kiếm nhanh, gom nhóm theo Chủ đề/Bộ phim, badge trạng thái và nút `+ Tạo tập phim mới` ghim đáy.
- [x] **Kiểm chứng:** **40/40 `pytest`** XANH (gồm test `PATCH /episodes/{id}` đồng bộ `node_script`), `pnpm typecheck` & `pnpm build` sạch (**11/11 routes**).

### Đợt 1 — Vá Bản Quyền MMAudio, Audio-First, Vòng Đời LoRA & `cost_ledger` (`2026-12-28`)
- [x] **Bản quyền MMAudio & SFX sạch thương mại:** Tách rõ `code_license: "MIT"` vs `weights_license: "CC-BY-NC-4.0"` (`commercial_allowed: false`) trong `models_manifest.json`, `mmaudio_sfx_api.json` và `docs/01-market-research-and-models.md`. `LiveStudioGPUBackend.generate_audio` mặc định chạy `COMMERCIAL_SAFE` (`SFX_AMBIENCE` từ Style Pack hoặc FFmpeg soft ambient bed); chỉ gọi `mmaudio_sfx_api.json` khi bật rõ `sfx_mode="MMAUDIO_NONCOMMERCIAL"`.
- [x] **Kiến trúc Audio-First & biên tập lời dẫn Pilot #1:** Thêm `apps/api/modules/dag_engine/audio_timing.py` (`snap_wan_frame_count` dạng `4k+1`, `estimate_vietnamese_narration_duration_sec`, `compute_audio_first_shot_timings`). Thêm cổng tùy chọn `gen_video.in_aud`, cảnh báo tràn lời dẫn trong `ai_director`, và tự lấy `perShotRecommendedFrames` từ dây `in_aud` (hoặc `audio_first_auto_fit`). Rút gọn lời dẫn Pilot #1 từ **56 từ → 42 từ** (0 cảnh tràn clip 5s).
- [x] **Vòng đời LoRA & Sổ chi phí thực (`cost_ledger`):** Migration Alembic `0002_wave1_cost_ledger_and_lora_status` (+ SQL DDL) thêm cột `style_pack_assets.lifecycle_status` (`planned`/`training`/`trained`/`validated`) và bảng `cost_ledger` (`GPU_ACTIVE`, `GPU_IDLE`, `GPU_STARTUP`, `GPU_RETRY`, `LLM_API`, `STORAGE_R2`, `POST_CPU`). `stylepack` chỉ nạp LoRA đã `trained`/`validated`; chặn đánh dấu `validated` cho checkpoint mô phỏng; ghi chi phí tự động trong `DAGDataflowExecutor` và `VastGPUOrchestrator.stop_instance_safely`; bổ sung `PATCH /assets/{asset_id}/lifecycle` và `GET/POST /costs/summary|entries`.
- [x] **UI Lab & Batch:** Hiển thị trạng thái vòng đời LoRA thực tế + nút xác nhận kiểm chứng trên `LoraTrainingPanel.tsx` / `/lab`; hiển thị 4 thẻ **Sổ Chi Phí Thực** (*Biên / Phát sinh Idle-Startup-Retry / Tổng thực chi / Chi phí mỗi tập thành công*) trên `/batch`.
- [x] **Kiểm chứng:** **45/45 `pytest`** XANH (gồm `tests/sprint5/test_06_wave1_license_audio_first_lora_cost_ledger.py`), `pnpm typecheck` & `pnpm build` sạch (**11/11 routes**).

### Đợt 2 — Chất Lượng Điện Ảnh & Kiểm Soát Thực (`2026-12-28`)
- [x] **Continuity Bible & Hook 3s:** Tạo `apps/api/modules/llm_director/continuity.py` (`ContinuityBible`, `ShotTransitionPlan`, `build_continuity_bible`), tích hợp vào `DataDrivenPromptCompiler` và `DAGNodeRunners._run_ai_director` (bơm ánh sáng/mô-típ/gợi ý chuyển cảnh vào prompt từng cảnh và cảnh báo Hook chậm 3 giây đầu).
- [x] **Structured AI QA 6 trục:** Tạo `apps/api/modules/llm_director/structured_qa.py` (`VISUAL`, `CULTURAL`, `TEMPORAL`, `MOTION`, `AUDIO`, `TECHNICAL` kèm `severity`, `confidence`, `suggested_action`), thêm `POST /api/v1/episodes/{episode_id}/qa/run` (lưu `ai_vision_qa_json` trên `ShotRender`) và UI báo cáo trên `/review`.
- [x] **Sửa cơ chế Ref Image & Wan 2.2 `cfg > 1.0`:** Thêm `extract_ref_color_lighting_descriptor` (`STYLE_COLOR_ANCHOR` tránh ép bố cục img2img trên nhiều góc máy), workflow Apache-2.0 `qwen_image_edit_ref_api.json` (`ReferenceLatent`), nâng cấp `wan22_a14b_i2v_api.json` hỗ trợ preset `QUALITY_NEGATIVE_GUARD` (`steps=8`, `high_noise_cfg=3.5`, tự bypass LightX2V), và thêm script `scripts/ab_test_ref_and_wan_cfg.py` (`--dry-run` / live).
- [x] **Hậu kỳ điện ảnh FFmpeg & UI `/editor`:** Mở rộng `export_master` hỗ trợ `j_cut_sec`, `dip_to_black_sec`, `ambient_audio_path` xuyên suốt, `upscale_mode="LANCZOS_1080P"` (`1080×1920` / `1920×1080` + `unsharp`), và `target_fps=32` (`minterpolate`); nối qua `editor.py` và thêm mục **Hậu Kỳ Điện Ảnh** trên `StreamsAndExportPanel.tsx`.
- [x] **Kiểm chứng:** **50/50 `pytest`** XANH (gồm `tests/sprint5/test_07_wave2_continuity_qa_ref_cfg_and_post.py`), `pnpm typecheck` & `pnpm build` sạch (**11/11 routes**).

### Đợt 3 — Độ Tin Cậy Sản Xuất & Benchmark 20 Tập (`2026-12-28`)
- [x] **Persistent Job Queue & Crash Recovery:** Migration Alembic `0003_wave3_job_reliability` (+ SQL DDL) bổ sung `idempotency_key`, `worker_id`, `lease_expires_at`, `heartbeat_at`, `max_retries`, `error_category`, `dead_letter_reason` cho `render_jobs`. Tạo `apps/api/modules/dag_engine/job_queue.py` (`classify_error`, `PersistentJobQueue`) và router `apps/api/routers/jobs.py` (`GET /api/v1/jobs`, `POST /api/v1/jobs/recover`, `POST /api/v1/jobs/{id}/requeue`), tích hợp vào `DAGDataflowExecutor`.
- [x] **WebSocket Sequence Number & Replay:** `EpisodeWebSocketHub` (`ws_manager.py`) gắn `seq` tăng dần + `ts` với ring-buffer 500 event/tập; `WS /ws/episodes/{id}?last_seq=<n>` tự replay sự kiện bị lỡ (`replayed: true`); client `createEpisodeWebSocket` (`api.ts`) tự theo dõi `lastSeq` và truyền khi reconnect.
- [x] **GPU VRAM Telemetry & Auto OOM Recovery:** Mở rộng `ComfyHeadlessClient` (`get_vram_stats`, `free_memory`, kiểm tra status error trong `wait_for_outputs`), tạo `apps/api/modules/vast_ssh/gpu_memory.py` (`GPUMemoryManager`), thêm endpoints `GET /api/v1/gpu/vram` & `POST /api/v1/gpu/vram/free`, và tích hợp tự giải phóng VRAM + thử lại 1 lần khi gặp OOM trong `LiveStudioGPUBackend`.
- [x] **UI Observability & Benchmark 20 tập:** Thêm thanh **Hàng Đợi Job & Khôi phục Job treo (Crash Recovery)** trên `/batch`; tạo `scripts/benchmark_production_20ep.py` kiểm chứng chạy 20 tập không mất job, partial shot reuse, STALE isolation, crash recovery và OOM recovery.
- [x] **Kiểm chứng:** **54/54 `pytest`** XANH (gồm `tests/sprint5/test_08_wave3_reliability_ws_vram_and_20ep.py` & benchmark 20 tập), `pnpm typecheck` & `pnpm build` sạch (**11/11 routes**).

### Chuẩn Bị Workspace Chủ Đề "Thi Tú Tài — Khoa Cử Đại Việt (9:16)" (`2026-12-28`)
- [x] **Migrate PostgreSQL 16 local lên `head`:** Vá lỗi `asyncpg` multi-statement và rút ngắn revision ID `0002_wave1_cost_lora` (< 32 ký tự `alembic_version.version_num`); chạy `alembic upgrade head` thành công lên **`0003_wave3_job_reliability (head)`**.
- [x] **Bộ seed chuẩn Data-Driven (`seeds/demo_other_themes/khoa_cu_dai_viet/`):** Bổ sung `theme.json`, `style_pack.json` (`dai-viet-thi-huong-tu-tai`, `v2.0-audio-first-9x16`, trigger `vn_khoacu_tutai_style`), `ontologies.json` (14 mục + guardrails cấm lai Thanh/anime/hiện đại), `assets/dai_viet_35mm_warm.cube` (3D LUT 17³) và `episode_01_thi_tu_tai_9x16_20s.json` (**40 từ lời dẫn**, Hook 3s cận cảnh, 0 tràn lời).
- [x] **Script khởi tạo & kiểm chứng QA P0:** `scripts/prepare_thi_tu_tai_workspace.py` đã nạp sẵn tập `6e45bc26-35dd-47f5-ae26-20b0213a0db3` (*"Đêm Mưa Lều Chõng — Kỳ Thi Tú Tài (Đại Việt)"*) với 4 ảnh Ref tư liệu Wikimedia, dây **Audio-First**, `STYLE_COLOR_ANCHOR`, `QUALITY_NEGATIVE_GUARD` (`steps=8, high_noise_cfg=3.5`), `COMMERCIAL_SAFE` SFX, placeholder `IMAGE_LORA` trạng thái `planned`, Continuity Bible (`central_motif_vi: "lều chõng tre"`), và `EditProject` hậu kỳ `1080p/32fps/J-cut 0.35s`. Đã tạo tài liệu `docs/08-pilot-thi-tu-tai-dai-viet.md`.

### Sản Xuất Thực Tế Tập #1 "Đêm Mưa Lều Chõng — Kỳ Thi Tú Tài (Đại Việt)" (9:16 Full-Color, `2026-12-28`)
- [x] **Khóa chống đen trắng/sepia:** Cập nhật `extract_ref_color_lighting_descriptor` (`apps/api/modules/dag_engine/live_gpu_backend.py`: `sat < 0.08` → trả mô tả colorization 35mm sống động), bổ sung guardrail `cam_den_trang_sepia` vào seed `khoa_cu_dai_viet`, biên tập kịch bản 4 cảnh **43 từ** nhấn mạnh **quy mô & độ khó** (hạn chế cận mặt).
- [x] **Audio-First TTS (`$0` GPU):** Sinh 4 tệp WAV 48kHz stereo bằng **`VieNeu-TTS v3 Turbo` (Apache 2.0, giọng kể chuyện `Thiện Minh — Nam · Bắc`)**: `vo_01`–`vo_04` (`2.48s`–`2.64s`/cảnh → `73 frames`/cảnh, tổng `18.248s`).
- [x] **4 Keyframes Full-Color `720×1280` (`Qwen-Image v1`, Apache 2.0, T2I trực tiếp):** Sinh trên Vast.ai **A100 SXM4 80GB** (`19.3s`/ảnh warm, `~$0.0057`/ảnh). Đã kiểm tra trực quan và tinh chỉnh Cảnh 3 (sạch `nón lá`) + Cảnh 4 (đúng `mũ cánh chuồn` thanh ngang phẳng, hết cánh chim, biển đông sĩ tử sau 2 tân khoa áo viên lĩnh đỏ thẫm).
- [x] **4 Clips `Wan 2.2 14B MoE I2V` (`480×832 @ 16fps`, `73 frames`):** Cảnh 1 chạy `QUALITY_NEGATIVE_GUARD` (`158.55s`, `$0.04651`); Cảnh 2–4 chạy `FAST_4STEP` ở chế độ dynamic VRAM mặc định (`71.9–93.5s`/clip, `$0.021–0.027`/clip, VRAM đỉnh `42.6%`). Toàn bộ máy thuê Vast.ai (`68560291`, `68563820`, `68565613`) đã xóa trắng `/dev/shm/vault_loras`, đóng tunnel, Destroy và xác nhận **`remaining=[]` (`$0.00/hr`)**.
- [x] **Hậu kỳ `MASTER_RENDER`, R2 & Downloads:** Xuất `LOSSLESS` (`3.95 MB`) + `MASTER_RENDER` (`1080×1920 @ 32fps`, `18.125s`, `15.37 MB`, `-14.27 LUFS`, `dai_viet_35mm_warm.cube` + grain + phụ đề VN + ambient mưa sạch bản quyền `COMMERCIAL_SAFE`). Đồng bộ PostgreSQL (`episode_id: 6e45bc26-35dd-47f5-ae26-20b0213a0db3`), upload 11 artifacts lên R2 `vnfilm-studio-vault/exports/ep01_thi_tu_tai_9x16/` và copy ra `/Users/Kiet/Downloads/thi_tu_tai_dai_viet_9x16_master.mp4` + `/Users/Kiet/Downloads/thi_tu_tai_keyframes/`.

### Tối Ưu Cold-Start & Docker Image Sản Xuất (`2026-12-28`, `ADR-013`)
- [x] **Build & Push Docker Hub (`linux/amd64`):** `baokiet/vnfilm-a100-comfy:v1` & `:latest` (digest `sha256:c4cf62c9f5c2e90f748a561c99bc6b2a9463530da671e3fe24f203c92cc05126`), cài sẵn `ComfyUI` (pin `torch==2.8.0+cu128`), `rclone` chính thức mới nhất, venv tách biệt `/opt/vieneu-venv`, custom nodes (`WanVideoWrapper`, `MMAudio`, `VideoHelperSuite`), `ai-toolkit`/`musubi-tuner`, cấu hình `/opt/ComfyUI/extra_model_paths.yaml` và `CMD ["/bin/bash"]` sạch credential cho SSH mode Vast.ai.
- [x] **Nâng cấp `bootstrap.sh` & Backend mặc định:** Bỏ `--highvram` (chạy dynamic VRAM mặc định tránh OOM Wan 2.2), thêm `rclone --multi-thread-streams 8 --multi-thread-cutoff 250M --buffer-size 64M --s3-chunk-size 64M` và `R2_PULL_PROFILE` (`all`/`visual`/`wan_only`/`qwen_only`). Nối mặc định `baokiet/vnfilm-a100-comfy:v1` vào `apps/api/config.py` (`VAST_WORKER_IMAGE`), `.env.example`, `vast_client.py`, `orchestrator.py`, `cloud_sprint0_runner.py` và `.scratch/produce_thi_tu_tai_cloud.py`.
- [x] **Kiểm chứng & Dọn ổ Mac:** `54/54 pytest` XANH, `docker system prune -af && docker builder prune -af` đã dọn sạch cache local (`51 GiB` trống trên `/System/Volumes/Data`).

### Nâng Cấp Pipeline Lõi & Sản Xuất Bản v2 "Thi Tú Tài — Khoa Cử Đại Việt" (`2026-12-29`)
- [x] **Pipeline lõi (`apps/api`, 0% hardcode chủ đề):**
  - `structured_qa.py`: đổi `MISSING_KEYFRAME_RENDER` lên `severity="HIGH"` (không thể pass khi thiếu keyframe); thêm cảnh báo `UNDERCONVERGED_VIDEO_STEPS` khi tắt LightX2V mà `steps < 12`.
  - `live_gpu_backend.py`: hỗ trợ thêm preset `LIGHTX2V_6STEP` (`steps=6, high_end_step=3, cfg=1.0, lightx2v=1.0`) và `QUALITY_25STEP` (`steps=25, high_end_step=12, high/low_cfg=3.5, lightx2v=0.0`).
  - `assembler.py` & `editor.py`: thêm `interpolate_video_rife`, `upscale_video_realesrgan`, chế độ `REAL_ESRGAN_1080P` & `RIFE` (fallback `MCI`, không dùng `blend`); vá chuẩn phụ đề `.ASS` với **`PlayResX=384, PlayResY=682`** cho khung dọc 9:16 (`FontSize=19` hiển thị đúng ~53px, tự tách câu dài >9 từ thành tối đa 2 dòng gọn trong Safe Zone).
- [x] **Kịch bản & Seed v2 (`seeds/demo_other_themes/khoa_cu_dai_viet/`):** Một chàng nho sinh xuyên suốt 4 cảnh, mạch thời tiết liền mạch (*đêm mưa → mưa sương gần sáng → mưa rả rích → vừa tạnh mưa nắng vàng*), **60 từ lời dẫn** (`VieNeu-TTS v3 Turbo` giọng `Thiện Minh`, `$0` GPU, phủ **83.7%** thời lượng `19.498s`), bổ sung negative guardrails sạch lỗi văn hóa.
- [x] **Render Cloud Vast.ai A100 PCIE 80GB (instance `68578056`, `$0.8022/hr`, `160GB` disk):**
  - **4 Keyframes `928×1664` (`Qwen-Image v1`, 20 steps):** `$0.0073`/ảnh warm; sinh lại Cảnh 2–4 sau khi xử lý lỗi *negation bleed* (sạch 100% cây dừa, hồ nhiệt đới, nón lá trên nho sinh, tóc đuôi sam, cuộn chiếu, phượng hoàng, chữ rác/logo).
  - **A/B Test 720p Cảnh 1 (`720×1280`, `77f`):** `LIGHTX2V_6STEP` = **`236.49s` (`$0.0527`)** sắc nét + chuyển động chấm mực viết thật; `QUALITY_25STEP` = `68.67s/bước` tầng high-noise (ước tính `~28.5 phút` / `~$0.38/clip`, ngắt sớm để giữ ngân sách `< $1.00`).
  - **4 Clips `720×1280` `LIGHTX2V_6STEP`:** `218.6s–244.4s`/clip (`$0.0487–$0.0545`, VRAM đỉnh `42.6%`), nâng cấp trực tiếp trên A100 lên **`1080×1920 @ 32fps`** bằng **FFmpeg `MCI` (optical flow) + `RealESRGAN_x2plus.pth` CUDA** (repo `ECCV2022-RIFE` thiếu module `model.RIFE_HDv3` nên fallback `MCI`).
  - **Dọn máy:** Đã xóa trắng `/dev/shm/vault_loras`, đóng tunnel, Destroy `68578056`, xác nhận **`remaining=[]` (`$0.00/giờ`)**. Tổng thực chi phiên v2: **`$0.94`** (`$7.64 → $6.70`, dưới `$1.00`!).
- [x] **Hậu kỳ & Đầu ra:** `/Users/Kiet/Downloads/thi_tu_tai_dai_viet_9x16_master_v2.mp4` (`1080×1920 @ 32fps`, `19.125s`, `21.26 MB`, `-14.17 LUFS`, phụ đề cỡ `19` `PlayResY=682` sắc nét), `/Users/Kiet/Downloads/thi_tu_tai_keyframes_v2/`, `/Users/Kiet/Downloads/thi_tu_tai_ab_720p/`, đã đồng bộ 11 artifacts lên R2 & PostgreSQL local.

### Sản Xuất Bản v3 "Thi Tú Tài — Áo Ngũ Thân Cổ Đứng" (`2026-12-29`)
- [x] **Chốt cổ phục thời Nguyễn TK19 (`seeds/demo_other_themes/khoa_cu_dai_viet/`):** Tắt `áo giao lĩnh nho sinh` (`is_active=false`), thêm 4 mục ontology mới (`áo ngũ thân nho sinh` cổ đứng + khăn vấn đen trùm kín tóc, `đòn gánh lều chõng`, `đèn đĩa dầu lạc`, `biển sĩ tử trường thi`), siết negative cho lều tre/chòi canh/bảng vàng/hài vải đen.
- [x] **Kỹ thuật nâng cấp v3 (`.scratch/produce_thi_tu_tai_cloud.py` & `assemble_thi_tu_tai_master.py`):**
  - **4 Keyframes `928×1664` (`Qwen-Image v1`, `24 steps`):** Viết lại positive prompt **thuần khẳng định** (loại bỏ toàn bộ `NO xxx` và `(bang vang)` để diệt *negation bleed* & chữ *"băng văng"*). Lượt re-roll warm: `39.3s–41.7s`/ảnh (`$0.013/ảnh`), sạch cây dừa, hết phượng hoàng to, hết chữ Latin, hết bảng đen trơn, hết giày đế trắng, đúng đòn gánh chở khung/phên tre hai đầu, chòi canh gỗ 4 chân 1 mái, đèn đặt khô trong lều, bảng vàng sơn son chữ cổ mờ, trống đại lễ có người đánh trống.
  - **4 Clips `720×1280` `LIGHTX2V_6STEP` (instance `68591125`, A100 80GB PCIe, `$1.197/hr`):** `214.7s–252.9s`/clip (`$0.071–$0.084`/clip, tổng `$0.3186`, VRAM đỉnh `42.6%`).
  - **Khử bóng kép & da nhựa:** Bỏ hẳn fallback `MCI`/`blend` và `RealESRGAN_x2plus`, xuất `NATIVE_16+LANCZOS_UNSHARP` (tự nhiên 16fps, giữ nguyên thớ vải cotton và da, 0 bóng kép đầu bút).
  - **SFX theo cảnh & kết thúc:** `gen_sfx` (MMAudio) tự bỏ qua an toàn do container `v1` chưa cài `accelerate`/`cv2` → dùng **per-shot FFmpeg SFX** sạch bản quyền (mưa chỉ Cảnh 1–3 tắt dần cuối Cảnh 3; Cảnh 4 nắng tạnh có **2 nhịp trống đại lễ trầm hùng**). Thêm `0.9s` freeze-frame tiêu đề `"Kỳ Thi Tú Tài — Đại Việt"`.
- [x] **Trạng thái máy Vast.ai theo yêu cầu người dùng:** Đã xóa trắng `/dev/shm/vault_loras`, dừng ComfyUI, đóng SSH tunnel và **STOP (không destroy)** instance `68591125` (`actual_status=exited`, giữ nguyên `66 GB /data/models` gồm cả `mmaudio_large_44k_v2_fp16.safetensors` để dùng tiếp). Chi phí phiên v3: **`$1.20`** (`$6.67 → $5.47`).
- [x] **Hậu kỳ & Đầu ra:** `/Users/Kiet/Downloads/thi_tu_tai_dai_viet_9x16_master_v3.mp4` (`1080×1920 @ 16fps`, `20.400s`, `25.00 MB`, `-14.16 LUFS`, true peak `-1.1 dBFS`), `/Users/Kiet/Downloads/thi_tu_tai_keyframes_v3/`, đã upload 11 artifacts lên R2 `exports/ep01_thi_tu_tai_9x16_v3/` & đồng bộ PostgreSQL local.

---

## 2. Trạng Thái Vận Hành & Bước Kế Tiếp Thực Chiến (Tùy Chọn)

- Toàn bộ nền tảng **Phim Trường AI Việt V1** (`apps/api`, `apps/web`, `workers/vast-a100-comfy`, `packages/shared-schemas`, `seeds/`) đã sẵn sàng vận hành thực tế!
- **Tài khoản Cloud:** Toàn bộ máy thuê Vast.ai (`68591125`, `68610369`, `68614429`, `68614875`) đã xóa trắng `/dev/shm/vault_loras` và **Destroy sạch (`remaining=[]`, `$0.00/giờ`)**. Số dư còn **`$4.22`** (chi phí trọn gói v4: `$0.52` sinh nhân vật chuẩn + 4 keyframe `Qwen-Image-Edit-2511` + `$0.55` render 4 clip Wan 2.2 `720×1280` = **`$1.07`**). Bản xuất v4 đã lưu tại `/Users/Kiet/Downloads/thi_tu_tai_thoi_nguyen_9x16_master_v4.mp4` và R2 `exports/ep01_thi_tu_tai_9x16_v4/`.
- **Bảo mật:** Khuyến nghị xoay (rotate) lại các khóa API từng dán trong chat và cập nhật bằng `./scripts/setup-env-wizard.sh`.
