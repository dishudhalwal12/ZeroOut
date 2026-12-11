import React from 'react';
import ReactDOM from 'react-dom/client';
// Bundled local fonts (offline/CSP-safe; no external font requests):
// Inter for UI/body copy, Instrument Serif for hero KPI numbers/headlines.
import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/600.css';
import '@fontsource/inter/700.css';
import '@fontsource/instrument-serif/400.css';
import App from './App';
import './index.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
