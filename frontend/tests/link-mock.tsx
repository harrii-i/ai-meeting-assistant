import type { AnchorHTMLAttributes, ReactNode } from "react";

function Link({ href, children, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string; children?: ReactNode }) {
  return (
    <a href={href} {...rest}>
      {children}
    </a>
  );
}

export const mockModule = { default: Link };
