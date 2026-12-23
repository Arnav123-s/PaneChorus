import {createRoot} from 'react-dom/client';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/600.css';
import '@fontsource/nunito/400.css';
import '@fontsource/nunito/600.css';
import '@fontsource/nunito/700.css';
import '@fontsource/nunito/800.css';
import App from './App.tsx';
import { Oops } from './components/Oops';
import './index.css';

createRoot(document.getElementById('root')!).render(<Oops><App /></Oops>);
