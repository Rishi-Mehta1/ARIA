import type { Metadata } from "next";
import { JetBrains_Mono, Space_Grotesk } from "next/font/google";

import { AppNav } from "@/components/app-nav";
import "./globals.css";

const spaceGrotesk = Space_Grotesk({
  variable: "--font-space-grotesk",
  subsets: ["latin"],
});

const jetBrainsMono = JetBrains_Mono({
  variable: "--font-jetbrains-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "ARIA Frontend Wrapper",
  description: "Next.js frontend for ARIA ingestion, chat, citations, and graph exploration",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${spaceGrotesk.variable} ${jetBrainsMono.variable} h-full antialiased`}
    >
      <body className="min-h-full bg-background text-foreground">
        <div className="min-h-screen bg-[radial-gradient(circle_at_top_left,_oklch(0.96_0.05_150)_0%,_transparent_32%),radial-gradient(circle_at_bottom_right,_oklch(0.96_0.03_250)_0%,_transparent_38%)]">
          <header className="border-b border-border/70 bg-background/90 backdrop-blur">
            <div className="mx-auto flex w-full max-w-[1300px] flex-wrap items-center justify-between gap-4 px-4 py-4 md:px-8">
              <div>
                <p className="text-xs uppercase tracking-[0.22em] text-muted-foreground">ARIA</p>
                <p className="text-xl font-semibold tracking-tight">Frontend Wrapper</p>
              </div>
              <AppNav />
            </div>
          </header>
          <main className="mx-auto w-full max-w-[1300px] px-4 py-6 md:px-8 md:py-8">{children}</main>
        </div>
      </body>
    </html>
  );
}
