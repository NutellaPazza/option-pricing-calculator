import type { Exercise as Answer } from "../answers.ts";
import { useData } from "../api.ts";
import { Lines } from "../charts/Lines.tsx";
import { days, money, precise } from "../format.ts";
import { useApp } from "../state.ts";
import { Figures, Loaded } from "../ui.tsx";
import { Head } from "./Head.tsx";

export function Exercise() {
  const { c, query } = useApp();
  const result = useData<Answer>(query && `exercise?${query}`);
  return (
    <>
      <Head title="Early exercise">
        An American option can be exercised on any day, a European one only at expiry. This page treats the contract as American.
      </Head>
      <Loaded of={result} height={800}>
        {(r) => {
          const { steps, lr, crr, reference } = r.convergence;
          return (
            <>
              <Figures items={[
                ["American", money(r.american)],
                ["European", money(r.european)],
                ["Right to exercise early", money(Math.max(r.american - r.european, 0))],
              ]} />
              <section>
                <h2>When to exercise</h2>
                {r.boundary ? (
                  <>
                    <p>In the shaded area, {c.kind === "put" ? "below" : "above"} the line, exercising at once is worth more than waiting.</p>
                    <Lines
                      label={`Asset price at which exercising the ${c.kind} becomes the better choice, for each day until expiry`}
                      xTitle="Days from today" yTitle="Asset price" readX={days} readY={money} height={320}
                      shade={{ series: "Exercise from here on", edge: c.kind === "put" ? "bottom" : "top" }}
                      levels={Math.abs(c.spot / c.strike - 1) < 0.03
                        ? [{ y: c.strike, name: "Strike" }]
                        : [{ y: c.strike, name: "Strike" }, { y: c.spot, name: "Asset price now" }]}
                      series={[{ name: "Exercise from here on", x: r.boundary.days, y: r.boundary.spot, tone: "accent" }]}
                    />
                  </>
                ) : (
                  <p>
                    Never before expiry.{" "}
                    {c.kind === "call"
                      ? "Exercising a call early means paying the strike sooner and losing the time value, and here no dividend makes up for it. Raise the dividend yield to see a boundary appear."
                      : "Exercising a put early is worth it for the interest earned on the strike, and with this rate there is none. Raise the interest rate to see a boundary appear."}
                  </p>
                )}
              </section>
              <section>
                <h2>How fast the tree converges</h2>
                <p>
                  The textbook tree zigzags because the strike falls at a different place between two nodes each time a step is
                  added. Leisen and Reimer centre the tree on the strike.
                </p>
                <Lines
                  label="Price from the two trees as steps are added, closing in on the reference"
                  xTitle="Steps in the tree" yTitle="Price" readX={(n) => `${n} steps`} readY={precise}
                  levels={[{ y: reference, name: "Reference" }]}
                  series={[
                    { name: "Cox-Ross-Rubinstein", x: steps, y: crr, tone: "faint" },
                    { name: "Leisen-Reimer", x: steps, y: lr, tone: "accent" },
                  ]}
                />
                <p className="hint">The reference is a tree with 2,001 steps: {precise(reference)}.</p>
              </section>
            </>
          );
        }}
      </Loaded>
    </>
  );
}
