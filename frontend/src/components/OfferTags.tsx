import type { Travel } from "../api/types";
import { WelcomeTag } from "./Accessibility";
import { TravelTag } from "./Travel";

/** Under the name of an offer: the journey, and whether it welcomes disabled people. */
export function OfferTags({ offer, accessible = false, place }: { offer: { travel?: Travel | null }; accessible?: boolean; place: string }) {
  if (!offer.travel && !accessible) return null;
  return (
    <div className="chips">
      <TravelTag travel={offer.travel} place={place} />
      {accessible ? <WelcomeTag /> : null}
    </div>
  );
}
