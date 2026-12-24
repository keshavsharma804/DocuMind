import type { CSSProperties } from "react";

type IconName = "home" | "library" | "activity" | "arrow" | "arrow-up" | "book" |
  "file" | "code" | "report" | "spark" | "chevron" | "help" | "close" |
  "refresh" | "check" | "layers";

const paths: Record<IconName, React.ReactNode> = {
  home: <><path d="m3 10 9-7 9 7v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" /><path d="M9 21v-8h6v8" /></>,
  library: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></>,
  activity: <path d="M3 12h4l3-8 4 16 3-8h4" />,
  arrow: <path d="M4 12h16m-6-6 6 6-6 6" />,
  "arrow-up": <path d="M6 18 18 6M6 6h12v12" />,
  book: <path d="M12 5v16M3 3c4 0 6 0 9 2 3-2 5-2 9-2v16c-4 0-6 0-9 2-3-2-5-2-9-2Z" />,
  file: <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8ZM14 2v6h6M8 13h8M8 17h6" />,
  code: <path d="m8 6-6 6 6 6m8-12 6 6-6 6m-3-14-2 16" />,
  report: <><rect x="3" y="3" width="18" height="18" rx="3" /><path d="M7 16v-4m5 4V7m5 9v-6" /></>,
  spark: <path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5ZM20 2v4m-2-2h4" />,
  chevron: <path d="m9 5 7 7-7 7" />,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.5 9a2.5 2.5 0 0 1 5 .5c0 1.5-2.5 2-2.5 3.5m0 3h.01" /></>,
  close: <path d="m6 6 12 12M6 18 18 6" />,
  refresh: <><path d="M20 7v5h-5M4 17v-5h5" /><path d="M6 7a7 7 0 0 1 11-1l3 6M4 12l3 6a7 7 0 0 0 11-1" /></>,
  check: <path d="m5 12 4 4L19 6" />,
  layers: <path d="m12 3 10 6-10 6L2 9Zm-10 12 10 6 10-6M2 12l10 6 10-6" />,
};

export function Icon({ name, size = 18, className, style }: {
  name: IconName; size?: number; className?: string; style?: CSSProperties;
}) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round"
    aria-hidden="true" className={className} style={style}>{paths[name]}</svg>;
}

export function BrandMark() {
  return <svg width="30" height="30" viewBox="0 0 32 32" fill="none" aria-hidden="true" className="brand-mark">
    <path d="M5 6h8a9 9 0 0 1 9 9v11h-8a9 9 0 0 1-9-9Z" fill="currentColor" />
    <path d="M12 3h8a9 9 0 0 1 9 9v11h-8a9 9 0 0 1-9-9Z" fill="currentColor" opacity=".42" />
    <path d="M12 10h7M12 15h10M12 20h6" stroke="var(--mark-cut, #1A1D1A)" strokeWidth="1.7" />
  </svg>;
}
