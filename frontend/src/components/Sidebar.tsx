export type Section = "overview" | "changes" | "compare" | "algorithms";

const ITEMS: { id: Section; label: string; icon: string }[] = [
  { id: "overview", label: "Visión general", icon: "◧" },
  { id: "changes", label: "Variaciones", icon: "⇅" },
  { id: "compare", label: "Comparativas", icon: "⇆" },
  { id: "algorithms", label: "Algoritmos", icon: "✦" },
];

export function Sidebar({
  section,
  open,
  onSelect,
  onClose,
  onChat,
}: {
  section: Section;
  open: boolean;
  onSelect: (s: Section) => void;
  onClose: () => void;
  onChat: () => void;
}) {
  return (
    <>
      {open && <div className="backdrop" onClick={onClose} aria-hidden="true" />}
      <nav className={`sidebar ${open ? "open" : ""}`} aria-label="Secciones">
        <div className="brand">
          <span className="brand-dot" aria-hidden="true" /> Tiendas visibles
          <button className="close-menu" aria-label="Cerrar menú" onClick={onClose}>
            ✕
          </button>
        </div>
        <ul>
          {ITEMS.map((item) => (
            <li key={item.id}>
              <button
                className={`nav-item ${section === item.id ? "active" : ""}`}
                aria-current={section === item.id ? "page" : undefined}
                onClick={() => onSelect(item.id)}
              >
                <span aria-hidden="true">{item.icon}</span> {item.label}
              </button>
            </li>
          ))}
          <li>
            <button className="nav-item" onClick={onChat}>
              <span aria-hidden="true">💬</span> Chat
            </button>
          </li>
        </ul>
      </nav>
    </>
  );
}
