---
description: Quy tắc vận hành tổng thể (Agent Operating Instructions) cho mọi AI Coding Agent làm việc trên dự án Phim Trường AI Việt (AI Film Pipeline).
---

# AGENTS.md — Hướng Dẫn Vận Hành AI Coding Agent

Đây là tài liệu quy định **CÁCH** AI coding agent làm việc trong kho mã nguồn **Phim Trường AI Việt (`AI_film_pipeline`)**. Mọi ràng buộc kỹ thuật bắt buộc, quy ước mã nguồn và kiến trúc bất biến được định nghĩa tập trung tại [PROJECT_RULES.md](PROJECT_RULES.md) — không lặp lại ở đây.

---

## 1. Tổng Quan Dự Án

**Phim Trường AI Việt** là nền tảng end-to-end thuần tiếng Việt sản xuất phim ngắn AI nhiều tập (**15–20 giây/tập**, chuẩn 9:16 & 16:9) mang đậm dấu ấn văn hóa Việt Nam:
- **Backend (`apps/api`):** Python 3.11+ / FastAPI / SQLAlchemy 2.0 Async / PostgreSQL 16 (Alembic) / `asyncssh` / FFmpeg + FFprobe.
- **Frontend (`apps/web`):** Next.js 15 (App Router) / React 19 / TypeScript strict / Tailwind CSS v4 / Zustand / `@xyflow/react`.
- **Cloud GPU & Storage:** Vast.ai NVIDIA A100 80GB qua SSH Tunnel (ComfyUI Headless) + Cloudflare R2 (2 buckets, Egress `$0`).
- **Tư tưởng lõi:** 0% hardcode chủ đề (data-driven qua `themes.brief_schema_json` & `style_packs`), DAG Node Graph Dataflow kiểu ComfyUI tinh gọn, Phòng Cắt Dựng không phá hủy kiểu LosslessCut và nền móng bảo vệ IP (`is_secret_ip`, giải mã LoRA trong RAM-disk `/dev/shm/vault_loras`).

---

## 2. Thứ Tự Đọc Tài Liệu Khi Khởi Động Phiên

Trước khi lập kế hoạch hoặc sửa mã nguồn trong bất kỳ phiên mới nào, đọc theo đúng thứ tự:

1. **Bộ nhớ dự án (`.agents/memory/`):**
   - [.agents/memory/current-state.md](.agents/memory/current-state.md) — Trạng thái Sprint hiện tại, việc đã xong, bước kế tiếp.
   - [.agents/memory/project-context.md](.agents/memory/project-context.md) — Nhật ký quyết định kiến trúc (`ADR-001` → `ADR-014`).
   - [.agents/memory/domain-vietnam-knowledge.md](.agents/memory/domain-vietnam-knowledge.md) — Tri thức văn hóa/lịch sử VN, kinh nghiệm tune LoRA và vận hành A100 (đọc khi tác vụ liên quan).
   - [GLOSSARY.md](GLOSSARY.md) — Từ điển thuật ngữ chuẩn hóa (Ubiquitous Language).
2. **Quy tắc kỹ thuật & vận hành:**
   - [PROJECT_RULES.md](PROJECT_RULES.md) — Bộ quy tắc kỹ thuật bắt buộc (Authoritative Rulebook).
   - Bộ rule chuyên sâu trong `.agents/rules/`:
     - [.agents/rules/01-architecture-invariants.md](.agents/rules/01-architecture-invariants.md) *(always_on)*
     - [.agents/rules/02-dag-node-graph-rules.md](.agents/rules/02-dag-node-graph-rules.md) *(model_decision)*
     - [.agents/rules/03-vast-a100-ssh-and-r2.md](.agents/rules/03-vast-a100-ssh-and-r2.md) *(model_decision)*
     - [.agents/rules/04-losslesscut-editor-ffmpeg.md](.agents/rules/04-losslesscut-editor-ffmpeg.md) *(model_decision)*
     - [.agents/rules/05-vietnamese-ui-and-coding-style.md](.agents/rules/05-vietnamese-ui-and-coding-style.md) *(model_decision)*
     - [.agents/rules/06-memory-protocol.md](.agents/rules/06-memory-protocol.md) *(always_on)*
     - [.agents/rules/07-operations-output-and-git.md](.agents/rules/07-operations-output-and-git.md) *(always_on)*
3. **Tài liệu kỹ thuật (`docs/`):**
   - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Bản đồ kiến trúc thực tế hiện tại (modules, dataflow, integrations).
   - [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) — Cài đặt môi trường, biến `.env` và các lệnh chạy đã xác minh.
   - [docs/TESTING.md](docs/TESTING.md) — Chiến lược kiểm thử, tổ chức `tests/` và lệnh chạy test.
   - Đặc tả chi tiết theo mảng việc: `docs/01-market-research-and-models.md` đến `docs/08-pilot-thi-tu-tai-dai-viet.md`.

---

## 3. Quy Trình Khám Phá Mã Nguồn

- Luôn kiểm tra mã nguồn thực tế trước khi giả định; nếu có sai lệch giữa đặc tả cũ (`docs/01..07`) và code hiện tại, **ưu tiên sự thật trong code + `ADR` mới nhất** và ghi chú rõ.
- Đọc theo chiều từ hợp đồng → điều phối → cài đặt:
  - Backend: `apps/api/routers/` → `apps/api/db/models.py` & `packages/shared-schemas/` → `apps/api/modules/<domain>/`.
  - Frontend: `apps/web/src/types/studio.ts` & `apps/web/src/lib/api.ts` → `apps/web/src/store/useStudioStore.ts` → `apps/web/src/app/(studio)/` & `apps/web/src/components/`.
  - Worker/Cloud: `workers/vast-a100-comfy/models_manifest.json` → `workers/vast-a100-comfy/workflows/` → `workers/vast-a100-comfy/scripts/`.

---

## 4. Yêu Cầu Lập Kế Hoạch

- Với thay đổi chạm từ 2 module trở lên, thay đổi DB schema, API contract hoặc hành vi DAG/GPU/FFmpeg: lập kế hoạch rõ phạm vi file sẽ sửa, tác động tới các bất biến trong [PROJECT_RULES.md](PROJECT_RULES.md) và phương án kiểm chứng trước khi sửa code.
- Sử dụng skill [architecture-planning](.agents/skills/architecture-planning/SKILL.md) khi thiết kế thay đổi kiến trúc hoặc cân nhắc thêm ADR mới.
- Nếu yêu cầu của người dùng còn mơ hồ ở điểm quyết định quan trọng, hỏi ngắn gọn bằng tiếng Việt thay vì tự suy đoán.

---

## 5. Quy Trình Triển Khai

- Tham chiếu [feature-implementation](.agents/skills/feature-implementation/SKILL.md) khi thêm tính năng mới và [systematic-debugging](.agents/skills/systematic-debugging/SKILL.md) khi xử lý lỗi.
- Thực hiện thay đổi tối thiểu, đúng phạm vi, không tự ý refactor ngoài yêu cầu.
- Khi thay đổi DB schema: cập nhật đồng bộ `apps/api/db/models.py`, tạo Alembic migration mới trong `apps/api/alembic/versions/` và cập nhật `docs/04-database-and-api-spec.md`.
- Khi thay đổi DAG node types hoặc graph schema: đồng bộ `apps/api/modules/dag_engine/catalog.py`, `packages/shared-schemas/dag_graph.schema.json`, `apps/web/src/types/studio.ts` và `StudioNodeCard.tsx`.
- Mọi file output được sinh ra (video, ảnh, audio, báo cáo export...) bắt buộc lưu vào thư mục `outputs/` trong repo (xem Rule 07).
- **Sau mỗi lần thay đổi** (trước khi commit & push), bắt buộc rà soát và cập nhật đồng bộ các docs (`docs/`, `README.md`, `PROJECT_RULES.md`, `.agents/rules/`) và `.agents/memory/` (`current-state.md`, `project-context.md`, `domain-vietnam-knowledge.md`) bị ảnh hưởng theo Rule 06.

---

## 6. Yêu Cầu Kiểm Thử & Xác Minh

Trước khi báo hoàn thành bất kỳ thay đổi mã nguồn nào, bắt buộc chạy các lệnh xác minh phù hợp (chi tiết tại [docs/TESTING.md](docs/TESTING.md) và [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)):
- **Backend:** `pytest -c apps/api/pyproject.toml -q -m "not integration"` (và thêm test mới cho hành vi mới hoặc lỗi vừa sửa; xem [test-engineering](.agents/skills/test-engineering/SKILL.md)).
- **Frontend:** `cd apps/web && pnpm typecheck` (và `pnpm build` khi sửa route, layout hoặc cấu hình Next.js).
- **Chống hardcode chủ đề:** Đảm bảo các test quét 0% hardcode trong `tests/` đều vượt qua.
- Không tuyên bố "đã xong / đã pass" nếu chưa chạy lệnh xác minh thực tế và đọc kết quả đầu ra.

---

## 7. Quy Trình Git

- Tuân thủ Rule 07: sau mỗi thay đổi đã kiểm chứng ổn định, chủ động `git add` đúng các file trong phạm vi thay đổi, `git commit` với thông điệp rõ ràng (Conventional Commits) và `git push`.
- Luôn chạy `git status` trước khi commit để đảm bảo không stage nhầm file bí mật (`.env`, `*.pem`, `*.key`), file media nặng hoặc file WIP không liên quan.
- Không sửa lịch sử Git (`rebase`, `push --force`, `reset --hard`) trừ khi người dùng yêu cầu rõ ràng.

---

## 8. Kỳ Vọng Khi Review Code

- Tự review diff trước khi hoàn tất bằng skill [vnfilm-code-review](.agents/skills/vnfilm-code-review/SKILL.md) (hoặc [code-review](.agents/skills/code-review/SKILL.md) cho review 2 trục Standards/Spec).
- Kiểm tra trọng tâm: 0% hardcode chủ đề, bảo vệ IP (`is_secret_ip`, không rò rỉ `r2_key`/raw LoRA/secrets), đúng kiểu cổng DAG & lan truyền `STALE`, không tự ý `DESTROY` máy Vast.ai, tiếng Việt tự nhiên ở Chế độ Đạo diễn.

---

## 9. Ranh Giới Bảo Mật & Quyền Hạn

- **Bí mật:** Tuyệt đối không ghi cứng, in ra log hoặc commit API keys (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `VAST_API_KEY`, R2 keys, `VAULT_AES256_MASTER_KEY`, SSH private key). Luôn dùng `Settings.redact_secrets()` cho thông báo lỗi/log.
- **Máy Vast.ai:** Chỉ được gọi **`STOP`** (sau khi xóa trắng `/dev/shm/vault_loras`). **Tuyệt đối không tự ý `DESTROY`** instance Vast.ai — chủ dự án sẽ tự thực hiện.
- **Bản quyền Clean-Room:** Không sao chép mã nguồn từ DramaClaw (Elastic 2.0), Moyin Creator (AGPL-3.0) hay LosslessCut (GPL-2.0). Không bật weights non-commercial (`MMAudio`, `FLUX.1 [dev]`) làm mặc định thương mại.

---

## 10. Định Dạng Phản Hồi Cuối Cùng

Giao tiếp với người dùng bằng **tiếng Việt rõ ràng, súc tích**, gồm:
1. **Tóm tắt thay đổi:** Những gì đã làm và lý do.
2. **File đã tạo / cập nhật:** Kèm đường dẫn chính xác.
3. **Kết quả xác minh:** Lệnh đã chạy và kết quả thực tế (pass/fail, số lượng test).
4. **Trạng thái Git / Hạ tầng (nếu có):** Commit SHA đã push; trạng thái máy Vast.ai (nếu có tương tác).
5. **Lưu ý / Bước tiếp theo (nếu có):** Giới hạn, rủi ro hoặc việc cần người dùng xác nhận.
