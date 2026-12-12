export type ChatRole = "user" | "assistant";

export type ChatMessage = {
  id: string;
  role: ChatRole;
  content: string;
  createdAt: number;
};

export type Conversation = {
  id: string;
  title: string;
  updatedAt: number;
  messages: ChatMessage[];
};

export type UserPreferences = {
  language: string;
  framework: string;
  code_style: string;
};

export type HealthResponse = {
  backend: string;
  ollama: string;
  configured_model?: string;
  model_installed?: boolean;
  installed_models?: string[];
};

export type StreamEvent =
  | { type: "token"; content: string }
  | { type: "done"; generated_tokens: number; tokens_per_second: number }
  | { type: "error"; message: string };
