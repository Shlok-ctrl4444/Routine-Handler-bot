import { createRoot } from 'react-dom/client';
import { Chat } from './chat/Chat';
import { isPopup, phone } from './phone/phone';
import { Popup } from './phone/Popup';
import './style.css';

if (phone) document.documentElement.classList.add('phone');
createRoot(document.getElementById('root')!).render(isPopup ? <Popup /> : <Chat />);
