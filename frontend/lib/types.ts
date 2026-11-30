export type User = { id: number; display_name: string; email: string; role: "user" | "admin";
  email_verified: boolean; marketing_opt_in: boolean; created_at: string | null };

export type Option = { value: string; label: string };

export type MatchT = { id: number; home: string; away: string; label: string; home_logo: string | null;
  away_logo: string | null; kickoff_at: string | null; kickoff_local: string; status: string;
  home_score: number | null; away_score: number | null };

export type QuestionT = {
  id: number; position: number | null; statement: string;
  answer_type: "yes_no" | "choice" | "number" | "score" | "player";
  options: Option[] | null; points: number; rule_text: string; lock_at: string | null; lock_local: string;
  seconds_to_lock: number | null; state: "aberta" | "travada" | "corrigida" | "pendente" | "anulada";
  state_label: string; matches: MatchT[]; min?: number | null; max?: number | null;
  home?: string | null; away?: string | null;
  my_answer?: Record<string, unknown> | null; my_answer_display?: string; my_points?: number | null;
  my_correct?: boolean | null; correct_display?: string | null; void_reason?: string | null;
};

export type RoundT = { id: number; number: number; status: string; status_label: string;
  first_kickoff: string | null; first_kickoff_local: string; seconds_to_first_kickoff: number | null };

export type RoundPayload = { round: RoundT | null; questions: QuestionT[]; answered?: number;
  my_points?: number | null; my_rank?: number | null };

export type PlayerT = { id: number; name: string; team: string | null; position: string | null;
  photo_url: string | null; active: boolean };
