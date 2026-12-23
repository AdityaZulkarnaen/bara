export const defaultColors = ["#394952", "#ffce62", "#ff8737", "#f64626"];
export const ranges = ["0", "1–3", "4–9", "10+"];
export function level(count: number) {
  return count >= 10 ? 3 : count >= 4 ? 2 : count > 0 ? 1 : 0;
}
