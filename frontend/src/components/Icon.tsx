/** Line icons, 24 × 24, drawn in the colour of the text. */
const PATHS = {
  home: "M4 11.5 12 5l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z",
  scan: "M7 3.5h7l4 4V20a.8.8 0 0 1-.8.8H7a.8.8 0 0 1-.8-.8V4.3A.8.8 0 0 1 7 3.5zM14 3.5V8h4M9 12.5h6M9 16h4",
  briefcase: "M4 8.5h16V19H4zM9 8.5V6a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2.5M4 13h16M12 12v2",
  graduate: "M2.5 9.5 12 5l9.500 4.500L12 14zM6.500 11.500V16c1.500 1.500 3.300 2.200 5.500 2.200s4-.7 5.500-2.200v-4.500M21.500 9.500v5.500",
  send: "M20.5 3.5 10.5 13.5M20.5 3.5 14.5 20.5l-4-7-7-4z",
  bell: "M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5l1.5 1.5H5zM10 20.5h4",
  chat: "M4 5.5h16v11h-8.5L7 20v-3.5H4zM8 9.5h8M8 12.5h5",
  help: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.7 9.5a2.4 2.4 0 1 1 3.4 2.2c-.7.4-1.1.8-1.1 1.8M12 16.6v.1",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20.5c.6-3.8 3.6-5.5 7.5-5.500s6.9 1.7 7.5 5.5",
  search: "M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM15.5 15.500l5 5",
  building: "M5 20.500v-16h9v16M14 9.500h5v11M3 20.500h18M8 8h3M8 11.500h3M8 15h3",
  exit: "M14 4.500H5.500v15H14M10 12h10.500M17 8.500l3.5 3.5-3.5 3.5",
  upload: "M12 15.500v-11M7.5 9 12 4.5 16.5 9M4.5 15v4.500h15V15",
  bookmark: "M6.5 4h11v16.500L12 16l-5.500 4.500z",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7.500V12l3 2",
  reply: "M9.5 6 4 11.5 9.5 17M4 11.500h10a6 6 0 0 1 6 6v1",
  close: "M6 6l12 12M18 6 6 18",
  moon: "M20 14.3A8.3 8.3 0 1 1 9.7 4a6.7 6.7 0 0 0 10.3 10.3z",
  sun: "M12 16.5a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9zM12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4",
  menu: "M4 7h16M4 12h16M4 17h16",
  headphones: "M4 16.5V12.5a8 8 0 0 1 16 0v4M4 14.5h3v6H5a1 1 0 0 1-1-1zM20 14.5h-3v6h2a1 1 0 0 0 1-1z",
  mic: "M12 15a3.5 3.5 0 0 0 3.5-3.5v-5a3.5 3.5 0 0 0-7 0v5A3.5 3.5 0 0 0 12 15zM5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3.5",
  stop: "M7 7h10v10H7z",
  play: "M8 5.5v13l10.5-6.5z",
  pause: "M8.5 5.5v13M15.5 5.5v13",
  replay: "M5 12a7 7 0 1 0 2.2-5.1M4.5 4v4h4",
  previous: "M17.5 6v12L9 12zM6.5 6v12",
  next: "M6.5 6v12L15 12zM17.5 6v12",
  eye: "M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  trend: "M4 17l5.500-5.500 4 4L20 9M15 8.500h5.500V14",
  chart: "M4 20h16M7.5 16.5v-5M12 16.5v-10M16.5 16.5v-7",
  share: "M17.5 8.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM6.5 14.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM17.5 20.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM8.7 10.8l6.600-3.600M8.7 13.2l6.600 3.600",
  check: "M5 12.5l4.5 4.5L19 7.5",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}
