import type { Metadata } from "next";
import "./styles.css";
export const metadata: Metadata = {
  title: "Literary Lineage",
  description: "Discover how literature travels across languages.",
};
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" data-theme="dark">
      <body>{children}</body>
    </html>
  );
}
