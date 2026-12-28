import type { Metadata } from "next";
import { Be_Vietnam_Pro, JetBrains_Mono, Merriweather } from "next/font/google";
import "./globals.css";

const beVietnamPro = Be_Vietnam_Pro({
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-be-vietnam-pro",
});

const merriweather = Merriweather({
  subsets: ["latin", "vietnamese"],
  weight: ["400", "700"],
  variable: "--font-merriweather",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500", "600"],
  variable: "--font-jetbrains-mono",
});

export const metadata: Metadata = {
  title: "Phim Trường AI Việt — Studio Sản Xuất Phim Ngắn AI",
  description:
    "Nền tảng sản xuất phim ngắn AI tiếng Việt theo luồng Node Graph kiểu ComfyUI tinh gọn, vận hành trên Vast.ai A100 80GB & Cloudflare R2.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="vi"
      className={`${beVietnamPro.variable} ${merriweather.variable} ${jetbrainsMono.variable} dark`}
    >
      <body className="min-h-screen bg-[#0b0d10] text-[#eceef2] antialiased">
        {children}
      </body>
    </html>
  );
}
