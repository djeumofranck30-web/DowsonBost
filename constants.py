"""Shared application constants."""

from __future__ import annotations

APP_NAME = "DowsonBost"
PROJECT_SLUG = "DowsonBost"

MIN_CV_TEXT_LENGTH = 50
MAX_OCR_PAGES = 5
CACHE_TTL_SECONDS = 86_400  # 24 h
TOP_MATCHING_JOBS = 30
# In the first ranking, about six skills of the CV: the candidate chose this sector.
PREFERRED_SECTOR_BONUS = 80
MATCHING_CANDIDATE_POOL = 30
# The search goes on until it has this many suitable offers, however few are then rated:
# the ranking chooses the best ones among them, not the first ones found. No AI cost.
OFFER_SEARCH_TARGET = 60
# Beyond this number, the offers of one company come after those of the others for the same job.
OFFERS_PER_COMPANY_FIRST = 3
GROQ_RATE_LIMIT_RETRY_SEC = 3.0
# Turns of the AI calls (services/ai_turns.py). Calls at once with each key, in each process.
AI_CALLS_AT_ONCE_PER_KEY = 100
# Asked to wait longer than this: the limit of the day, not of the minute.
AI_KEY_MAX_PAUSE_SEC = 90.0
# Refused this many times in a row, a key is left alone for a while.
AI_KEY_REFUSALS_BEFORE_REST = 6
AI_KEY_REST_SEC = 600.0
# Someone is waiting in front of the screen. The analyses of the queue wait longer.
AI_TURN_MAX_WAIT_SEC = 180.0
PARALLEL_MATCH_MAX_WORKERS = 12
# Groups of offers of one analysis rated at once with each key.
MATCH_CALLS_PER_KEY = 4
PARALLEL_MATCH_KEYS_PER_PROVIDER = 8
PARALLEL_MATCH_NUMBERED_KEY_MAX = 8
SEARCH_LOCATION_MAX_WORKERS = 4
# Analyses reading a CV file, or searching for offers, at once in each process.
CV_READINGS_AT_ONCE = 4
OFFER_SEARCHES_AT_ONCE = 12
SEARCH_PROVIDER_MAX_WORKERS = 10
# Once a query has offers, how long it waits for the engines still running. Their
# offers are picked up later in the search.
SEARCH_ENGINE_PATIENCE_SEC = 6.0
# Wait for these slow engines at the end, only when offers are still missing.
SEARCH_LATE_ENGINES_WAIT_SEC = 45.0
# Recruiter addresses are looked up while the AI scores; extra wait after the last score.
RECRUITER_EMAILS_EXTRA_WAIT_SEC = 5.0
GEMINI_MODELS_CACHE_TTL_SEC = 3600
CV_MATCH_TEXT_LIMIT_WITH_PROFILE = 4500
ATS_MATCH_MAX_TOKENS = 3500
# Scoring sends several offers per AI call: the instructions and the CV, the
# longest part of the prompt, are then paid once for the group.
MATCH_BATCH_MAX_OFFERS = 6
MATCH_BATCH_MAX_CHARS = 14_000
MATCH_BATCH_ATTEMPTS = 3
MATCH_JOB_DESCRIPTION_LIMIT = 5000
# Output cap, not a cost. The margin covers models that think before answering.
MATCH_SCORE_BASE_TOKENS = 2000
MATCH_SCORE_TOKENS_PER_OFFER = 260
# A second AI key is only asked when the first one is this slow.
LLM_HEDGE_DELAY_SEC = 15.0
INTERVIEW_CV_LIMIT = 9000
INTERVIEW_MAX_TOKENS = 4000
AI_CACHE_DAYS = 30
# Analyses are deleted after this period, except those with an application being followed.
ANALYSIS_RETENTION_MONTHS = 3
# Applications to companies and chats, after the last contact (CNIL: two years at most).
COMPANY_RETENTION_MONTHS = 24
# An account nobody opens any more is deleted (CNIL: two years), after an e-mail sent this many days before.
INACTIVE_ACCOUNT_MONTHS = 24
INACTIVE_WARNING_DAYS = 30
# A student stops being counted by their school this long after joining it.
SCHOOL_RETENTION_MONTHS = 24
# Or, if it is later, this long after the end of their training: they are asked about their work at 6 and 12 months.
SCHOOL_OUTCOME_MONTHS = 16
# Reports about a content, after the decision: time to complain or to go to court.
REPORT_RETENTION_MONTHS = 12
# What the administrators did (CNIL: six months to one year for this kind of log).
JOURNAL_RETENTION_MONTHS = 12
# Administration: candidates on one page, and accounts listed at once in the support chat.
CANDIDATES_PER_PAGE = 50
SUPPORT_INBOX_SIZE = 100
# New-offer alert: recent offers only, and a cap on what one run can cost.
OFFER_WATCH_MAX_AGE_DAYS = 3
OFFER_WATCH_MAX_NEW_OFFERS = 30
OFFER_WATCH_INTERVAL_HOURS = (6, 12, 24)

# Offers of companies without a closing date (services/company_offer_closing.py).
COMPANY_OFFER_MAX_DAYS = 60
COMPANY_OFFER_NOTICE_DAYS = 7

# Offers collected in advance (services/offer_store.py). A source is collected every
# few hours and still used a little longer, in case a collection fails.
OFFER_COLLECT_EVERY_HOURS = 4
OFFER_STORE_FRESH_HOURS = 12
OFFER_STORE_MAX_SEARCHES = 300
OFFER_STORE_UNUSED_SEARCH_DAYS = 14
# 30,000 offers take about 50 MB in PostgreSQL. OFFER_STORE_MAX_OFFERS in .env changes it.
OFFER_STORE_MAX_OFFERS = 80_000
# Offers read to build the first ranking, before the filters of the candidate.
OFFER_STORE_PREVIEW_ROWS = 600
# Offers read for one free search of a candidate, newest first.
OFFER_STORE_BROWSE_ROWS = 3000

# Offers rated by each kind of analysis, until the administrators change them (services/analysis_sizes.py).
ANALYSIS_DEPTH_OPTIONS = ("rapide", "standard", "etendu")
ANALYSIS_DEPTH_POOL = {"rapide": 15, "standard": 30, "etendu": 60}
# Depths no longer offered, still in the settings of candidates: the closest one left.
ANALYSIS_DEPTH_FORMER = {"complet": "etendu"}
NAV_PAGE_KEYS = ("dashboard", "analysis", "events", "support", "profile")
EVENTS_TAB_KEYS = ("applications", "history")
NAV_PAGE_ALIASES = {
    "applications": "events",
    "history": "events",
    "overview": "dashboard",
    "synthese": "dashboard",
    "diagnostic": "analysis",
}
ADMIN_PAGE_PATH = "pages/dashboard.py"
JOB_CARDS_PER_PAGE = 25
HISTORY_ROWS_PER_PAGE = 8
PROFILE_SECTION_KEYS = ("search", "accounts", "alerts", "security")
APPLICATION_CHANNEL_KEYS = ("all", "automatic", "manual")
SUPPORT_MESSAGE_MAX_LEN = 4000
PROFILE_PHOTO_MAX_UPLOAD_BYTES = 3 * 1024 * 1024
PROFILE_PHOTO_SIZE_PX = 256
PROFILE_PHOTO_SIDEBAR_PX = 64
# Logos and pictures of offers, before they are reduced. The proxy lets 12 MB through.
COMPANY_IMAGE_MAX_UPLOAD_BYTES = 10 * 1024 * 1024
COMPANY_IMAGE_MAX_PIXELS = 24_000_000
COMPANY_MAX_PHOTOS = 8
# News, testimonials and job sheets on the page of a company: for each kind.
COMPANY_MAX_POSTS = 20

PASSWORD_RESET_TOKEN_TTL_HOURS = 24
PASSWORD_RESET_CODE_LENGTH = 8
PASSWORD_RESET_CODE_TTL_SECONDS = 120
PASSWORD_RESET_CODE_MAX_ATTEMPTS = 5
PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS = 30
PASSWORD_RESET_VERIFIED_TTL_SECONDS = 300
PASSWORD_RESET_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
EMAIL_CONFIRM_CODE_TTL_SECONDS = 1800
# Two-factor authentication: wrong codes accepted per account, whatever the address of the visitor.
TWO_FACTOR_MAX_TRIES = 5
TWO_FACTOR_TRIES_WINDOW_SECONDS = 1800
TWO_FACTOR_RECOVERY_CODES = 10
# Refused logins allowed per window, for one address from one place, then for one place.
LOGIN_WINDOW_SECONDS = 900
LOGIN_MAX_FAILURES_PER_ACCOUNT = 5
LOGIN_MAX_FAILURES_PER_IP = 50
# For one address from all the places together. A place that signed in lately is not stopped by the others.
LOGIN_MAX_FAILURES_EVERYWHERE = 30
LOGIN_KNOWN_PLACE_SECONDS = 30 * 86400
# Sign-ups and password resets sent by one visitor in the same window.
PUBLIC_FORM_MAX_PER_IP = 40
# Searches of offers by a visitor without an account. High: a class shares one address.
PUBLIC_SEARCH_MAX_PER_IP = 600
# Contents reported by one visitor in the same window: each one sends e-mails.
REPORT_MAX_PER_IP = 10
# The same visitor opening the same offer or the same company page again counts as one view.
OFFER_VIEW_WINDOW_SECONDS = 1800
# CV read to fill in the profile: each reading is a paid AI call.
CV_PREFILL_WINDOW_SECONDS = 3600
CV_PREFILL_MAX_PER_USER = 5
CV_PREFILL_MAX_TOTAL = 60
CV_PREFILL_MAX_PAGES = 5
CV_PREFILL_MAX_TOKENS = 4000
ANALYSIS_JOB_POLL_SECONDS = 1
# A running analysis says every 30 s that it is alive. Silent for longer, its worker
# stopped: another one starts it again.
ANALYSIS_JOB_ALIVE_SECONDS = 30
ANALYSIS_JOB_STALE_SECONDS = 5 * 60
ANALYSIS_JOB_MAX_PDF_BYTES = 10 * 1024 * 1024


def canonical_nav_page(page: str | None) -> str | None:
    """Map a nav key or legacy alias onto the current sidebar page."""
    if page is None:
        return None
    key = str(page).strip().lower()
    if not key:
        return None
    mapped = NAV_PAGE_ALIASES.get(key, key)
    return mapped if mapped in NAV_PAGE_KEYS else None


def events_tab_for(page: str | None, *, fallback: str | None = "applications") -> str | None:
    """Return the Events sub-tab implied by a page key or alias."""
    key = str(page or "").strip().lower()
    if key in EVENTS_TAB_KEYS:
        return key
    if fallback in EVENTS_TAB_KEYS:
        return fallback
    return None
