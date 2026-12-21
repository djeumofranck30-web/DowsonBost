import { Card } from "../components/ui";

/** Screens not yet rebuilt in React: point to the current interface meanwhile. */
export function ComingSoonPage({ title }: { title: string }) {
  return (
    <div className="page">
      <h1>{title}</h1>
      <Card>
        <p>Cet écran arrive bientôt dans la nouvelle interface.</p>
        <p>
          En attendant, il reste disponible dans <a href="/">l'interface actuelle</a>.
        </p>
      </Card>
    </div>
  );
}
