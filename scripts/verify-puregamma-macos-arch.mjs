/** Check the Electron runtime actually launched from the extracted macOS app. */
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

const [app, arch] = process.argv.slice(2)
if (!app || !['arm64', 'x64'].includes(arch)) throw new Error('Expected an app path and arm64 or x64')

const executable = join(app, 'Contents', 'MacOS', 'PureGamma Harness')
const actual = execFileSync(executable, ['-p', 'process.platform + "/" + process.arch'], {
  encoding: 'utf8',
  env: { ...process.env, ELECTRON_RUN_AS_NODE: '1' },
  timeout: 30_000,
}).trim()
const expected = `darwin/${arch}`
if (actual !== expected) throw new Error(`Expected ${expected} in ${app}, got ${actual}`)
