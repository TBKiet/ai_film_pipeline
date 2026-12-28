import { StudioShell } from "@/components/layout/StudioShell";

export default function StudioGroupLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return <StudioShell>{children}</StudioShell>;
}
