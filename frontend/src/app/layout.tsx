import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CritiRead — 科研文献批判性精读工作台",
  description:
    "本地运行的科研文献批判性精读软件：Nature 三阶段七步法、物理防剧透与多模型 BYOK。",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="zh-CN"
      style={{ colorScheme: "light" }}
      suppressHydrationWarning
    >
      <body
        suppressHydrationWarning
        className="min-h-screen bg-[#F3F6FA] text-[#1F1F1F] antialiased selection:bg-[#DCE5F2] selection:text-[#1F1F1F]"
      >
        {children}
      </body>
    </html>
  );
}
