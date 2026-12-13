import Image from "next/image";

interface BrandEmblemProps {
  size?: number;
  className?: string;
}

/** Footnote F* gradient emblem rendered from apps/web/public/brand/footnote-emblem.png. */
export function BrandEmblem({ size = 28, className = "" }: BrandEmblemProps) {
  return (
    <Image
      src="/brand/footnote-emblem.png"
      alt="Footnote"
      width={size}
      height={size}
      priority
      className={`shrink-0 object-contain ${className}`.trim()}
    />
  );
}

interface BrandWordmarkProps {
  className?: string;
}

/** Full Footnote light-surface horizontal lockup (emblem + wordmark + tagline). */
export function BrandWordmark({ className = "h-9 w-auto" }: BrandWordmarkProps) {
  return (
    <Image
      src="/brand/footnote-emblem-text.png"
      alt="Footnote — SEO + AEO Tracking Platform"
      width={1580}
      height={484}
      priority
      className={`object-contain ${className}`.trim()}
    />
  );
}
