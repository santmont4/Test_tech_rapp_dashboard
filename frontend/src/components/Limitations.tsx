import { useState } from "react";

/** Aviso visible de las limitaciones de los datos. */
export function Limitations() {
  const [open, setOpen] = useState(true);
  if (!open) {
    return (
      <button className="link-button limitations-toggle" onClick={() => setOpen(true)}>
        Ver limitaciones de los datos
      </button>
    );
  }
  return (
    <aside className="notice" aria-label="Limitaciones de los datos">
      <p>
        <strong>Ten en cuenta:</strong> el monitor no registra datos de madrugada (cerca de 00:06 a
        06:11) y a veces tiene cortes breves. Esos huecos se marcan en gris y no se rellenan. La
        métrica «tiendas visibles» viene de un monitoreo sintético y su definición exacta no está
        confirmada. No hay detalle por tienda, ciudad ni vertical.
      </p>
      <button className="link-button" onClick={() => setOpen(false)} aria-label="Ocultar aviso">
        Ocultar
      </button>
    </aside>
  );
}
