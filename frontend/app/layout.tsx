import type { Metadata } from "next";
import "reactflow/dist/style.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "ArchMentor — Socratic Architecture Tutor",
  description: "Multi-agent Socratic tutoring for React / Next.js software architecture.",
};

// Applies the persisted / preferred theme before first paint to avoid a flash.
const themeScript = `(() => {
  try {
    const stored = localStorage.getItem("archmentor-theme");
    const dark = stored ? stored === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.classList.toggle("dark", dark);
  } catch (_) {}
})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
