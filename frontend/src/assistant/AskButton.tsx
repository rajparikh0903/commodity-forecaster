import { Button } from "../components/Button.tsx";

export const ASK_BUTTON_ID = "ask-button";

export const AskButton = ({ isOpen, onClick }: { isOpen: boolean; onClick: () => void }) =>
  <Button id={ASK_BUTTON_ID} className="button ask-button" aria-expanded={isOpen} aria-controls={isOpen ? "ask-panel" : undefined} onClick={onClick}>Ask</Button>;
