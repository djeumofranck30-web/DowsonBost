import type { Travel } from "../api/types";
import { WelcomeTag } from "./Accessibility";
import { AbroadTag } from "./OpenAbroad";
import { OpeningsTag } from "./Openings";
import { t } from "../i18n";
import { TravelTag } from "./Travel";

/** The kind of contract. Said too when the offer does not give it. */
export function ContractTag({ contract }: { contract?: string }) {
  return <span className={`tag tag-flat ${contract ? "" : "tag-unknown"}`}>{contract ? t(contract) : t("Contrat non précisé")}</span>;
}

/** Under the name of an offer: the contract, the journey, how many people it hires, and whether it welcomes disabled people and people abroad. */
export function OfferTags({ offer, accessible = false, place }: { offer: { travel?: Travel | null; open_abroad?: boolean; openings?: number; contract_type?: string }; accessible?: boolean; place: string }) {
  return (
    <div className="chips">
      <ContractTag contract={offer.contract_type} />
      <TravelTag travel={offer.travel} place={place} />
      <OpeningsTag count={offer.openings} />
      {accessible ? <WelcomeTag /> : null}
      {offer.open_abroad ? <AbroadTag /> : null}
    </div>
  );
}
