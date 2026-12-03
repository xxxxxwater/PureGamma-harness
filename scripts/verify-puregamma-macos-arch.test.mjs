import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const checker = fileURLToPath(new URL('./verify-puregamma-macos-arch.mjs', import.meta.url))
for (const [target, runtime, matches] of [
  ['arm64', 'darwin/arm64', true],
  ['x64', 'darwin/x64', true],
  ['arm64', 'darwin/x64', false],
  ['x64', 'darwin/arm64', false],
  ['arm64', 'linux/arm64', false],
]) {
  test(`${target} ZIP containing ${runtime}`, t => {
    const app = mkdtempSync(join(tmpdir(), 'PureGamma Harness '))
    t.after(() => rmSync(app, { recursive: true, force: true }))
    const bin = join(app, 'Contents', 'MacOS')
    mkdirSync(bin, { recursive: true })
    writeFileSync(join(bin, 'PureGamma Harness'), [
      '#!/bin/sh',
      '[ "$ELECTRON_RUN_AS_NODE" = 1 ] && [ "$1" = "-p" ] || exit 2',
      `echo '${runtime}'`,
    ].join('\n') + '\n', { mode: 0o755 })

    const result = spawnSync(process.execPath, [checker, app, target], { encoding: 'utf8' })
    assert.equal(result.status, matches ? 0 : 1, result.stderr)
    if (!matches) assert.ok(result.stderr.includes(`Expected darwin/${target} in ${app}, got ${runtime}`))
  })
}
