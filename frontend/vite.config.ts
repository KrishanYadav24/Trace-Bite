import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

const target = process.env.TRACE_BITE_API_TARGET ?? 'http://127.0.0.1:8000';
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: Object.fromEntries(['/api', '/health', '/docs', '/openapi.json'].map(path => [path, target])) },
});
