"use client";

import { useEffect, useState } from "react";
import { Sheet } from "@/components/ui/Sheet";
import { OPEN_BOT_EVENT } from "@/lib/bot";
import { useControls } from "./BotCard";
import { BotSheet } from "./BotSheet";

/**
 * The console's one Bot controls sheet, mounted once in the root layout and opened by `openBotSheet()`
 * (`lib/bot.ts`) from the rail's card, the phone top bar's chip, the halted banner and the palette. It
 * reads the same controls the banner and the card read (one request). If they could not be read the
 * sheet says so instead of showing controls that would act on an unknown state.
 */
export function BotSheetHost() {
  const { data, isError } = useControls();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const onOpen = () => setOpen(true);
    window.addEventListener(OPEN_BOT_EVENT, onOpen);
    return () => window.removeEventListener(OPEN_BOT_EVENT, onOpen);
  }, []);

  const close = () => setOpen(false);
  if (data) return <BotSheet open={open} onClose={close} controls={data} />;
  return (
    <Sheet open={open} onClose={close} title="Bot controls">
      <p className="text-sm text-muted">
        {isError ? "Bot status could not be loaded. Try again in a moment." : "Loading the bot's status."}
      </p>
    </Sheet>
  );
}
