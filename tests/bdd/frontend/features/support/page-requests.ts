import type { Page, Request, Route } from "@playwright/test";

/** One kind of request the page sends: what it sent, and what the page gets back. */
export class PageRequests {
  readonly sent: Request[] = [];
  private readonly matches: (url: URL) => boolean;

  constructor(
    private readonly page: Page,
    path: RegExp,
    private readonly methods: readonly string[] = ["POST"],
  ) {
    this.matches = (url) => path.test(url.pathname);
    page.on("request", (request) => {
      if (this.methods.includes(request.method()) && this.matches(new URL(request.url()))) this.sent.push(request);
    });
  }

  /** Requests to the same address by another method go through. */
  private async answer(handler: (route: Route) => unknown): Promise<void> {
    await this.page.route(this.matches, async (route: Route) => {
      if (this.methods.includes(route.request().method())) await handler(route);
      else await route.fallback();
    });
  }

  /** The requests held here are never answered. */
  async hold(): Promise<void> {
    await this.answer(() => {});
  }

  /** The requests wait here until the returned function lets them through. */
  async holdUntilReleased(): Promise<() => void> {
    let release = () => {};
    const released = new Promise<void>((resolve) => {
      release = resolve;
    });
    await this.answer(async (route) => {
      await released;
      await route.continue();
    });
    return release;
  }

  async fail(): Promise<void> {
    await this.answer((route) =>
      route.fulfill({ status: 500, contentType: "text/plain", body: "Internal Server Error" }),
    );
  }

  async cut(): Promise<void> {
    await this.answer((route) => route.abort("connectionfailed"));
  }

  async restore(): Promise<void> {
    await this.page.unroute(this.matches);
  }
}
