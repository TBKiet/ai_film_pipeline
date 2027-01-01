---
name: architecture-planning
description: Quy trình thiết kế kiến trúc, đánh giá tác động đa module và đề xuất ADR mới cho Phim Trường AI Việt.
---

# Architecture Planning — Phim Trường AI Việt

## Khi Nào Sử Dụng

- Trước khi thêm module mới trong `apps/api/modules/`, đổi model AI mặc định, thay đổi DB schema cốt lõi, mở rộng kiến trúc DAG/GPU/Storage hoặc đề xuất thay đổi một ADR hiện có.

## Ngữ Cảnh Bắt Buộc

1. Đọc [docs/ARCHITECTURE.md](../../../docs/ARCHITECTURE.md) và [PROJECT_RULES.md](../../../PROJECT_RULES.md).
2. Đọc toàn bộ ADR Log (`ADR-001` → `ADR-014`) trong [.agents/memory/project-context.md](../../memory/project-context.md) để không đi ngược quyết định đã chốt.
3. Đọc `workers/vast-a100-comfy/models_manifest.json` nếu kế hoạch liên quan đến model AI hoặc VRAM.

## Quy Trình Từng Bước

1. **Làm rõ bài toán & ràng buộc:** Nêu rõ mục tiêu, phạm vi (V1 nội bộ vs tương lai thương mại hóa) và các ràng buộc chi phí/VRAM/bản quyền.
2. **Kiểm tra xung đột với 5 trụ cột bất biến:**
   - Có phá vỡ **0% hardcode chủ đề** (`ADR-003`) không?
   - Có vi phạm **Clean-Room / giấy phép thương mại** (`ADR-002`, `ADR-010`) không?
   - Có làm lộ **IP Vault / LoRA** trên ổ đĩa host Vast.ai (`ADR-005`) không?
   - Có giữ được **tách biệt ranh giới module** giữa `routers/`, `modules/`, `packages/shared-schemas/` và `apps/web/` không?
   - Có giữ nguyên nguyên tắc **Vast.ai STOP-only** và **lưu output trong `outputs/`** (Rule 07) không?
3. **So sánh phương án (ít nhất 2 phương án nếu quyết định lớn):** Đánh giá ngắn gọn ưu/nhược điểm về độ phức tạp, chi phí GPU/LLM, độ tin cậy và khả năng bảo trì.
4. **Lập bản thiết kế cụ thể:**
   - Danh sách file/module ảnh hưởng (DB/Alembic, Backend modules, API contracts, Shared schemas, Frontend routes/components, Worker scripts).
   - Luồng dữ liệu (Mermaid diagram nếu chạm nhiều thành phần).
   - Chiến lược kiểm chứng (unit/e2e test, benchmark, rollback nếu cần).
5. **Chốt ADR:** Nếu kế hoạch được người dùng đồng ý và thay đổi quyết định kiến trúc/stack/model, ghi mục ADR mới vào `.agents/memory/project-context.md` và đồng bộ `docs/ARCHITECTURE.md`.

## Checklist Chất Lượng

- [ ] Mọi tuyên bố về hệ thống hiện tại đều đối chiếu từ mã nguồn thực tế, không suy đoán.
- [ ] Không tự ý đưa độ phức tạp SaaS/multi-tenant không cần thiết vào V1 (`ADR-004`).
- [ ] Rõ ràng lộ trình migration dữ liệu và tương thích ngược (nếu chạm DB/DAG JSON).
- [ ] Có kế hoạch kiểm thử cụ thể trước khi bắt đầu code.

## Đầu Ra Mong Đợi

Bản kế hoạch kiến trúc ngắn gọn bằng tiếng Việt (Bối cảnh → So sánh phương án → Thiết kế & File tác động → Rủi ro/ADR → Kế hoạch kiểm chứng) để người dùng duyệt trước khi triển khai.
