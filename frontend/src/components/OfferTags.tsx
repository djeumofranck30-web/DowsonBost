import type { Travel } from "../api/types";
import { WelcomeTag } from "./Accessibility";
import { AbroadTag } from "./OpenAbroad";
import { TravelTag } from "./Travel";

/** Under the name of an offer: the journey, and whether it welcomes disabled people and people abroad. */
export function OfferTags({ offer, accessible = false, place }: { offer: { travel?: Travel | null; open_abroad?: boolean }; accessible?: boolean; place: string }) {
  if (!offer.travel && !accessible && !offer.open_abroad) return null;
  return (
    <div className="chips">
      <TravelTag travel={offer.travel} place={place} />
      {accessible ? <WelcomeTag /> : null}
      {offer.open_abroad ? <AbroadTag /> : null}
    </div>
  );
}
