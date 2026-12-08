"use client";

import { useEffect, useState } from "react";

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

/**
 * Registers the service worker and offers an "Install app" button:
 * - Chrome / Edge / Android: native install prompt (beforeinstallprompt)
 * - iPhone / iPad Safari: short "Share → Add to Home Screen" instructions
 * Hidden when the app is already running installed (standalone).
 */
export default function InstallButton() {
  const [deferred, setDeferred] = useState<BeforeInstallPromptEvent | null>(null);
  const [isIos, setIsIos] = useState(false);
  const [installed, setInstalled] = useState(false);
  const [showHelp, setShowHelp] = useState(false);

  useEffect(() => {
    if ("serviceWorker" in navigator && process.env.NODE_ENV === "production") {
      navigator.serviceWorker.register("/sw.js").catch(() => undefined);
    }
    const standalone =
      window.matchMedia("(display-mode: standalone)").matches ||
      (navigator as Navigator & { standalone?: boolean }).standalone === true;
    setInstalled(standalone);
    setIsIos(/iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1));

    const onPrompt = (e: Event) => {
      e.preventDefault();
      setDeferred(e as BeforeInstallPromptEvent);
    };
    const onInstalled = () => {
      setInstalled(true);
      setDeferred(null);
    };
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  if (installed || (!deferred && !isIos)) return null;

  const install = async () => {
    if (deferred) {
      await deferred.prompt();
      const { outcome } = await deferred.userChoice;
      if (outcome === "accepted") setInstalled(true);
      setDeferred(null);
    } else {
      setShowHelp(true);
    }
  };

  return (
    <>
      <button className="btn-primary !px-2.5 !py-1.5 text-xs" onClick={install} title="Install ArchMentor on this device">
        ⬇ <span className="hidden sm:inline">Install app</span>
      </button>
      {showHelp && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/60 p-4 sm:items-center"
          onMouseDown={(e) => e.target === e.currentTarget && setShowHelp(false)}
        >
          <div className="card w-full max-w-sm p-5" role="dialog" aria-modal="true">
            <h2 className="text-lg font-bold">Install ArchMentor</h2>
            <ol className="mt-3 list-decimal space-y-2 pl-5 text-sm text-slate-800 dark:text-slate-200">
              <li>
                Tap the <strong>Share</strong> button <span aria-hidden>⎋</span> in Safari&apos;s toolbar.
              </li>
              <li>
                Scroll down and choose <strong>Add to Home Screen</strong>.
              </li>
              <li>
                Tap <strong>Add</strong>. ArchMentor now opens full-screen from your home screen.
              </li>
            </ol>
            <button className="btn-primary mt-5 w-full" onClick={() => setShowHelp(false)}>
              Got it
            </button>
          </div>
        </div>
      )}
    </>
  );
}
