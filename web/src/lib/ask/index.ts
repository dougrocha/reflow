// The only module importable from outside lib/ask/ (an ESLint rule enforces it). Server only.

export { ask, startAskOllama, statusOf } from "./ask";
export { askReady } from "./corpus";
