/**
 * The console's one bot sheet (Bot controls) is mounted once, in the root layout (`BotSheetHost`).
 * The rail's bot card, the phone top bar's chip, the halted banner and the search palette open it
 * through this event instead of each mounting a sheet of their own: the same pattern as
 * `lib/search.ts`. It only opens the sheet; every control inside it is unchanged.
 */
export const OPEN_BOT_EVENT = "ibkr:open-bot";

export function openBotSheet(): void {
  window.dispatchEvent(new Event(OPEN_BOT_EVENT));
}
