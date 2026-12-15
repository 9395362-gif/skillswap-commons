// Starts the SkillSwap Commons page and exports App.page so site-actions.js and site.js
// share one running page instance and store.
import { CommonsPage } from "./commons-page.js";
import { CommonsStore } from "./commons-store.js";

export class App {
  /** The running SkillSwap Commons page, set when this module loads. */
  static page = null;

  /**
   * Create the store and connect it to the page.
   *
   * :param doc: The page document.
   * :return: The running CommonsPage instance.
   */
  static start(doc) {
    const page = new CommonsPage(doc, new CommonsStore());
    page.start();
    return page;
  }
}

App.page = App.start(document);
