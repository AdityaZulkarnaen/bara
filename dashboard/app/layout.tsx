import "@fontsource-variable/manrope";
import "leaflet/dist/leaflet.css";
import "./style.css";
export const metadata = {
  title: "Bara · Pantauan titik panas Indonesia",
  description:
    "Peta dan tren deteksi satelit NASA FIRMS per kabupaten/kota serta prakiraan BMKG.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="id">
      <body>{children}</body>
    </html>
  );
}
