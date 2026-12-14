export interface JumpNavItem {
  href: string;
  label: string;
}

interface SectionJumpNavProps {
  ariaLabel: string;
  items: JumpNavItem[];
}

/**
 * Unified sticky section jump bar aligned cleanly beneath OpsHeader (top-16).
 */
export default function SectionJumpNav({ ariaLabel, items }: SectionJumpNavProps) {
  return (
    <nav
      aria-label={ariaLabel}
      className="sticky top-16 z-20 -mx-1 px-1 py-2 bg-slate-50/95 backdrop-blur-xs border-b border-slate-200/80"
    >
      <div className="inline-flex flex-wrap items-center gap-1 bg-white border border-slate-200 rounded-xl p-1 shadow-2xs">
        {items.map((item) => (
          <a
            key={item.href}
            href={item.href}
            className="px-3 py-1 rounded-lg text-xs font-medium text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition whitespace-nowrap"
          >
            {item.label}
          </a>
        ))}
      </div>
    </nav>
  );
}
