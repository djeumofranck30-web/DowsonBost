import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import type { AnalysisJob } from "../api/types";
import { msg, t } from "../i18n";
import { useAuth } from "../auth/AuthContext";
import { waitingOfferOf } from "../lib/waitingOffer";
import type { BackState } from "./BackToOffer";
import { Icon, type IconName } from "./Icon";
import { isActive } from "./JobProgress";

interface Notice {
  key: string;
  icon: IconName;
  text: string;
  action: string;
  to: string;
  state?: BackState;
}

const VISIBLE_MS = 8000;

/** Tells what has just arrived, on whichever page the person is. */
export function Notices({ unread, job }: { unread?: Record<string, number>; job?: AnalysisJob | null }) {
  const [notices, setNotices] = useState<Notice[]>([]);
  const before = useRef<{ unread?: Record<string, number>; job?: AnalysisJob | null }>({});
  const { pathname, state } = useLocation();
  const told = Boolean((state as BackState | null)?.analysed); // the page already says that the analysis is over
  const { user } = useAuth();

  const show = (notice: Notice) => setNotices((list) => [...list.filter((n) => n.key !== notice.key), notice]);
  const hide = (key: string) => setNotices((list) => list.filter((n) => n.key !== key));

  useEffect(() => {
    const last = before.current;
    before.current = { unread, job };
    if (last.unread && unread) {
      const grown = Object.keys(unread).find((to) => unread[to] > (last.unread?.[to] ?? 0) && to !== pathname);
      if (grown) show({ key: "message", icon: "chat", text: msg("Nouveau message"), action: msg("Lire"), to: grown });
    }
    if (job && isActive(last.job) && job.id === last.job?.id && job.status === "completed" && job.analysis_id && !told && !pathname.startsWith("/analyse")) {
      const offer = waitingOfferOf(user?.id);
      const text = msg("Votre analyse est terminée.");
      if (offer?.job === job.id) {
        show({ key: "analysis", icon: "scan", text, action: msg("Revenir à mon offre"), to: offer.path, state: { analysed: true, analysisId: job.analysis_id } });
      } else {
        show({ key: "analysis", icon: "scan", text, action: msg("Voir les offres"), to: `/analyse/${job.analysis_id}` });
      }
    }
  }, [unread, job, pathname, user, told]);

  return (
    <div className="notices" role="status">
      {notices.map((notice) => (
        <NoticeCard key={notice.key} notice={notice} onClose={() => hide(notice.key)} />
      ))}
    </div>
  );
}

function NoticeCard({ notice, onClose }: { notice: Notice; onClose: () => void }) {
  const close = useRef(onClose);
  close.current = onClose;
  const [held, setHeld] = useState(false); // under the mouse or the keyboard: it stays
  useEffect(() => {
    if (held) return;
    const timer = setTimeout(() => close.current(), VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [notice, held]);
  return (
    <div
      className="notice"
      onMouseEnter={() => setHeld(true)}
      onMouseLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)}
      onBlur={() => setHeld(false)}
    >
      <Icon name={notice.icon} />
      <span>{t(notice.text)}</span>
      <Link to={notice.to} state={notice.state} onClick={onClose}>
        {t(notice.action)}
      </Link>
      <button type="button" aria-label={t("Fermer")} onClick={onClose}>
        <Icon name="close" size={16} />
      </button>
    </div>
  );
}
