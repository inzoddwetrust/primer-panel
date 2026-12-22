import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// The page of the review: the Panel itself with its API answered from the
// fixtures of the probe of the look, every file by a relative address -- it
// is opened from wherever it is put.
export default defineConfig({
  root: import.meta.dirname,
  base: './',
  plugins: [vue()],
  build: { target: 'es2022', sourcemap: false, outDir: '.dist', emptyOutDir: true },
})
