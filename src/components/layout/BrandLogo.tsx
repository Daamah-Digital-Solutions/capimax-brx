import { cn } from "@/lib/utils";

/**
 * The official Capimax BRX wordmark (navy on light, white on dark) — the same artwork the
 * header and sidebar use. Sign-in / registration / password pages show this instead of a
 * generic icon square beside the platform name.
 */
export function BrandLogo({ className }: { className?: string }) {
  return (
    <>
      <img src="/capimax-brx-logo-dark.svg" alt="Capimax BRX" className={cn("w-auto dark:hidden", className)} />
      <img src="/capimax-brx-logo-light.svg" alt="Capimax BRX" className={cn("w-auto hidden dark:block", className)} />
    </>
  );
}
