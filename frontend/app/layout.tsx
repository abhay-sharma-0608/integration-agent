import type { Metadata } from "next";
import { Onest } from "next/font/google";
import "./globals.css";

const font = Onest({ subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Integration Agent",
  description: "Keeps a made-up shop, stock app and accounts app in sync. When one changes, it finds the cause and suggests a tested fix.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className={font.className}>{children}</body>
    </html>
  );
}
