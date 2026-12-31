const CONTACT = "https://www.linkedin.com/in/gds-/";

export function Privacy() {
  return (
    <article className="prose">
      <h1>Privacy</h1>
      <p>
        There are no accounts, no cookies and no analytics. The numbers you type stay in the address of the page and go to the
        server only to be priced. A CSV file is read in memory and not saved. The name of an asset is passed on to Yahoo Finance
        by the server, without anything about you.
      </p>
      <p>
        The site runs on Vercel, a hosting company in the United States. Like any host, it receives your IP address and the
        address of the page and keeps them in technical logs for a limited time, to run and protect the service. Giovanni De
        Stasio is responsible for the site and can be reached through <a href={CONTACT}>LinkedIn</a>, also for the rights the
        GDPR gives you. You can complain to your data protection authority, in Italy the Garante.
      </p>
    </article>
  );
}
