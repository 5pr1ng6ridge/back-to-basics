import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';
import { mockApi } from './mock-api';
const here = fileURLToPath(new URL('.', import.meta.url));
export default defineConfig({
  base: './',
  plugins: [react(), ...(process.env.MOCK === '1' ? [mockApi()] : [])],
  resolve: { alias: { '@schemas': fileURLToPath(new URL('../schemas', import.meta.url)) } },
  server: {
    port: 5173, strictPort: true, fs: { allow: [here, fileURLToPath(new URL('../schemas', import.meta.url))] },
    proxy: process.env.MOCK === '1' ? undefined : Object.fromEntries(['/api', '/health', '^/c/[^/]+/api(?:/|$)'].map(path => [path, { target: `http://127.0.0.1:${process.env.STUDY_API_PORT ?? '4517'}` }])),
  },
  test: { environment: 'node', include: ['tests/**/*.test.{ts,tsx}'] },
});
