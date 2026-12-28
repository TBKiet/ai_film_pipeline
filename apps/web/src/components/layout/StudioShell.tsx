"use client";

import { useEffect } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  AlertCircle,
  CheckSquare,
  Clapperboard,
  FileText,
  FlaskConical,
  FolderOpen,
  GitBranch,
  Layers3,
  RefreshCw,
  Scissors,
  SlidersHorizontal,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import { createEpisodeWebSocket } from "@/lib/api";
import { useStudioStore } from "@/store/useStudioStore";
import { GpuControlBar } from "@/components/gpu/GpuControlBar";
import { EpisodeSwitcher } from "@/components/layout/EpisodeSwitcher";

const PRODUCTION_TABS = [
  { href: "/brief", label: "1. Kịch Bản", icon: FileText },
  { href: "/graph", label: "2. Bảng Luồng", icon: GitBranch },
  { href: "/review", label: "3. Cổng Duyệt", icon: CheckSquare },
  { href: "/editor", label: "4. Cắt Dựng & Xuất", icon: Scissors },
];

const MANAGEMENT_TABS = [
  { href: "/lab", label: "5. Phong Cách & Lab", icon: FlaskConical },
  { href: "/assets", label: "6. Kho Tài Nguyên", icon: FolderOpen },
  { href: "/batch", label: "7. Sản Xuất Lô", icon: Layers3 },
];

export function StudioShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const {
    bootstrapped,
    apiOnline,
    errorBannerVi,
    technicalMode,
    activeEpisodeId,
    wsConnected,
    clearError,
    toggleTechnicalMode,
    setWsConnected,
    bootstrapStudio,
    handleWsEvent,
  } = useStudioStore();

  useEffect(() => {
    if (!bootstrapped) {
      void bootstrapStudio();
    }
  }, [bootstrapped, bootstrapStudio]);

  useEffect(() => {
    if (!activeEpisodeId) {
      setWsConnected(false);
      return;
    }
    const managed = createEpisodeWebSocket(
      activeEpisodeId,
      handleWsEvent,
      setWsConnected
    );
    return () => managed.close();
  }, [activeEpisodeId, handleWsEvent, setWsConnected]);

  return (
    <div className="flex min-h-screen flex-col bg-[#0b0d10] text-[#eceef2]">
      {/* Header chính */}
      <header className="sticky top-0 z-30 border-b border-[#202936] bg-[#0e1217]/95 backdrop-blur-md">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
          {/* Logo & chọn tập phim */}
          <div className="flex items-center gap-3">
            <Link href="/graph" className="flex items-center gap-2.5">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e5a04b]/40 bg-[#e5a04b]/15 text-[#e5a04b]">
                <Clapperboard className="h-4 w-4" />
              </span>
              <div className="leading-tight">
                <div className="font-editorial text-sm font-bold tracking-tight text-[#eceef2]">
                  Phim Trường AI Việt
                </div>
                <div className="text-[11px] text-[#93a0b4]">
                  Studio Sản Xuất 15–20 giây
                </div>
              </div>
            </Link>

            <span className="hidden h-6 w-px bg-[#252e3b] md:block" />

            <div className="flex items-center gap-1.5">
              <EpisodeSwitcher />

              <button
                type="button"
                onClick={() => void bootstrapStudio()}
                className="rounded-lg border border-[#252e3b] bg-[#12161c] p-1.5 text-[#93a0b4] transition hover:text-[#eceef2]"
                title="Đồng bộ lại dữ liệu từ Backend"
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {/* Công cụ phải: Chế độ hiển thị + WS + Vast.ai GPU Bar */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={toggleTechnicalMode}
              className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                technicalMode
                  ? "border-[#e5a04b]/60 bg-[#e5a04b]/15 text-[#e5a04b]"
                  : "border-[#252e3b] bg-[#12161c] text-[#cbd5e1] hover:border-[#374457]"
              }`}
              title="Bật để xem thông số kỹ thuật (Seed, Steps, Prompt EN, Input Hash)"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              <span>{technicalMode ? "Chế độ Kỹ thuật" : "Chế độ Đạo diễn"}</span>
            </button>

            <div
              className="flex items-center gap-1.5 rounded-lg border border-[#252e3b] bg-[#12161c] px-2.5 py-1.5 text-xs"
              title="Trạng thái kết nối thời gian thực WebSocket"
            >
              {wsConnected ? (
                <>
                  <Wifi className="h-3.5 w-3.5 text-emerald-400" />
                  <span className="hidden lg:inline text-emerald-300">Trực tuyến</span>
                </>
              ) : (
                <>
                  <WifiOff className="h-3.5 w-3.5 text-amber-400" />
                  <span className="hidden lg:inline text-amber-300">
                    {apiOnline ? "Đang nối lại" : "Mất kết nối API"}
                  </span>
                </>
              )}
            </div>

            <GpuControlBar />
          </div>
        </div>

        {/* Thanh Tab chia 2 nhóm: Quy trình 1 tập | Quản trị & Mở rộng */}
        <nav className="flex items-center gap-1 overflow-x-auto border-t border-[#1b232e] px-4">
          {PRODUCTION_TABS.map((tab) => {
            const Icon = tab.icon;
            const active = pathname === tab.href || pathname.startsWith(`${tab.href}/`);
            return (
              <Link
                key={tab.href}
                href={tab.href}
                className={`flex items-center gap-2 border-b-2 px-3.5 py-2.5 text-xs font-medium whitespace-nowrap transition ${
                  active
                    ? "border-[#e5a04b] text-[#e5a04b]"
                    : "border-transparent text-[#93a0b4] hover:border-[#303c4d] hover:text-[#eceef2]"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{tab.label}</span>
              </Link>
            );
          })}

          <span className="mx-2 h-5 w-px shrink-0 bg-[#263142]" aria-hidden="true" />

          {MANAGEMENT_TABS.map((tab) => {
            const Icon = tab.icon;
            const active = pathname === tab.href || pathname.startsWith(`${tab.href}/`);
            return (
              <Link
                key={tab.href}
                href={tab.href}
                className={`flex items-center gap-2 border-b-2 px-3.5 py-2.5 text-xs font-medium whitespace-nowrap transition ${
                  active
                    ? "border-[#e5a04b] text-[#e5a04b]"
                    : "border-transparent text-[#93a0b4] hover:border-[#303c4d] hover:text-[#eceef2]"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{tab.label}</span>
              </Link>
            );
          })}
        </nav>
      </header>

      {/* Banner thông báo lỗi tiếng Việt */}
      {errorBannerVi && (
        <div className="mx-4 mt-3 flex items-start justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-2.5 text-xs text-rose-100">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <span>{errorBannerVi}</span>
          </div>
          <button
            type="button"
            onClick={clearError}
            className="rounded p-0.5 text-rose-300 transition hover:bg-rose-500/20"
            aria-label="Đóng thông báo lỗi"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Nội dung từng Tab */}
      <main className="flex flex-1 flex-col">{children}</main>
    </div>
  );
}
