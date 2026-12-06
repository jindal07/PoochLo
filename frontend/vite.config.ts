import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'
import { viteStaticCopy } from 'vite-plugin-static-copy'
import { ICONS } from './src/theme/icons.ts'

// Builds the Material Symbols request from the icon list, so the browser
// downloads a few kilobytes of glyphs instead of the whole icon font.
function materialSymbols(): Plugin {
  const names = [...ICONS].sort().join(',')
  const href =
    'https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@24,400,0..1,0' +
    `&icon_names=${names}&display=block`
  return {
    name: 'poochlo-material-symbols',
    transformIndexHtml: () => [{ tag: 'link', attrs: { rel: 'stylesheet', href }, injectTo: 'head' }],
  }
}

export default defineConfig({
  plugins: [
    react(),
    materialSymbols(),
    // Silero VAD: the model, its audio worklet and the ONNX WebAssembly runtime, served from /vad/.
    viteStaticCopy({
      targets: [
        { src: 'node_modules/@ricky0123/vad-web/dist/silero_vad_v5.onnx', dest: 'vad', rename: { stripBase: true } },
        { src: 'node_modules/@ricky0123/vad-web/dist/vad.worklet.bundle.min.js', dest: 'vad', rename: { stripBase: true } },
        { src: 'node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm', dest: 'vad', rename: { stripBase: true } },
        { src: 'node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.mjs', dest: 'vad', rename: { stripBase: true } },
      ],
    }),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg'],
      workbox: {
        // The speech detector's files are large (the WebAssembly runtime is about 15 MB), so they are
        // not downloaded at install. They are cached the first time a session uses them.
        globIgnores: ['**/vad/**'],
        // The gateway's own pages (the trial's manuals at /api/docs/…) must reach the server, not the cached app shell.
        navigateFallbackDenylist: [/^\/api\//, /^\/ws\//],
        runtimeCaching: [
          {
            urlPattern: ({ url }) => url.pathname.startsWith('/vad/'),
            handler: 'CacheFirst',
            options: { cacheName: 'poochlo-vad', expiration: { maxEntries: 8 } },
          },
        ],
      },
      manifest: {
        name: 'PoochLo',
        short_name: 'PoochLo',
        description: 'Kuch bhi doubt ho, bas pooch lo. A voice agent for plant maintenance technicians.',
        theme_color: '#FFD600',
        background_color: '#FFFFFF',
        display: 'standalone',
        orientation: 'any',
        start_url: '/',
        icons: [
          { src: 'icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: 'icon-512.png', sizes: '512x512', type: 'image/png' },
          { src: 'icon-maskable-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      },
    }),
  ],
})
