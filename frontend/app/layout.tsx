import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";

const workspaceFont = localFont({
  src: "./fonts/manrope-latin.woff2",
  variable: "--font-workspace",
  weight: "400 800",
  display: "swap",
});

export const metadata: Metadata = {
  title: "DocuMind — Technical Documentation Workspace",
  description:
    "Bring engineering sources together, generate evidence-backed documentation, refine rich sections, and keep every document in sync.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className={`${workspaceFont.variable} bg-[var(--paper)] text-[var(--ink)] antialiased`}>
        {children}
      </body>
    </html>
  );
}
