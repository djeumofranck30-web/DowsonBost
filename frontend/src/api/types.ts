export interface Department {
  code: string;
  name: string;
  region?: string;
}

export interface User {
  id: number;
  full_name: string;
  email: string;
  phone?: string | null;
  created_at?: string;
  home_city?: string;
  postal_code?: string;
  country?: string;
  contract_type?: string;
  experience_level?: string;
  target_job_title?: string;
  target_sectors?: string[] | string | null;
  job_max_age_days?: number;
  search_radius_km?: number;
  geo_filter_mode?: string;
  admin_regions?: string[] | string | null;
  selected_departments?: Department[] | string | null;
  selected_cities?: string[] | string | null;
  all_cities?: boolean | number;
  selected_countries?: string[] | string | null;
  geo_by_country?: Record<string, unknown> | string | null;
  preferred_language?: string;
  work_mode?: string;
  salary_min?: number;
  daily_rate?: number;
  skills_text?: string;
  diplomas_text?: string;
  experiences_text?: string;
  portfolio_url?: string;
  is_admin?: boolean | number;
}

export interface AnalysisSummary {
  id: number;
  created_at: string;
  target_job_title: string | null;
  jobs_found: number | null;
  jobs_raw: number | null;
  analysis_depth: string | null;
  job_provider: string | null;
}

export interface AnalysisJob {
  id: number;
  status: string;
  created_at?: string;
  error_message?: string | null;
  analysis_id?: number | null;
  [key: string]: unknown;
}

export interface Workspace {
  profile: User;
  analyses: AnalysisSummary[];
  notifications: Record<string, unknown>;
  control_center: Record<string, number>;
  application_count: number;
  support_unread: number;
  job_accounts: Array<Record<string, unknown>>;
  hunter_configured: boolean;
  latest_job: AnalysisJob | null;
}

export interface Option {
  value: string;
  label: string;
}

export interface FormOptions {
  contract_types: string[];
  work_modes: string[];
  experience_levels: Option[];
  sectors: Option[];
  job_max_age_days: Array<{ value: number; label: string }>;
  countries: string[];
}

export interface Region {
  name: string;
  departments: Department[];
}

export interface FranceGeo {
  admin_regions: string[];
  selected_departments: Department[];
  selected_cities: string[];
  all_cities: boolean;
}
