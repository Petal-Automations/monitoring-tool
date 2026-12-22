import type { Metadata } from "next";

import { PublicPage } from "@/components/public-page";
import { PriceList } from "./price-list";

export const metadata: Metadata = {
  title: "Pricing",
  description: "What WorkPulse AI costs for each employee.",
};

export default function PricingPage() {
  return (
    <PublicPage
      title="Pricing"
      intro="You pay for each active employee. A new organization can try everything first, without a payment."
    >
      <PriceList />
    </PublicPage>
  );
}
