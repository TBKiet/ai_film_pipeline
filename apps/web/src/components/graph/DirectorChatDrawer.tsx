"use client";

import { useState } from "react";
import { MessageSquareText, Send, X } from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";

export function DirectorChatDrawer() {
  const { directorMessages, directorSending, selectedNodeId, sendDirectorMessage } =
    useStudioStore();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft.trim() || directorSending) return;
    const msg = draft;
    setDraft("");
    await sendDirectorMessage(msg);
  };

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex items-center gap-2 rounded-full border border-[#e5a04b]/50 bg-[#131820]/95 px-3.5 py-2 text-xs font-semibold text-[#e5a04b] shadow-lg backdrop-blur transition hover:bg-[#1b222e]"
      >
        <MessageSquareText className="h-4 w-4" />
        <span>Trợ lý Đạo diễn AI</span>
      </button>
    );
  }

  return (
    <div className="flex h-[340px] w-[330px] flex-col overflow-hidden rounded-2xl border border-[#2b3647] bg-[#12161c]/95 shadow-2xl backdrop-blur">
      <div className="flex items-center justify-between border-b border-[#222b38] px-3.5 py-2.5">
        <div className="flex items-center gap-2 text-xs font-semibold text-[#e5a04b]">
          <MessageSquareText className="h-4 w-4" />
          <span>Trợ lý Đạo diễn AI</span>
        </div>
        <button
          type="button"
          onClick={() => setOpen(false)}
          className="rounded p-1 text-[#93a0b4] transition hover:text-[#eceef2]"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      <div className="flex-1 space-y-2.5 overflow-y-auto p-3 text-xs">
        {directorMessages.length === 0 ? (
          <div className="rounded-lg border border-[#222c3b] bg-[#161c25] p-2.5 text-[#93a0b4]">
            Nhờ Trợ lý gợi ý nhịp chuyển động máy quay, kiểm tra lỗi văn hóa hoặc chỉnh thông số cho khối đang chọn
            {selectedNodeId ? ` (${selectedNodeId})` : ""}.
          </div>
        ) : (
          directorMessages.map((msg) => (
            <div
              key={msg.id}
              className={`rounded-xl px-3 py-2 leading-relaxed ${
                msg.role === "user"
                  ? "ml-6 border border-[#e5a04b]/35 bg-[#e5a04b]/15 text-[#eceef2]"
                  : "mr-4 border border-[#252e3b] bg-[#181e26] text-[#d5dfec]"
              }`}
            >
              {msg.text_vi}
            </div>
          ))
        )}
      </div>

      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="flex items-center gap-2 border-t border-[#222b38] p-2.5"
      >
        <input
          type="text"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Nhập yêu cầu cho Đạo diễn AI..."
          className="flex-1 rounded-lg border border-[#283241] bg-[#0e1217] px-2.5 py-1.5 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
        />
        <button
          type="submit"
          disabled={directorSending || !draft.trim()}
          className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#e5a04b] text-[#0b0d10] transition hover:bg-[#f0b15f] disabled:opacity-50"
          aria-label="Gửi yêu cầu"
        >
          <Send className="h-3.5 w-3.5" />
        </button>
      </form>
    </div>
  );
}
