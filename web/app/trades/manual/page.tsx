import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageTrail } from "@/components/nav/BackLink";
import { ManualOrder } from "@/features/trade/ManualOrder";

export const metadata: Metadata = { title: "Manual order" };

const SHELL = "mx-auto max-w-[1200px] px-4 py-3 md:px-7 md:py-4";

// Beside the wheel's own proposals: an order of your own, measured against the risk envelope first.
export default function Page() {
  return (
    <div className={SHELL}>
      <PageHeader back={<PageTrail />} title="Manual order" />
      <ManualOrder />
    </div>
  );
}
