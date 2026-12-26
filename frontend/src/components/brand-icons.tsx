import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement> & { size?: number };
const icon = (size: number | undefined) => ({ width: size ?? 16, height: size ?? 16, fill: "none", viewBox: "0 0 24 24", "aria-hidden": true });

export function CuratorMark({ size, ...props }: IconProps) {
  return (
    <svg {...icon(size)} viewBox="0 0 32 32" {...props}>
      <rect
        x="2"
        y="2"
        width="28"
        height="28"
        rx="8"
        fill="color-mix(in srgb, var(--accent, #97c5fb) 12%, var(--surface, #1b1c1d))"
        stroke="color-mix(in srgb, var(--accent, #97c5fb) 38%, transparent)"
        strokeWidth="1.3"
      />
      <path
        d="M9.5 11.2L16 22.8l6.5-11.6"
        stroke="var(--ink, #f3efe7)"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M16 6.8l.75 1.85 1.85.75-1.85.75L16 12l-.75-1.85-1.85-.75 1.85-.75L16 6.8Z"
        fill="var(--accent, #97c5fb)"
      />
    </svg>
  );
}
export function GitHubIcon({ size, ...props }: IconProps) { return <svg {...icon(size)} {...props}><path fill="currentColor" d="M12 2a10 10 0 0 0-3.16 19.49c.5.09.68-.22.68-.48v-1.7c-2.78.6-3.37-1.18-3.37-1.18-.45-1.16-1.1-1.47-1.1-1.47-.91-.62.07-.61.07-.61 1 .07 1.54 1.04 1.54 1.04.9 1.54 2.35 1.1 2.92.84.1-.65.35-1.1.64-1.35-2.22-.26-4.56-1.11-4.56-4.95 0-1.1.4-2 1.04-2.7-.1-.25-.45-1.28.1-2.67 0 0 .85-.27 2.75 1.03a9.55 9.55 0 0 1 5 0c1.9-1.3 2.75-1.03 2.75-1.03.55 1.4.2 2.42.1 2.67.65.7 1.04 1.6 1.04 2.7 0 3.85-2.34 4.69-4.57 4.94.36.31.68.9.68 1.82v2.7c0 .26.18.57.69.47A10 10 0 0 0 12 2Z"/></svg>; }
export function HuggingFaceIcon({ size, ...props }: IconProps) { return <svg {...icon(size)} {...props}><circle cx="12" cy="12" r="9" fill="#fbbf24"/><circle cx="9" cy="10" r="1" fill="#78350f"/><circle cx="15" cy="10" r="1" fill="#78350f"/><path d="M8 14c1.1 1.6 2.4 2.2 4 2.2s2.9-.6 4-2.2M7 7.5l-1.5-1M17 7.5l1.5-1" stroke="#78350f" strokeWidth="1.5" strokeLinecap="round"/></svg>; }
export function ArxivIcon({ size, ...props }: IconProps) { return <svg {...icon(size)} {...props}><rect x="2" y="4" width="20" height="16" rx="3" fill="#9f1239"/><path d="M7 16l3.2-8h1.6l3.2 8m-6.4-2h4.8" stroke="white" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>; }
export function PdfIcon({ size, ...props }: IconProps) { return <svg {...icon(size)} {...props}><path d="M6 2h8l4 4v16H6z" fill="#be123c"/><path d="M14 2v5h5M8 15h8" stroke="white" strokeWidth="1.4" strokeLinecap="round"/></svg>; }
export function BibtexIcon({ size, ...props }: IconProps) { return <svg {...icon(size)} {...props}><path d="M8 4 4 12l4 8M16 4l4 8-4 8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/><path d="M11 8h2v8h-2z" fill="currentColor"/></svg>; }
export function PyTorchIcon({ size, ...props }: IconProps) { return <svg {...icon(size)} {...props}><path d="M12 3v7m0 0a5.8 5.8 0 1 0 5.4 3.7" stroke="#ee4c2c" strokeWidth="2" strokeLinecap="round"/><circle cx="12" cy="10" r="1.4" fill="#ee4c2c"/></svg>; }
