import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import 'maplibre-gl/dist/maplibre-gl.css';
import './cwfs-base.css';
import './wind.css';
import {App} from './App';

createRoot(document.getElementById('root')!).render(<StrictMode><App/></StrictMode>);
