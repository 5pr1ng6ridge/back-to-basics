// Buttons anywhere on the desk can hand a prompt to the Claude sidebar: it opens with the text in the box, ready to send.
export const ASK_EVENT='desk:ask';
export const CHAT_DRAFT_KEY='study-chat-draft';
export function askClaude(text:string) {
  try {localStorage.setItem(CHAT_DRAFT_KEY,text);} catch {/* Storage is optional; the event still carries the text. */}
  window.dispatchEvent(new CustomEvent<string>(ASK_EVENT,{detail:text}));
}
