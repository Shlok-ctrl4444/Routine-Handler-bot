const PATHS = {
  chat: 'M4 5.5h16v11H11l-4.5 3.5v-3.5H4z',
  routine: 'M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17zM12 7.5V12l3 2',
  memories: 'M12 5.5c-1-2-5-2-5.5.7C4 6.7 3.300 9.500 4.700 11.200 3.300 13.300 4.300 16.300 6.600 16.700 7.200 19.500 11 20 12 17.700zM12 5.500c1-2 5-2 5.500.7 2.500.5 3.200 3.300 1.800 5 1.400 2.100.4 5.100-1.900 5.500-.6 2.800-4.400 3.300-5.400 1M8.500 10.500c1.200 0 2 .6 2 1.800M15.500 10.500c-1.200 0-2 .6-2 1.800',
  phone: 'M7.5 3h9v18h-9zM11 18h2',
  new: 'M12 5v14M5 12h14',
  mic: 'M12 3.5a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0v-5a3 3 0 0 1 3-3zM5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3',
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

/** The microphone, or moving bars while it listens. */
export function MicIcon({ on }: { on: boolean }) {
  if (!on) return <Icon name="mic" />;
  return (
    <span className="bars" aria-hidden="true">
      <i />
      <i />
      <i />
      <i />
    </span>
  );
}
