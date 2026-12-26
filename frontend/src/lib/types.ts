export type User = {
  id: number;
  email: string;
  name: string;
  role: "fan" | "admin";
};

export type AuthResponse = {
  access_token: string;
  token_type: "bearer";
  user: User;
};

export type Score = {
  innings: number;
  runs: number;
  wickets: number;
  legal_balls: number;
  overs: string;
  run_rate: number;
};

export type Match = {
  id: string;
  home_team: string;
  away_team: string;
  status: string;
  score: Score;
};

export type Ball = {
  sequence: number;
  innings: number;
  over_number: number;
  ball_number: number;
  batter: string;
  bowler: string;
  runs_off_bat: number;
  extras: number;
  total_runs: number;
  wickets: number;
  delivery_type: string;
  is_legal: boolean;
  commentary: string | null;
  created_at: string;
};

export type ChatMessage = {
  id: number;
  match_id: string;
  user_id: number;
  name: string;
  message: string;
  created_at: string;
};

export type CommentaryEvent = {
  sequence: number;
  commentary: string;
};

export type MatchSocketEvent =
  | { type: "ball"; data: Ball }
  | { type: "chat"; data: ChatMessage }
  | { type: "commentary"; data: CommentaryEvent };

export type PredictionBucket = "0-5" | "6-10" | "11+";

export type Prediction = {
  id: number;
  match_id: string;
  innings: number;
  over: number;
  bucket: PredictionBucket;
  locked: boolean;
  score: number | null;
};

export type LeaderboardEntry = {
  user_id: number;
  name: string;
  points: number;
};

export type AskResponse = {
  answer: string;
  available: boolean;
};

export type InningsSummary = {
  match_id: string;
  innings: number;
  status: "generating" | "available" | "unavailable" | "error";
  highlights: string[] | null;
};
