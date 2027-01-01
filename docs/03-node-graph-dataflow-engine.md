# 03. Thiết Kế DAG Node Graph Dataflow Engine (Kiểu ComfyUI Tinh Gọn)

Tài liệu này định nghĩa chi tiết kiến trúc thực thi cho **Tab 1 — Bảng Luồng Node**, đảm bảo đạt đúng 2 tiêu chí:
1. **Linh hoạt & mạnh mẽ như ComfyUI:** Các khối nối dây trực tiếp với nhau, mỗi khối nhận Input thực tế từ dây nối, tự triển khai xử lý để sinh ra Output cụ thể, lưu Output tại chỗ và truyền (feed) sang khối tiếp theo.
2. **Đơn giản, thuần tiếng Việt cho người làm phim:** Ẩn hoàn toàn tầng kỹ thuật rối rắm (KSampler, Latent, CLIP, VAE) ở chế độ mặc định; toàn bộ 1 tập phim 15–20 giây được tổ chức bằng **9 khối sáng tạo cốt lõi** (cùng **4 khối mở rộng** cho Lip-Sync, QA & dựng điện ảnh — tổng **13 khối chuẩn** trong `apps/api/modules/dag_engine/catalog.py`).

---

## 1. Hệ thống 5 Loại Cổng Dữ Liệu (Typed Color Ports)

Mỗi cổng Input (trái) và Output (phải) mang đúng 1 kiểu dữ liệu và 1 màu cố định — chỉ cho phép nối 2 cổng cùng kiểu (kéo được 2 chiều `Output → Input` và `Input → Output`):

| Mã kiểu (`port_type`) | Màu hiển thị | Tên tiếng Việt | Cấu trúc Payload truyền qua dây nối |
| :---: | :---: | :--- | :--- |
| `text` | Tím (`#a855f7`) | Kịch bản / Prompt / Lời dẫn | `{ title, text, shots[], enPrompts[], narrationLines[] }` |
| `style` | Xanh ngọc (`#10b981`) | Gói Phong Cách (Style Pack) | `{ packVersionId, trigger, loraRefs[], negativeGuardrails, lutRef, voiceProfile }` |
| `image` | Xanh dương (`#3b82f6`) | Ảnh Mẫu / Ảnh Khung Hình | `{ count, frames: [{ shotIndex, r2Key, presignedUrl, seed, qaScore }] }` |
| `video` | Cam (`#f97316`) | Video Clip (MP4) | `{ clipCount, totalSec, clips: [{ shotIndex, r2Key, durationSec, fps }] }` |
| `audio` | Vàng (`#eab308`) | Giọng đọc & Âm thanh 3 Lớp | `{ voiceR2Key, sfxR2Keys[], bgmR2Key, srtR2Key, durationSec, targetLufs }` |

---

## 2. Danh mục 13 Khối Sáng Tạo Chuẩn (Node Catalog)

| Nhóm | Loại Khối (`node_type`) | Cổng Vào (Inputs) | Cổng Ra (Outputs) | Runner Thực Thi (Backend) |
| :--- | :--- | :--- | :--- | :--- |
| **Đầu vào** | `script` — Kịch Bản Tập | *(Không)* | `out_script` (`text`) | Local State Validator (đếm từ/thời lượng, hỗ trợ cầu nối `script_stage`) |
| **Đầu vào** | `stylepack` — Gói Phong Cách VN | *(Không)* | `out_style` (`style`) | Style Pack Vault Resolver (đọc DB + Ontology + LoRA `trained`/`validated`) |
| **Đầu vào** | `ref_image` — Ảnh Mẫu (Ref) | *(Không)* | `out_img` (`image`) | R2 Asset Resolver (ảnh upload hoặc từ Ref Bank) |
| **Đầu vào** | `prompt_card` — Thẻ Prompt / Góc Máy | *(Không)* | `out_prompt` (`text`) | Local Modifier Builder |
| **Xử lý AI** | `ai_director` — AI Phân Cảnh | `in_script*` (`text`), `in_style*` (`style`), `in_extra` (`text`) | `out_shots` (`text`), `out_narration` (`text`) | **`LLMProviderAdapter`** (OpenAI mặc định / Gemini dự phòng — chia cảnh + Continuity Bible + biên dịch Ontology VN→EN) |
| **Xử lý AI** | `gen_keyframe` — Tạo Ảnh Khung Hình | `in_prompt*` (`text`), `in_style` (`style`), `in_ref` (`image`) | `out_kf` (`image`) | **Vast.ai A100 ComfyUI** (`Qwen-Image v1` / `Qwen-Image-Edit-2511` + LoRA RAM-disk) |
| **Xử lý AI** | `gen_video` — Quay Video AI | `in_kf*` (`image`), `in_prompt` (`text`), `in_style` (`style`), `in_aud` (`audio`) | `out_vid` (`video`) | **Vast.ai A100 ComfyUI** (`Wan 2.2 A14B I2V`, hỗ trợ Audio-First `in_aud`) |
| **Xử lý AI** | `gen_audio` — Giọng Đọc & Âm Thanh | `in_text*` (`text`), `in_vid` (`video`), `in_style` (`style`) | `out_aud` (`audio`) | `VieNeu-TTS v3` + SFX `COMMERCIAL_SAFE` mặc định (`MMAudio` chỉ khi bật non-commercial) + Forced Alignment `.SRT` |
| **Xử lý AI** | `lip_sync` — Đồng Bộ Khẩu Hình | `in_vid*` (`video`), `in_aud*` (`audio`), `in_style` (`style`) | `out_vid` (`video`) | **InfiniteTalk** mặc định (`ADR-014`) đồng bộ khẩu hình tiếng Việt |
| **Kiểm định** | `shot_qa` — Kiểm Định Từng Cảnh | `in_vid*` (`video`), `in_prompt` (`text`) | `out_vid` (`video`) | Deterministic Video QA (OpenCV/FFprobe) + Structured AI QA 6 trục |
| **Biên tập** | `cinematic_edit` — Kế Hoạch Dựng Điện Ảnh | `in_vid*` (`video`), `in_aud` (`audio`) | `out_vid` (`video`) | `cinematic_editor` (nhịp dựng, chuyển cảnh `HARD_CUT`/`SHORT_DISSOLVE`, J-cut) |
| **Xuất phim** | `post_export` — Ghép Phim & Xuất MP4 | `in_vid*` (`video`, Fan-In), `in_aud` (`audio`, Fan-In), `in_style` (`style`) | `out_vid` (`video`) | **FFmpeg Auto-Assembler** (`-14 LUFS`, `48000 Hz`) → đồng bộ sang Phòng Cắt Dựng LosslessCut |
| **Kiểm định** | `episode_qa` — Kiểm Định Toàn Tập | `in_vid*` (`video`) | *(Báo cáo QA toàn tập)* | Temporal/AV-sync/Subtitle QA trên bản dựng cuối |

*(Ký hiệu `*`: Cổng bắt buộc phải có dây nối mới được phép chạy; nếu thiếu, Node báo lỗi rõ ràng ngay trên giao diện.)*

---

## 3. Cơ chế Thực thi DAG Dataflow (Lazy Upstream + Cache + Stale Propagation)

```mermaid
flowchart TD
    Click["Người dùng bấm '▶ Chạy Khối Này' trên Node X\nhoặc '▶ Chạy Toàn Bộ Luồng'"]
    CheckReq{"1. Kiểm tra đủ dây nối\nvào các cổng bắt buộc?"}
    ErrNode["Báo lỗi đỏ trực tiếp trên Node X\n(Chỉ rõ cổng còn thiếu)"]
    CheckUp["2. Duyệt đệ quy tất cả Node Cha\nnối vào Node X (Topological Sort)"]
    NeedRun{"Node Cha đã có Output\nvà input_hash còn khớp?"}
    UseCache["Dùng lại Output đã cache (0đ GPU)"]
    RunParent["Chạy Node Cha trước -> Lưu Output R2"]
    ExecX["3. Giải mã Input thật từ dây nối -> Chạy Runner của Node X\n(Sáng dây dẫn truyền dữ liệu theo WebSocket)"]
    SaveOut["4. Lưu Output Artifact + input_hash của Node X\nHiển thị preview trực tiếp trên thẻ Node & Cột Inspector"]
    Sync["5. Đồng bộ Output mới sang Tab 3 (Duyệt) & Tab 4 (LosslessCut)"]

    Click --> CheckReq
    CheckReq -- "Thiếu dây" --> ErrNode
    CheckReq -- "Đủ dây" --> CheckUp --> NeedRun
    NeedRun -- "Khớp cache" --> UseCache --> ExecX
    NeedRun -- "Chưa chạy / STALE" --> RunParent --> ExecX
    ExecX --> SaveOut --> Sync
```

### 3.1. Vòng đời Trạng thái của mỗi Node (`node_status`)

| Trạng thái | Ý nghĩa | Hành vi tự động |
| :--- | :--- | :--- |
| `IDLE` (Chờ chạy) | Khối mới thả lên bảng, chưa chạy lần nào. | Chạy ngay khi bấm `▶` hoặc khi khối con phía sau cần dữ liệu từ nó. |
| `RUNNING` (Đang chạy) | Backend/A100 đang thực thi khối này. | Dây nối đi vào sáng chạy đứt nét (`wire-running`), thanh tiến độ cập nhật real-time qua WebSocket. |
| `DONE` (Đã có Output) | Đã sinh Output hợp lệ khớp `input_hash`. | Hiển thị preview (ảnh/video chuyển động/waveform/prompt) ngay trên thẻ khối; tái sử dụng cache nếu bấm chạy nhánh sau. |
| `STALE` (Cần chạy lại) | Một khối cha vừa bị sửa cấu hình hoặc vừa thay/cắt dây nối đi vào. | Lan truyền tự động (BFS) xuống toàn bộ nhánh con phía sau để người dùng biết chính xác nhánh nào cần chạy lại. |
| `ERROR` (Lỗi / Thiếu Input) | Thiếu cổng bắt buộc hoặc GPU gặp lỗi runtime. | Hiển thị nguyên nhân cụ thể bằng tiếng Việt + nút thử chạy lại đúng khối đó. |

### 3.2. Hỗ trợ Rẽ Nhánh Song Song (Fan-Out / Fan-In)

Nhờ cơ chế nối dây tự do theo kiểu dữ liệu, người dùng có thể tự thiết kế các luồng sáng tạo đa dạng mà không bị gò bó:
- **Mẫu 1 — Phim 20s Chuẩn (1 mạch gom 4 cảnh):** `Kịch Bản` + `Style Pack` + `Ảnh Ref` → `AI Phân Cảnh` → `Tạo Ảnh Khung Hình (4 ảnh)` → `Quay Video AI (4 clip)` + `Giọng & Âm thanh` → `Ghép Phim & Xuất MP4`.
- **Mẫu 2 — Rẽ Nhiều Nhánh Song Song (Mỗi cảnh 1 công thức riêng):** Tạo 2–4 cặp `Thẻ Prompt + Ảnh Ref → Tạo Ảnh → Quay Video` chạy song song độc lập, rồi cắm tất cả các dây Video màu cam vào chung cổng `in_vid` của khối `Ghép Phim & Xuất MP4`!
- **Mẫu 3 — Test Nhanh 1 Cảnh (Cho Phòng Lab Tuning):** Chỉ cần 4 khối `Thẻ Prompt` + `Style Pack` → `Tạo Ảnh` → `Quay Video` để kiểm chứng nhanh chất lượng LoRA mới train.

### 3.3. Tối ưu Gom Pha GPU khi Chạy Toàn Đồ Thị (`run-all`)

Khi bấm **▶ Chạy Toàn Bộ Luồng** trên 1 đồ thị có nhiều nhánh song song (VD 4 nhánh `Tạo Ảnh` và 4 nhánh `Quay Video`), DAG Executor sẽ sắp xếp thứ tự thực thi theo **Pha Tài nguyên**:
1. **Pha 0 (CPU/LLM):** Chạy toàn bộ khối `script`, `stylepack`, `ai_director`.
2. **Pha 1 (Image GPU):** Chạy gom toàn bộ các khối `gen_keyframe` chưa có cache.
3. **Pha 2 (Video GPU):** Chạy gom toàn bộ các khối `gen_video`.
4. **Pha 3 (Audio GPU):** Chạy gom toàn bộ `gen_audio` (`VieNeu-TTS` + `MMAudio`).
5. **Pha 4 (CPU FFmpeg):** Chạy `post_export` lắp ráp bản dựng và mở sang Phòng Cắt Dựng LosslessCut.
