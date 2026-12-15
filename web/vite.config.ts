import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

// repo 根目錄（sheet_tokens.css 在這裡，dev 時要允許讀取父層）
const repoRoot = fileURLToPath(new URL('..', import.meta.url))

// theme_color 取 sheet_tokens.css 淺色的 --bg，避免在這裡再寫一次色碼
const tokens = readFileSync(new URL('../sheet_tokens.css', import.meta.url), 'utf-8')
const bgColor = /--bg:\s*([^;\s]+)/.exec(tokens)?.[1]
if (!bgColor) throw new Error('sheet_tokens.css 找不到 --bg')

export default defineConfig({
  server: { fs: { allow: [repoRoot] } },
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      manifest: {
        name: '跟譜',
        short_name: '跟譜',
        description: '吉他和弦譜，跟著播放捲動',
        lang: 'zh-Hant',
        display: 'standalone',
        start_url: '/',
        scope: '/',
        theme_color: bgColor,
        background_color: bgColor,
        icons: [
          { src: 'pwa-192x192.png', sizes: '192x192', type: 'image/png' },
          { src: 'pwa-512x512.png', sizes: '512x512', type: 'image/png' },
          { src: 'maskable-icon-512x512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
        // vite-plugin-pwa 的型別尚未收錄 share_target，但會原樣寫進 manifest
        share_target: {
          action: '/add',
          method: 'GET',
          params: { title: 'title', text: 'text', url: 'url' },
        },
      } as Record<string, unknown>,
      workbox: {
        // 只預快取 app 外殼與 sheet.html；絕不快取音檔
        globPatterns: ['**/*.{js,css,html,svg,png,ico,webmanifest}'],
        globIgnores: ['**/*.{mp3,m4a,wav,ogg,flac,aac,webm}'],
        navigateFallback: '/index.html',
        // 譜面頁與 Supabase 請求不走 navigateFallback
        navigateFallbackDenylist: [/^\/sheet\.html/, /supabase\.co/],
        // 明確不快取 Supabase Storage（私人音檔），一律直連網路
        runtimeCaching: [
          {
            urlPattern: ({ url }) => url.hostname.endsWith('.supabase.co') && url.pathname.includes('/storage/'),
            handler: 'NetworkOnly',
          },
        ],
      },
    }),
  ],
})
