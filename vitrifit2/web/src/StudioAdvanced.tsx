import { useEffect, useRef } from "react";

/** Native disclosure with focus preserved when a tool is selected or dismissed. */
export default function StudioAdvanced<T extends string>({ tools, activeTab, onSelect }: {
  tools: { tab: T; label: string }[]; activeTab: T; onSelect: (tab: T) => void;
}) {
  const disclosure = useRef<HTMLDetailsElement>(null);
  const summary = useRef<HTMLElement>(null);
  const active = tools.find(tool => tool.tab === activeTab);
  function close(restoreFocus = false) {
    if (disclosure.current) disclosure.current.open = false;
    if (restoreFocus) summary.current?.focus();
  }
  useEffect(() => {
    function dismiss(event: PointerEvent) {
      if (event.target instanceof Node && !disclosure.current?.contains(event.target)) {
        // Keep focus on the outside control the user is activating.
        if (disclosure.current) disclosure.current.open = false;
      }
    }
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, []);
  return <details ref={disclosure} className="studio-advanced"
    onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) close(); }}
    onKeyDown={event => {
      if (event.key === "Escape" && disclosure.current?.open) {
        event.preventDefault(); event.stopPropagation(); close(true);
      }
    }}>
    <summary ref={summary} className={active ? "active" : undefined}
      aria-label={active ? `Advanced, current tool: ${active.label}` : "Advanced"}>Advanced</summary>
    <div className="studio-advanced-menu">{tools.map(tool =>
      <button key={tool.tab} className={"studio-tool " + (activeTab === tool.tab ? "active" : "")}
        aria-current={activeTab === tool.tab ? "page" : undefined}
        onClick={() => { close(true); onSelect(tool.tab); }}>{tool.label}</button>
    )}</div>
  </details>;
}
