"use client";

import type { BriefSchema } from "@/types/studio";

export function DynamicBriefForm({
  schema,
  values,
  onChange,
}: {
  schema: BriefSchema;
  values: Record<string, unknown>;
  onChange: (nextValues: Record<string, unknown>) => void;
}) {
  const fields = schema.fields ?? [];

  if (fields.length === 0) {
    return (
      <div className="rounded-xl border border-[#222c3b] bg-[#12161c] px-4 py-3 text-xs text-[#8d9cb0]">
        Chủ đề này chưa khai báo trường nhập liệu động nào.
      </div>
    );
  }

  const updateValue = (key: string, val: unknown) => {
    onChange({ ...values, [key]: val });
  };

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {fields.map((field) => {
        const currentVal = values[field.key];
        const isWide = field.type === "textarea";

        return (
          <div key={field.key} className={isWide ? "md:col-span-2" : ""}>
            {field.type === "boolean" ? (
              <label className="flex cursor-pointer items-center justify-between rounded-xl border border-[#252e3b] bg-[#12161c] px-3.5 py-3">
                <span className="text-xs font-medium text-[#dce4f0]">
                  {field.label_vi}
                  {field.required !== false && (
                    <span className="ml-0.5 text-rose-400">*</span>
                  )}
                </span>
                <input
                  type="checkbox"
                  checked={Boolean(currentVal)}
                  onChange={(e) => updateValue(field.key, e.target.checked)}
                  className="h-4 w-4 accent-[#e5a04b]"
                />
              </label>
            ) : (
              <label className="block space-y-1.5">
                <span className="text-xs font-medium text-[#cbd5e1]">
                  {field.label_vi}
                  {field.required !== false && (
                    <span className="ml-0.5 text-rose-400">*</span>
                  )}
                </span>

                {field.type === "select" ? (
                  <select
                    required={field.required !== false}
                    value={String(currentVal ?? field.options?.[0] ?? "")}
                    onChange={(e) => updateValue(field.key, e.target.value)}
                    className="w-full rounded-xl border border-[#283241] bg-[#12161c] px-3 py-2 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                  >
                    {(field.options ?? []).map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                ) : field.type === "textarea" ? (
                  <textarea
                    required={field.required !== false}
                    rows={3}
                    value={String(currentVal ?? "")}
                    onChange={(e) => updateValue(field.key, e.target.value)}
                    className="w-full rounded-xl border border-[#283241] bg-[#12161c] px-3 py-2 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                  />
                ) : field.type === "number" ? (
                  <input
                    required={field.required !== false}
                    type="number"
                    value={currentVal === undefined ? "" : Number(currentVal)}
                    onChange={(e) =>
                      updateValue(
                        field.key,
                        e.target.value === "" ? undefined : Number(e.target.value)
                      )
                    }
                    className="w-full rounded-xl border border-[#283241] bg-[#12161c] px-3 py-2 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                  />
                ) : (
                  <input
                    required={field.required !== false}
                    type="text"
                    value={String(currentVal ?? "")}
                    onChange={(e) => updateValue(field.key, e.target.value)}
                    className="w-full rounded-xl border border-[#283241] bg-[#12161c] px-3 py-2 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                  />
                )}
              </label>
            )}
          </div>
        );
      })}
    </div>
  );
}
