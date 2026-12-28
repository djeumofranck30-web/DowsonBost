import { useAuth } from "../auth/AuthContext";
import { MySchoolCard } from "../components/MySchool";
import { OfferSearch } from "../components/OfferSearch";
import { msg, t } from "../i18n";

/** Same names as on the server, see services/apprenticeships.py. */
export const DOMAINS = {
  sales: msg("Commerce et vente"),
  finance: msg("Gestion et finance"),
  tech: msg("Informatique"),
  office: msg("Bureau et RH"),
  communication: msg("Communication"),
  industry: msg("Industrie et maintenance"),
  building: msg("Bâtiment"),
  food: msg("Hôtellerie et restauration"),
  logistics: msg("Transport et logistique"),
  care: msg("Santé et social"),
};

/** Work-study offers. */
export function ApprenticeshipsPage() {
  const country = useAuth().user?.country || "France";
  const abroad = country !== "France"; // the server adds the internships, see services/apprenticeships.py
  return (
    <div className="page">
      <h1 data-voice="title">{abroad ? t("Alternance et stages") : t("Spécial alternance")}</h1>
      <p className="muted">
        {abroad
          ? t("Pays : {country}. Les offres en alternance et les stages réunis au même endroit : d'abord ceux déposés sur DowsonBost, puis ceux des sites carrières des entreprises. C'est gratuit pour les candidats.", { country: t(country) })
          : t("Les offres en alternance en France, réunies au même endroit : celles déposées sur DowsonBost, puis celles des sites carrières des entreprises. C'est gratuit pour les candidats.")}
      </p>
      <MySchoolCard />
      <OfferSearch
        endpoint="/apprenticeships"
        texts={["title", "place"]}
        domains={DOMAINS}
        advice={t("Essayez un autre métier, ou une région au lieu d'une ville.")}
      />
    </div>
  );
}
