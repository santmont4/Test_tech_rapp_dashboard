import type { ReactNode } from "react";
import type { ApiError } from "../api/client";

/** Estados de carga, error y vacío con frases claras; si todo está bien, muestra `children`. */
export function Status({
  loading,
  error,
  empty,
  emptyText = "No hay datos para mostrar en este rango.",
  children,
}: {
  loading: boolean;
  error: ApiError | null;
  empty?: boolean;
  emptyText?: string;
  children: ReactNode;
}) {
  if (loading) {
    return (
      <div className="status" role="status" aria-live="polite">
        <span className="spinner" aria-hidden="true" /> Cargando…
      </div>
    );
  }
  if (error) {
    return (
      <div className="status status-error" role="alert">
        <strong>No se pudieron cargar los datos.</strong> {error.message}
      </div>
    );
  }
  if (empty) return <div className="status">{emptyText}</div>;
  return <>{children}</>;
}

export function Card({
  title,
  actions,
  children,
  className = "",
}: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="card-header">
          {title && <h2 className="card-title">{title}</h2>}
          {actions && <div className="card-actions">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

/** Ícono ⓘ con explicación al pasar el mouse o enfocar con teclado. */
export function Info({ text }: { text: string }) {
  return (
    <span className="info" tabIndex={0} aria-label={text} data-tip={text}>
      ⓘ
    </span>
  );
}
