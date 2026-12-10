// format-reminder.mjs: PostToolUse on Write|Edit; tells Claude, once per file and session, the
// project command that formats the file it wrote. Runs nothing: prettier is a project
// dependency the agent can write, so it runs through Claude's shell tool, under the person's
// permissions and the sandbox. Effect hook: it blocks nothing.
import { randomUUID } from 'node:crypto'
import { existsSync, lstatSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'

// Prettier is installed in client/, so only front-end sources are concerned.
const CLIENT_DIR = 'client'
const EXTENSIONS = new Set(['.vue', '.js', '.mjs', '.css'])
const IGNORED_DIRECTORIES = ['node_modules', 'dist']

function reportedFiles (sessionId) {
  // Files already reported in this session, kept as data in a temporary file that the agent can
  // write: only a regular file is read, a link planted there is not followed.
  const file = path.join(tmpdir(), 'claude-format-reminder-' + sessionId.replace(/[^A-Za-z0-9_-]/g, '_') + '.json')
  try {
    if (!lstatSync(file).isFile()) return { file, files: [] }
    const value = JSON.parse(readFileSync(file, 'utf8'))
    return { file, files: Array.isArray(value) ? value.filter(item => typeof item === 'string') : [] }
  } catch {
    return { file, files: [] }
  }
}

function saveReportedFiles (file, files) {
  // A new file under a random name ('wx' never opens an existing path), renamed over the old one:
  // a link planted at `file` is replaced, its target is left untouched.
  const fresh = file + '.' + randomUUID()
  writeFileSync(fresh, JSON.stringify(files), { flag: 'wx', mode: 0o600 })
  renameSync(fresh, file)
}

function isClientSource (filePath, root) {
  // The path arrives absolute, with backslashes on Windows: normalise before comparing.
  const normalized = filePath.replace(/\\/g, '/')
  const clientPrefix = path.resolve(root, CLIENT_DIR).replace(/\\/g, '/') + '/'
  if (!normalized.startsWith(clientPrefix)) return false
  const directories = normalized.slice(clientPrefix.length).split('/').slice(0, -1)
  return !directories.some(directory => IGNORED_DIRECTORIES.includes(directory))
}

try {
  const event = JSON.parse(readFileSync(0, 'utf8'))
  const filePath = event.tool_input && event.tool_input.file_path
  if (typeof filePath !== 'string' || !EXTENSIONS.has(path.extname(filePath))) process.exit(0)
  const root = String(process.env.CLAUDE_PROJECT_DIR || event.cwd)
  if (!isClientSource(filePath, root)) process.exit(0)
  // The project declares the formatter in client/package.json, read as data; nothing of the project runs.
  const manifest = path.join(root, CLIENT_DIR, 'package.json')
  if (!existsSync(manifest)) process.exit(0)
  const pkg = JSON.parse(readFileSync(manifest, 'utf8'))
  if (!pkg || !{ ...pkg.dependencies, ...pkg.devDependencies }.prettier) process.exit(0)
  const { file, files } = reportedFiles(String(event.session_id || 'unknown'))
  if (files.includes(filePath)) process.exit(0)
  saveReportedFiles(file, [...files, filePath])
  const context = 'The project formats this file type with prettier (client/.prettierrc). Command for ' + filePath +
    ': cd ' + CLIENT_DIR + ' && npx prettier --write "' + filePath + '"'
  process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext: context } }))
  process.exit(0)
} catch (error) {
  // Report without blocking: the stderr of exit code 1 stays in the log, the write already happened.
  process.stderr.write('format-reminder: ' + error.message + '\n')
  process.exit(1)
}
