import { useState } from 'react';

const supported = 'Notification' in window;

/** Shows a Windows notification when the page is not in front. */
export function popUp(text: string) {
  if (!supported || Notification.permission !== 'granted' || (document.visibilityState === 'visible' && document.hasFocus())) return;
  const note = new Notification('Routine assistant', { body: text });
  note.onclick = () => {
    window.focus();
    note.close();
  };
}

export function PopUps() {
  const [permission, setPermission] = useState(supported ? Notification.permission : 'denied');
  if (permission === 'granted') return <p className="hint">Pop-up notifications are on.</p>;
  if (permission === 'denied') {
    return <p className="hint">Pop-up notifications are blocked in this browser. Reminders still appear in the chat.</p>;
  }
  return (
    <button onClick={async () => setPermission(await Notification.requestPermission())}>Allow pop-up notifications</button>
  );
}
