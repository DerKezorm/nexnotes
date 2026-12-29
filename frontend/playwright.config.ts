/**
 * End-to-end, headless. The built frontend is served by the real backend, as in the container. Own data directory and
 * own ports (the backend on 8571, two stand-in sign-in providers on 8572 and 8573), so a running development server is
 * never measured.
 *
 *   npm run e2e                      build, start the backend and the stand-in, test
 */
import { defineConfig } from '@playwright/test'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

// Other ports when 8571/8572 are taken (another checkout running its own tests): NEXNOTES_E2E_PORT, ..._PROVIDER_PORT.
const PORT = Number(process.env.NEXNOTES_E2E_PORT ?? 8571)
const PROVIDER_PORT = Number(process.env.NEXNOTES_E2E_PROVIDER_PORT ?? 8572)
/** A second provider, for an account that moves from one to the other. */
const OTHER_PROVIDER_PORT = PROVIDER_PORT + 1
/** nexnotes under a name of the home network: over plain http a browser sends no `Sec-Fetch-Site` there (it does to
 * localhost), and the provider under 127.0.0.1 is another site, as a real one is. */
const HOME_NETWORK_NAME = 'nexnotes.test'

/** A fresh data directory per run. Made here and not in a global setup: the server starts first. The workers load
 * this file again and inherit the directory through the environment. */
function dataDir(): string {
  if (process.env.NEXNOTES_E2E_DATA) return process.env.NEXNOTES_E2E_DATA
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'nexnotes-e2e-'))
  process.env.NEXNOTES_E2E_DATA = dir
  return dir
}

const DATA_DIR = dataDir()
/** Where the operator's session is kept for the tests (global-setup.ts signs in once). */
export const SIGNED_IN = path.join(DATA_DIR, 'e2e-operator.json')
process.env.NEXNOTES_E2E_STATE = SIGNED_IN
process.env.NEXNOTES_E2E_PROVIDER = `http://127.0.0.1:${PROVIDER_PORT}`
process.env.NEXNOTES_E2E_OTHER_PROVIDER = `http://127.0.0.1:${OTHER_PROVIDER_PORT}`
process.env.NEXNOTES_E2E_HOME_NETWORK = `http://${HOME_NETWORK_NAME}:${PORT}`
// The project's venv on the development machines, the system Python elsewhere.
const venv = path.join('.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const python = fs.existsSync(path.join('..', 'backend', venv)) ? venv : 'python'

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: 'list',
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    headless: true,
    locale: 'en-US',
    storageState: SIGNED_IN,
    launchOptions: { args: [`--host-resolver-rules=MAP ${HOME_NETWORK_NAME} 127.0.0.1`] },
  },
  webServer: [
    {
      command: `${python} -m uvicorn app.main:app --host 127.0.0.1 --port ${PORT}`,
      cwd: path.join('..', 'backend'),
      url: `http://127.0.0.1:${PORT}/api/health`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        NEXNOTES_DATA_DIR: DATA_DIR,
        NEXNOTES_FRONTEND_DIST: path.resolve('dist'),
        NEXNOTES_DISABLE_BACKGROUND: '1',
        // The work queue runs all the same: attachments are read for their text (NOTES-11, ocr.spec.ts).
        NEXNOTES_WORK_QUEUE: '1',
        NEXNOTES_ARGON2_TIME: '1',
        NEXNOTES_ARGON2_MEMORY_KIB: '8192',
        NEXNOTES_ARGON2_PARALLELISM: '1',
        // Never GitHub from a test: port 9 refuses at once.
        NEXNOTES_UPDATE_URL: 'http://127.0.0.1:9/releases/latest',
        // The code the first account brings; global-setup.ts sends it.
        NEXNOTES_SETUP_TOKEN: 'e2e-setup-code-of-the-run',
        // Accounts start empty, as the tests expect; guide.spec.ts makes the guide by hand (NOTES-26).
        NEXNOTES_GUIDE: '0',
      },
    },
    // The stand-in sign-in providers (nexoidc.spec.ts): each signs in at once whoever POST /oidc/next named.
    ...[PROVIDER_PORT, OTHER_PROVIDER_PORT].map((port) => ({
      command: 'node e2e/fake-provider.mjs',
      url: `http://127.0.0.1:${port}/health`,
      reuseExistingServer: false,
      timeout: 20_000,
      env: { FAKE_PROVIDER_PORT: String(port) },
    })),
  ],
})
