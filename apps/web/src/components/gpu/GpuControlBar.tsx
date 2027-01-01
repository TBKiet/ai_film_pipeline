"use client";

import { useState } from "react";
import {
  Cpu,
  Pause,
  Play,
  RefreshCw,
  Search,
  Trash2,
  X,
  ShieldCheck,
} from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";

const STATUS_META: Record<string, { label: string; dot: string; text: string }> = {
  READY: { label: "Sẵn sàng", dot: "bg-emerald-400", text: "text-emerald-300" },
  BUSY: { label: "Đang chạy", dot: "bg-amber-400 animate-pulse", text: "text-amber-300" },
  PROVISIONING: { label: "Đang khởi tạo", dot: "bg-sky-400 animate-pulse", text: "text-sky-300" },
  BOOTSTRAPPING: { label: "Đang kéo model", dot: "bg-sky-400 animate-pulse", text: "text-sky-300" },
  STOPPING: { label: "Đang tạm dừng", dot: "bg-orange-400", text: "text-orange-300" },
  STOPPED: { label: "Đã tạm dừng", dot: "bg-slate-400", text: "text-slate-300" },
  DESTROYED: { label: "Đã hủy", dot: "bg-rose-500", text: "text-rose-300" },
  ERROR: { label: "Lỗi GPU", dot: "bg-rose-500", text: "text-rose-300" },
};

export function GpuControlBar() {
  const {
    gpuInstances,
    vastOffers,
    gpuBusy,
    gpuOffersErrorVi,
    loadVastOffers,
    controlGpu,
    provisionGpu,
    refreshGpu,
  } = useStudioStore();

  const [offersOpen, setOffersOpen] = useState(false);

  const activeInst =
    gpuInstances.find((g) => g.status !== "DESTROYED") ?? gpuInstances[0] ?? null;

  const meta = activeInst
    ? STATUS_META[activeInst.status] ?? {
        label: activeInst.status,
        dot: "bg-slate-400",
        text: "text-slate-300",
      }
    : { label: "Chưa bật A100", dot: "bg-slate-500", text: "text-slate-400" };

  const totalCostToday = gpuInstances.reduce(
    (sum, g) => sum + Number(g.accumulated_cost_usd || 0),
    0
  );

  const handleOpenOffers = async () => {
    setOffersOpen(true);
    await loadVastOffers();
  };

  return (
    <>
      <div className="flex items-center gap-2 rounded-lg border border-[#252e3b] bg-[#12161c] px-2.5 py-1.5 text-xs">
        <Cpu className="h-3.5 w-3.5 text-[#e5a04b]" />
        <div className="flex items-center gap-1.5">
          <span className={`h-2 w-2 rounded-full ${meta.dot}`} />
          <span className={`font-medium whitespace-nowrap ${meta.text}`}>
            {meta.label}
          </span>
        </div>

        <span className="h-3.5 w-px bg-[#252e3b]" />

        <span className="font-mono-tech text-[#eceef2] whitespace-nowrap">
          {activeInst ? `$${activeInst.hourly_price_usd.toFixed(2)}/giờ` : "$0.00/giờ"}
        </span>
        <span className="hidden xl:inline font-mono-tech text-[#93a0b4] whitespace-nowrap">
          (Hôm nay: ${totalCostToday.toFixed(3)})
        </span>

        <div className="flex items-center gap-1 pl-1">
          <button
            type="button"
            onClick={handleOpenOffers}
            disabled={gpuBusy}
            className="flex items-center gap-1 rounded border border-[#2f3b4d] bg-[#181e26] px-2 py-1 text-[11px] font-medium text-[#eceef2] transition hover:border-[#e5a04b]/60 hover:text-[#e5a04b] disabled:opacity-50"
            title="Tìm máy Vast.ai NVIDIA A100 80GB đạt chuẩn"
          >
            <Search className="h-3 w-3" />
            <span className="hidden sm:inline">Tìm A100</span>
          </button>

          {activeInst && activeInst.status === "STOPPED" && (
            <button
              type="button"
              onClick={() => controlGpu(activeInst.id, "start")}
              disabled={gpuBusy}
              className="flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-1 text-[11px] font-medium text-emerald-300 transition hover:bg-emerald-500/25 disabled:opacity-50"
              title="Bật lại máy GPU"
            >
              <Play className="h-3 w-3" />
              <span>Bật</span>
            </button>
          )}

          {activeInst &&
            (activeInst.status === "READY" || activeInst.status === "BUSY") && (
              <button
                type="button"
                onClick={() => controlGpu(activeInst.id, "stop")}
                disabled={gpuBusy}
                className="flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/15 px-2 py-1 text-[11px] font-medium text-amber-300 transition hover:bg-amber-500/25 disabled:opacity-50"
                title="Xóa sạch RAM-Disk LoRA rồi tạm dừng máy GPU"
              >
                <Pause className="h-3 w-3" />
                <span className="hidden md:inline">Tạm dừng</span>
              </button>
            )}

          {activeInst && activeInst.status !== "DESTROYED" && (
            <button
              type="button"
              onClick={() => {
                const ok = window.confirm(
                  "Bạn có chắc muốn HỦY VĨNH VIỄN máy GPU này? Khuyến nghị dùng nút 'Tạm dừng' (STOP) để giữ lại cache model /data/models và chỉ trả $0/giờ GPU."
                );
                if (ok) void controlGpu(activeInst.id, "destroy");
              }}
              disabled={gpuBusy}
              className="flex items-center justify-center rounded border border-rose-500/35 bg-rose-500/10 p-1 text-rose-300 transition hover:bg-rose-500/20 disabled:opacity-50"
              title="Hủy vĩnh viễn máy GPU (nên dùng Tạm dừng để giữ cache model)"
            >
              <Trash2 className="h-3 w-3" />
            </button>
          )}
        </div>
      </div>

      {offersOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="flex max-h-[82vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-[#2a3444] bg-[#12161c] shadow-2xl">
            <div className="flex items-center justify-between border-b border-[#252e3b] px-5 py-4">
              <div>
                <h2 className="font-editorial text-base font-bold text-[#eceef2]">
                  Trạm Điều Khiển Vast.ai NVIDIA A100 80GB
                </h2>
                <p className="mt-0.5 text-xs text-[#93a0b4]">
                  Tự động lọc: VRAM ≥ 80GB · Độ tin cậy ≥ 97% · NVMe ≥ 250GB · Mạng ≥ 800 Mbps · SSH Direct
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    void refreshGpu();
                    void loadVastOffers();
                  }}
                  className="rounded-lg border border-[#2a3444] bg-[#181e26] p-2 text-[#93a0b4] transition hover:text-[#eceef2]"
                  title="Tải lại danh sách máy"
                >
                  <RefreshCw className={`h-4 w-4 ${gpuBusy ? "animate-spin" : ""}`} />
                </button>
                <button
                  type="button"
                  onClick={() => setOffersOpen(false)}
                  className="rounded-lg border border-[#2a3444] bg-[#181e26] p-2 text-[#93a0b4] transition hover:text-[#eceef2]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-5">
              <div className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
                <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-400" />
                <span>
                  LoRA bí mật luôn chỉ nạp vào phân vùng <code className="font-mono-tech">/dev/shm/vault_loras</code> (RAM-Disk) và tự động xóa trắng trước khi Tạm dừng hoặc Hủy máy.
                </span>
              </div>

              {gpuOffersErrorVi && (
                <div className="mb-4 rounded-lg border border-rose-500/35 bg-rose-500/10 px-3 py-2.5 text-xs text-rose-200">
                  {gpuOffersErrorVi}
                </div>
              )}

              {gpuBusy && vastOffers.length === 0 ? (
                <div className="py-12 text-center text-sm text-[#93a0b4]">
                  Đang quét danh sách máy A100 80GB đạt chuẩn từ Vast.ai...
                </div>
              ) : vastOffers.length === 0 ? (
                <div className="py-12 text-center text-sm text-[#93a0b4]">
                  Hiện chưa có máy A100 80GB nào thỏa toàn bộ bộ lọc an toàn. Hãy thử làm mới sau ít phút.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {vastOffers.map((offer) => (
                    <div
                      key={offer.offer_id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#252e3b] bg-[#161b23] px-4 py-3 transition hover:border-[#e5a04b]/50"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-[#eceef2]">
                            {offer.gpu_name}
                          </span>
                          <span className="rounded bg-[#222c3a] px-1.5 py-0.5 font-mono-tech text-[11px] text-[#cbd5e1]">
                            #{offer.offer_id}
                          </span>
                          {offer.geolocation && (
                            <span className="text-xs text-[#93a0b4]">
                              {offer.geolocation}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap gap-3 font-mono-tech text-[11px] text-[#93a0b4]">
                          <span>VRAM: {Math.round(offer.gpu_ram_mb / 1024)}GB</span>
                          <span>Tin cậy: {(offer.reliability * 100).toFixed(1)}%</span>
                          <span>NVMe: {offer.disk_space_gb}GB</span>
                          <span>Mạng: {offer.inet_down_mbps} Mbps</span>
                          <span>Egress: ${offer.inet_up_cost_usd_per_gb}/GB</span>
                        </div>
                      </div>

                      <div className="flex items-center gap-3">
                        <div className="text-right">
                          <div className="font-mono-tech text-sm font-semibold text-[#e5a04b]">
                            ${offer.dph_total_usd.toFixed(3)}/giờ
                          </div>
                          <div className="font-mono-tech text-[11px] text-[#93a0b4]">
                            Ước tính giờ đầu: ${offer.estimated_1hr_total_usd.toFixed(3)}
                          </div>
                        </div>
                        <button
                          type="button"
                          disabled={gpuBusy}
                          onClick={async () => {
                            const ok = await provisionGpu(
                              offer.offer_id,
                              offer.dph_total_usd
                            );
                            if (ok) setOffersOpen(false);
                          }}
                          className="rounded-lg bg-[#e5a04b] px-3.5 py-2 text-xs font-semibold text-[#0b0d10] transition hover:bg-[#f0b15f] disabled:opacity-50"
                        >
                          Thuê máy này
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
