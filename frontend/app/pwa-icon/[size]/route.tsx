import { ImageResponse } from "next/og";

/**
 * App icons rendered at build time (no binary assets in the repo).
 * A tiny architecture graph: healthy nodes (green), an at-risk node (amber) and a
 * red dashed cyclic edge. Everything stays inside the central 80% circle so the same
 * image is valid as a "maskable" icon on Android.
 */
export const dynamic = "force-static";

const SIZES = [32, 180, 192, 512] as const;

export function generateStaticParams() {
  return SIZES.map((size) => ({ size: String(size) }));
}

export async function GET(_req: Request, { params }: { params: Promise<{ size: string }> }) {
  const { size: raw } = await params;
  const size = SIZES.includes(Number(raw) as (typeof SIZES)[number]) ? Number(raw) : 512;
  const small = size <= 32;

  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          background: "linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%)",
        }}
      >
        <svg width={size} height={size} viewBox="0 0 100 100">
          {/* dependency edges */}
          <g stroke="white" strokeOpacity="0.9" strokeWidth={small ? 4 : 3} strokeLinecap="round">
            <line x1="50" y1="30" x2="31" y2="50" />
            <line x1="50" y1="30" x2="69" y2="50" />
            <line x1="31" y1="50" x2="50" y2="70" />
            <line x1="69" y1="50" x2="50" y2="70" />
          </g>
          {!small && (
            <line x1="38" y1="50" x2="62" y2="50" stroke="#fca5a5" strokeWidth="3" strokeDasharray="4 3" strokeLinecap="round" />
          )}
          {/* modules */}
          <g stroke="white" strokeWidth={small ? 3 : 2.5}>
            <rect x="42" y="22" width="16" height="16" rx="4" fill="#10b981" />
            <rect x="23" y="42" width="16" height="16" rx="4" fill="#10b981" />
            <rect x="61" y="42" width="16" height="16" rx="4" fill="#f59e0b" />
            <rect x="42" y="62" width="16" height="16" rx="4" fill="#10b981" />
          </g>
        </svg>
      </div>
    ),
    { width: size, height: size },
  );
}
