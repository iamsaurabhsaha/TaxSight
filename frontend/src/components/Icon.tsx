const shapes = {
  chat: "M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6 4V6a2 2 0 0 1 2-2ZM8 9h8M8 13h5",
  dashboard: "M3 3h7v9H3zM14 3h7v5h-7zM3 16h7v5H3zM14 12h7v9h-7z",
  profile: "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2",
  documents: "M3 6a2 2 0 0 1 2-2h5l3 3h6a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18",
  savings: "M12 3c1 6 3 8 9 9-6 1-8 3-9 9-1-6-3-8-9-9 6-1 8-3 9-9ZM19 2v5M16.5 4.5h5",
  estimate: "M6 2h12a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2ZM8 6h8v3H8zM8 14h.1M12 14h.1M16 14h.1M8 18h.1M12 18h.1M16 18h.1",
  whatif: "M3 7h17l-4-4M21 17H4l4 4",
  settings: "M12 2 3 6v5c0 5 4 9 9 11 5-2 9-6 9-11V6zM8 12l3 3 5-6",
  send: "M12 20V4M5 11l7-7 7 7",
  clip: "m21 10-9.6 9.6a6 6 0 0 1-8.5-8.5l9.5-9.5a4 4 0 0 1 5.7 5.7l-9.5 9.5a2 2 0 0 1-2.8-2.8L15 5",
  down: "m6 9 6 6 6-6",
  check: "m4 12 5 5L20 6",
  arrow: "M4 12h16m-7-7 7 7-7 7",
  list: "M9 6h12M9 12h12M9 18h12M3 6h1M3 12h1M3 18h1",
  clear: "M4 10a8 8 0 1 1 1 7M4 4v6h6",
};
export function Icon({ name, size = 19 }: { name: keyof typeof shapes; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={shapes[name]} />
  </svg>;
}
