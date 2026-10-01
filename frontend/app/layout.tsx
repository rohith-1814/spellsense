import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SpellSense AI",
  description: "Personal AI spelling assistant"
};

export default function RootLayout({children}:{children:React.ReactNode}) {
  return <html lang="en"><body>{children}</body></html>;
}
