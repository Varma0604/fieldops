import "./styles.css";
export const metadata = { title: "FieldOps | Operations overview" };
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
