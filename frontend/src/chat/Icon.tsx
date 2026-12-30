const PATHS = {
  chat: 'M4 5.5h16v11H11l-4.5 3.5v-3.5H4z',
  routine: 'M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17zM12 7.5V12l3 2',
  memories: 'M12 5.5c-1-2-5-2-5.5.7C4 6.7 3.300 9.500 4.700 11.200 3.300 13.300 4.300 16.300 6.600 16.700 7.200 19.500 11 20 12 17.700zM12 5.500c1-2 5-2 5.500.7 2.500.5 3.200 3.300 1.800 5 1.400 2.100.4 5.100-1.900 5.500-.6 2.800-4.400 3.300-5.400 1M8.500 10.500c1.200 0 2 .6 2 1.800M15.500 10.500c-1.200 0-2 .6-2 1.800',
  phone: 'M7.5 3h9v18h-9zM11 18h2',
  hand: 'M7.500 12V6.200a1.300 1.300 0 0 1 2.600 0V11M10.100 11V4.300a1.300 1.300 0 0 1 2.600 0V11M12.700 11V5.200a1.300 1.300 0 0 1 2.600 0V12M15.300 12V7.700a1.300 1.300 0 0 1 2.600 0V15c0 3.500-2.300 5.500-5.400 5.500-2.500 0-3.800-1-5-3L4.300 13.700a1.300 1.300 0 0 1 2.200-1.400l1 1.500',
  new: 'M12 5v14M5 12h14',
  wave: 'M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4',
  person: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.500 20c.8-3.600 3.800-5.500 7.500-5.500s6.700 1.900 7.500 5.500',
  torch: 'M7 3h10v3.500l-2.500 3.500v10a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1V10L7 6.500zM7 6.500h10M12 13v2',
  timer: 'M12 21a7.500 7.500 0 1 0 0-15 7.500 7.500 0 0 0 0 15zM12 10v3.500M9.500 3h5M12 3v3',
  next: 'M5 12h13M13 6.500l5.500 5.500-5.500 5.500',
  chip: 'M7 7h10v10H7zM10 3.500V7M14 3.500V7M10 17v3.500M14 17v3.500M3.500 10H7M3.500 14H7M17 10h3.500M17 14h3.500',
  send: 'M12 19.5V5M5.5 11.5L12 5l6.5 6.5',
  stop: 'M7.5 7.5h9v9h-9z',
};

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

/** The sound button, or moving bars while it listens. */
export function MicIcon({ on }: { on: boolean }) {
  if (!on) return <Icon name="wave" />;
  return (
    <span className="bars" aria-hidden="true">
      <i />
      <i />
      <i />
      <i />
    </span>
  );
}
