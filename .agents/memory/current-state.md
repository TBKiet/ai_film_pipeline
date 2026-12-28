# Project Memory — Trạng Thái Hiện Tại (Current State)

> Cập nhật lần cuối: `2026-12-28`
> Trạng thái tổng thể: **HOÀN TẤT TOÀN BỘ LỘ TRÌNH V1 + BẢN VÁ DAG/LIVE COMFYUI + KHO TÀI NGUYÊN & NÂNG CẤP UI TOÀN DIỆN — 11/11 ROUTES NEXT.JS BUILD SẠCH, 40/40 PYTEST XANH & 0% HARDCODE CHỦ ĐỀ**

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

---

## 2. Trạng Thái Vận Hành & Bước Kế Tiếp Thực Chiến (Tùy Chọn)

- Toàn bộ nền tảng **Phim Trường AI Việt V1** (`apps/api`, `apps/web`, `workers/vast-a100-comfy`, `packages/shared-schemas`, `seeds/`) đã sẵn sàng vận hành thực tế!
- **Tài khoản Cloud:** Vast.ai đang có **`0` máy chạy (`$0.00/giờ`)**, còn `~$0.16` credit; OpenAI API key đã hết hạn mức. Khi nạp thêm `~$2–$5` vào Vast.ai + OpenAI, có thể chạy ngay job 20 phút `ai-toolkit` train `Image LoRA v0.1` từ bộ 55 ảnh sạch đã sẵn sàng trên R2 (`datasets/vn-dien-bien-phu-1954/v0.1-alpha/dataset_v01.tar.gz`).
- **Bảo mật:** Khuyến nghị xoay (rotate) lại 3 khóa (`OPENAI_API_KEY`, `R2_SECRET_ACCESS_KEY`, `VAST_API_KEY`) từng dán trong chat và cập nhật bằng `./scripts/setup-env-wizard.sh`.
