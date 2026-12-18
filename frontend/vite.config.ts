import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'
import { defineConfig } from 'vite'

export default defineConfig(({ command }) => {
  const origin = process.env.VITE_API_ORIGIN
  if (command === 'build' && process.env.VERCEL === '1' && !origin) {
    throw new Error('Set VITE_API_ORIGIN to the HTTPS backend origin before deploying to Vercel.')
  }
  if (command === 'build' && origin && (!/^https:\/\/[^/?#@]+\/?$/.test(origin)
    || ['localhost', '127.0.0.1', '[::1]'].includes(new URL(origin).hostname))) {
    throw new Error('VITE_API_ORIGIN must be a public HTTPS origin without a path.')
  }
  return {
  plugins: [react(), tailwind()],
  server: {
    strictPort: true,
    host: '127.0.0.1',
    proxy: { '/api': process.env.MEETINGMIND_API_TARGET ?? 'http://127.0.0.1:8000' },
  },
  }
})
