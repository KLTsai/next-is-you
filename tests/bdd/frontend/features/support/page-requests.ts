import type { Page, Request, Route } from "@playwright/test";

/** One kind of POST the page sends: what it sent, and what the page gets back. */
export class PageRequests {
  readonly sent: Request[] = [];
  private readonly matches: (url: URL) => boolean;

  constructor(
    private readonly page: Page,
    path: RegExp,
  ) {
    this.matches = (url) => path.test(url.pathname);
    page.on("request", (request) => {
      if (request.method() === "POST" && this.matches(new URL(request.url()))) this.sent.push(request);
    });
  }

  /** The requests held here are never answered. */
  async hold(): Promise<void> {
    await this.page.route(this.matches, () => {});
  }

  async fail(): Promise<void> {
    await this.page.route(this.matches, (route: Route) =>
      route.fulfill({ status: 500, contentType: "text/plain", body: "Internal Server Error" }),
    );
  }

  async cut(): Promise<void> {
    await this.page.route(this.matches, (route: Route) => route.abort("connectionfailed"));
  }

  async restore(): Promise<void> {
    await this.page.unroute(this.matches);
  }
}
