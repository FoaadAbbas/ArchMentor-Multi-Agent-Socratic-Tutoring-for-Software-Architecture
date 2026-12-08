import { ImageResponse } from "next/og";

/**
 * App icons rendered at build time (no binary assets in the repo).
 * Content stays inside the central ~60% so the same image works as a "maskable" icon.
 */
export const dynamic = "force-static";

const SIZES = [32, 180, 192, 512] as const;

export function generateStaticParams() {
  return SIZES.map((size) => ({ size: String(size) }));
}

export async function GET(_req: Request, { params }: { params: Promise<{ size: string }> }) {
  const { size: raw } = await params;
  const size = SIZES.includes(Number(raw) as (typeof SIZES)[number]) ? Number(raw) : 512;
  const u = size / 100; // 1 unit = 1% of the icon
  const node = (x: number, y: number, color: string) => (
    <div
      style={{
        position: "absolute",
        left: x * u,
        top: y * u,
        width: 14 * u,
        height: 14 * u,
        borderRadius: 4 * u,
        background: color,
        border: `${1.6 * u}px solid white`,
      }}
    />
  );
  const line = (x: number, y: number, w: number, deg: number) => (
    <div
      style={{
        position: "absolute",
        left: x * u,
        top: y * u,
        width: w * u,
        height: 2.4 * u,
        background: "rgba(255,255,255,0.85)",
        transform: `rotate(${deg}deg)`,
        transformOrigin: "0 50%",
      }}
    />
  );

  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          position: "relative",
          background: "linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%)",
        }}
      >
        {/* edges of a tiny architecture graph */}
        {line(50, 33, 22, 135)}
        {line(50, 33, 22, 45)}
        {line(34, 50, 32, 0)}
        {line(34, 50, 20, 60)}
        {/* nodes: page -> components -> service */}
        {node(43, 22, "#10b981")}
        {node(27, 43, "#10b981")}
        {node(59, 43, "#f59e0b")}
        {node(37, 60, "#10b981")}
        {/* wordmark */}
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: 70 * u,
            display: "flex",
            justifyContent: "center",
            color: "white",
            fontSize: 11 * u,
            fontWeight: 800,
            letterSpacing: 0.5 * u,
          }}
        >
          ArchMentor
        </div>
      </div>
    ),
    { width: size, height: size },
  );
}
