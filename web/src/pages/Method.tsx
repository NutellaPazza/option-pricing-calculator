import type { ReactNode } from "react";
import validation from "../../../docs/validation.md?raw";
import { Head } from "./Head.tsx";

const REPOSITORY = "https://github.com/NutellaPazza/option-pricing-calculator";

// Short names keep the formulas below readable.
const I = ({ children }: { children: string }) => <mi>{children}</mi>;
const O = ({ children }: { children: string }) => <mo>{children}</mo>;
const Row = ({ children }: { children: ReactNode }) => <mrow>{children}</mrow>;
const Sub = ({ of, at }: { of: string; at: string }) => <msub><mi>{of}</mi>{/^\d$/.test(at) ? <mn>{at}</mn> : <mi>{at}</mi>}</msub>;
const Exp = ({ children }: { children: ReactNode }) => <msup><mi>e</mi><mrow>{children}</mrow></msup>;
const Root = ({ of }: { of: string }) => <msqrt><mi>{of}</mi></msqrt>;
const Formula = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="formula"><math display="block" aria-label={label}>{children}</math></div>
);
const Variance = () => <msup><I>σ</I><mn>2</mn></msup>;

/** The table and the paragraphs of docs/validation.md. */
function Validation() {
  return validation.trim().split(/\n\s*\n/).filter((block) => !block.startsWith("#")).map((block) => {
    if (!block.startsWith("|")) return <p key={block}>{block.replaceAll("`", "").replaceAll("\n", " ")}</p>;
    const [head, , ...rows] = block.split("\n").map((line) => line.split("|").slice(1, -1).map((cell) => cell.trim()));
    return (
      <div className="scroll" key={block}>
        <table className="data">
          <thead><tr>{head!.map((cell, i) => <th key={cell} className={i === 1 ? "words" : undefined}>{cell}</th>)}</tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row[0]}>
                <th scope="row">{row[0]}</th>
                {row.slice(1).map((cell, i) => <td key={i} className={i === 0 ? "words" : undefined}>{cell}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  });
}

export function Method() {
  return (
    <article className="prose">
      <Head title="Method">What the numbers mean and where they stop being true.</Head>
      <p>
        An option is priced by asking what it would cost to reproduce its payoff by trading the asset. The expected growth of
        the asset drops out, so nothing here is a forecast: probabilities are risk-neutral, the ones that make prices consistent.
      </p>

      <h2>Black-Scholes-Merton</h2>
      <Formula label="V equals w times S e to the minus q T N of w d1, minus K e to the minus r T N of w d2">
        <I>V</I><O>=</O><I>w</I><O>[</O>
        <I>S</I><Exp><O>-</O><I>q</I><I>T</I></Exp><I>N</I><O>(</O><I>w</I><Sub of="d" at="1" /><O>)</O>
        <O>-</O>
        <I>K</I><Exp><O>-</O><I>r</I><I>T</I></Exp><I>N</I><O>(</O><I>w</I><Sub of="d" at="2" /><O>)</O>
        <O>]</O>
      </Formula>
      <Formula label="d1 is the log of S over K plus r minus q plus half sigma squared times T, over sigma root T. d2 is d1 minus sigma root T">
        <Sub of="d" at="1" /><O>=</O>
        <mfrac>
          <Row><I>ln</I><O>(</O><I>S</I><O>/</O><I>K</I><O>)</O><O>+</O><O>(</O><I>r</I><O>-</O><I>q</I><O>+</O><Variance /><O>/</O><mn>2</mn><O>)</O><I>T</I></Row>
          <Row><I>σ</I><Root of="T" /></Row>
        </mfrac>
        <mspace width="2em" />
        <Sub of="d" at="2" /><O>=</O><Sub of="d" at="1" /><O>-</O><I>σ</I><Root of="T" />
      </Formula>
      <p>
        w is 1 for a call and -1 for a put, and q is the dividend yield. The formula is exact for European options when
        volatility and rates never change and trading is free and continuous. Real markets break all of these, which is why
        implied volatility differs from strike to strike.
      </p>

      <h2>Binomial tree</h2>
      <p>
        The price can go up or down at each step. Working back from expiry, the value at each node is the discounted average of
        the two that follow, or the exercise value if the option is American and exercising pays more. The site uses the
        Leisen-Reimer tree, and reads delta, gamma and theta from its first nodes.
      </p>

      <h2>Monte Carlo</h2>
      <Formula label="S at T equals S times the exponential of r minus q minus half sigma squared times T, plus sigma root T times Z">
        <Sub of="S" at="T" /><O>=</O><I>S</I>
        <Exp><O>(</O><I>r</I><O>-</O><I>q</I><O>-</O><Variance /><O>/</O><mn>2</mn><O>)</O><I>T</I><O>+</O><I>σ</I><Root of="T" /><I>Z</I></Exp>
      </Formula>
      <p>
        The price is the discounted average payoff over many random outcomes. Each draw is used with its mirror image, and a
        control variate with a known value removes part of the noise. Far from the money, where few paths pay anything,
        importance sampling replaces it. American options use the regression of Longstaff and Schwartz: one set of paths learns
        the exercise rule and another one prices it.
      </p>

      <h2>Heston</h2>
      <Formula label="dS equals r minus q times S dt plus root v S dW1">
        <I>d</I><I>S</I><O>=</O><O>(</O><I>r</I><O>-</O><I>q</I><O>)</O><I>S</I><I>d</I><I>t</I><O>+</O><Root of="v" /><I>S</I><I>d</I><Sub of="W" at="1" />
      </Formula>
      <Formula label="dv equals kappa times theta minus v dt plus xi root v dW2, and the two random parts have correlation rho">
        <I>d</I><I>v</I><O>=</O><I>κ</I><O>(</O><I>θ</I><O>-</O><I>v</I><O>)</O><I>d</I><I>t</I><O>+</O><I>ξ</I><Root of="v" /><I>d</I><Sub of="W" at="2" />
        <mspace width="2em" />
        <I>d</I><Sub of="W" at="1" /><I>d</I><Sub of="W" at="2" /><O>=</O><I>ρ</I><I>d</I><I>t</I>
      </Formula>
      <p>
        Variance follows its own random path. Prices come from one integral of the characteristic function. Fitting minimises the
        error in volatility over all quotes. Different parameters can give almost the same surface, so read them as a description
        of today's prices, not as facts about the asset.
      </p>

      <h2>Market data</h2>
      <p>
        Asset prices, dividends and options come from Yahoo Finance, free and about 15 minutes late. Interest rates come from US
        Treasury yields for assets in dollars and from the ECB yield curve for assets in euros. Volatility starts from the daily
        returns of the last year. An index pays no dividend, so it takes the yield of a fund that tracks it.
      </p>
      <p>
        Outside trading hours most options have no bid and ask. The site then uses the last trade, but only if it was made on the
        day of the asset price. Option quotes arrive later than the price of the asset. When calls and puts together point to a
        different asset price, by more than their bid-ask spread can explain, the Market page uses that one and says so. Yahoo
        Finance is not an official source and can stop answering: every input can still be typed by
        hand.
      </p>

      <h2>Units</h2>
      <p>
        Rates and yields are continuously compounded, on a year of 365 days. Theta is for one calendar day. Vega and rho are for
        one percentage point. Prices are for one unit of the asset: multiply by 100 for a standard US equity contract.
      </p>

      <h2>Checked against QuantLib</h2>
      <p>
        QuantLib is an open-source library widely used in finance. It is not part of the site: the tests use it to price the same
        contracts independently.
      </p>
      <Validation />

      <h2>What is left out</h2>
      <p>
        Dividends are a continuous yield, not single payments. Rates are the same for every maturity. Bid-ask spreads, taxes,
        margin and the risk that the counterparty fails are ignored. This is a tool for learning and research, not investment
        advice.
      </p>
      <p>By Giovanni De Stasio. Code and tests on <a href={REPOSITORY}>GitHub</a>.</p>
    </article>
  );
}
