import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config'

// 從 icon.svg 產生 PWA 圖示（192、512、maskable 512、apple-touch-icon 180）
export default defineConfig({
  preset: minimal2023Preset,
  images: ['icon.svg'],
})
