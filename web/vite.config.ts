import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';

// The API (uv run uvicorn windcalc.api.app:app --port 8010) owns every calculation.
export default defineConfig({
  plugins: [react()],
  server: {host:'127.0.0.1',port:5180,strictPort:true,proxy:{'/api':'http://127.0.0.1:8010'}},
  preview: {host:'127.0.0.1',port:4180,strictPort:true,proxy:{'/api':'http://127.0.0.1:8010'}},
});
