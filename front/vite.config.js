import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// VITE_API_BASE_URL est lue dans le .env de la racine du dépôt (contrat, §6) :
// un seul fichier de configuration pour l'API et le front.
export default defineConfig({
  plugins: [react()],
  envDir: '..',
  server: { port: 5173 },
})
