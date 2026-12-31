/** The MathML elements the Method page uses. React renders them, but its types leave them out. */
import type { HTMLAttributes } from "react";

type Tag = HTMLAttributes<HTMLElement>;

declare module "react" {
  namespace JSX {
    interface IntrinsicElements {
      math: Tag & { display?: "block" | "inline" };
      mfrac: Tag;
      mi: Tag;
      mn: Tag;
      mo: Tag;
      mrow: Tag;
      mspace: Tag & { width?: string };
      msqrt: Tag;
      msub: Tag;
      msup: Tag;
    }
  }
}
