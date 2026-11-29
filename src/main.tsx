import {createRoot} from 'react-dom/client';
import App from './App.tsx';
import './index.css';

// The access key has already been turned into a private cookie by the server; keep it out of the address bar.
const url = new URL(window.location.href);
if (url.searchParams.has('key')) {
  url.searchParams.delete('key');
  window.history.replaceState(null, '', url);
}

createRoot(document.getElementById('root')!).render(<App />);
