// Starts the Community Tool Library page and exports App.page so site-actions.js
// and site.js share one running page instance.
import { ToolLibraryPage } from "./library-page.js";

export class App {
  /** The running library page, created when this module loads. */
  static page = null;

  /**
   * Create and start the library page.
   *
   * :param doc: The page document.
   * :return: The running ToolLibraryPage instance.
   */
  static start(doc) {
    const page = new ToolLibraryPage(doc);
    page.start();
    return page;
  }
}

App.page = App.start(document);
