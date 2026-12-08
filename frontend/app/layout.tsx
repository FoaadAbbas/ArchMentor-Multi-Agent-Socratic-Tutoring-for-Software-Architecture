import type { Metadata, Viewport } from "next";
import "reactflow/dist/style.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "ArchMentor — Socratic Architecture Tutor",
  description: "Multi-agent Socratic tutoring for React / Next.js software architecture.",
  applicationName: "ArchMentor",
  appleWebApp: { capable: true, title: "ArchMentor", statusBarStyle: "black-translucent" },
  icons: {
    icon: [
      { url: "/pwa-icon/32", sizes: "32x32", type: "image/png" },
      { url: "/pwa-icon/192", sizes: "192x192", type: "image/png" },
    ],
    apple: [{ url: "/pwa-icon/180", sizes: "180x180", type: "image/png" }],
  },
  formatDetection: { telephone: false },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#4f46e5" },
    { media: "(prefers-color-scheme: dark)", color: "#0f172a" },
  ],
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
