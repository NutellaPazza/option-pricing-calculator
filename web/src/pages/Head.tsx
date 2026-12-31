import type { ReactNode } from "react";
import { useSummary } from "../Inputs.tsx";

/** Title of a page, and under it the contract unless the page says something else. */
export function Head({ title, children }: { title: string; children?: ReactNode }) {
  const summary = useSummary();
  return (
    <div className="head">
      <h1>{title}</h1>
      {children ? <p>{children}</p> : <p className="summary">{summary}</p>}
    </div>
  );
}
