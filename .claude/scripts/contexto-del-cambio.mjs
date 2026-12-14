#!/usr/bin/env node
// Resume un cambio para quien lo revisa o lo documenta: archivos, simbolos tocados,
// sus pruebas, quien los usa y las reglas que ya se comprueban con codigo.
// Asi el subagente no gasta 30+ llamadas a herramientas en averiguarlo.
//
//   node .claude/scripts/contexto-del-cambio.mjs            -> main contra el arbol de trabajo
//   node .claude/scripts/contexto-del-cambio.mjs <base>     -> <base> contra el arbol de trabajo
//   node .claude/scripts/contexto-del-cambio.mjs <base> <head>  -> solo commits (<base>...<head>)
//   node .claude/scripts/contexto-del-cambio.mjs --probar   -> autocomprobacion
//
// Sin acentos a proposito, como los hooks: la consola de Windows los rompe.

import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, basename } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';

const MAX_LIST = 5; // pruebas y usos por simbolo: mas que eso no cambia la lectura
const MIN_NAME = 4; // nombres mas cortos (`id`, `ms`) dan demasiados falsos usos en git grep

// --- Simbolos por lenguaje ------------------------------------------------------

const PY_DEF = /^(\s*)(?:async\s+)?(def|class)\s+(\w+)/;
const PY_CONST = /^([A-Z][A-Z0-9_]*)\s*(?::[^=]+)?=/;
const TS_DECL =
  /^(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:async\s+)?(?:function\*?|const|let|class|type|interface|enum)\s+([A-Za-z_$][\w$]*)/;
const SQL_DECL =
  /^\s*(?:create\s+(?:or\s+replace\s+)?(?:function|table|policy|view|trigger|type|index)|alter\s+table)\s+(?:if\s+(?:not\s+)?exists\s+)?(?:"?(\w+)"?\.)?"?(\w+)"?/i;

const indentOf = (line) => line.match(/^\s*/)[0].length;

/** Nombre del simbolo que contiene la linea `n` (1-based) de un archivo Python. */
function pySymbolAt(lines, n) {
  const line = lines[n - 1] ?? '';
  if (!line.trim()) return null;
  const own = line.match(PY_DEF);
  let limit = own ? own[1].length : indentOf(line);
  const chain = own ? [own[3]] : [];
  for (let i = n - 2; i >= 0 && limit > 0; i--) {
    const m = lines[i].match(PY_DEF);
    if (m && m[1].length < limit) {
      chain.unshift(m[3]);
      limit = m[1].length;
    } else if (lines[i].trim() && indentOf(lines[i]) < limit && !m) {
      limit = indentOf(lines[i]); // bloque if/with de nivel de modulo
    }
  }
  if (chain.length) return chain.join('.');
  const c = line.match(PY_CONST);
  return c ? c[1] : '(modulo: imports y nivel superior)';
}

/** Ultima declaracion de nivel superior en o antes de la linea `n`. */
function lastDeclAt(lines, n, re, pick) {
  for (let i = n - 1; i >= 0; i--) {
    const m = lines[i].match(re);
    if (m) return pick(m);
  }
  return '(modulo: imports y nivel superior)';
}

function symbolAt(path, lines, n) {
  if (path.endsWith('.py')) return pySymbolAt(lines, n);
  if (/\.(m?[jt]sx?)$/.test(path)) return lastDeclAt(lines, n, TS_DECL, (m) => m[1]);
  if (path.endsWith('.sql')) return lastDeclAt(lines, n, SQL_DECL, (m) => (m[1] ? `${m[1]}.${m[2]}` : m[2]));
  return null;
}

// --- Rangos de lineas nuevas a partir de `git diff -U0` --------------------------

/** Lineas agregadas o cambiadas (numeros del archivo nuevo) y su texto. */
function parseHunks(diff) {
  const added = [];
  const text = [];
  let next = 0;
  for (const line of diff.split('\n')) {
    const h = line.match(/^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (h) next = Number(h[1]);
    else if (line.startsWith('+') && !line.startsWith('+++')) {
      added.push(next++);
      text.push(line.slice(1));
    }
  }
  return { added, text: text.join('\n') };
}

// --- Autocomprobacion -------------------------------------------------------------

if (process.argv[2] === '--probar') {
  const py = [
    'import os',
    'LIMIT: int = 3',
    'class Cam:',
    '    def move(self):',
    '        x = 1',
    '',
    'def free():',
    '    return 2',
  ];
  assert.equal(pySymbolAt(py, 1), '(modulo: imports y nivel superior)');
  assert.equal(pySymbolAt(py, 2), 'LIMIT');
  assert.equal(pySymbolAt(py, 5), 'Cam.move');
  assert.equal(pySymbolAt(py, 4), 'Cam.move');
  assert.equal(pySymbolAt(py, 6), null);
  assert.equal(pySymbolAt(py, 8), 'free');
  const ts = ["import 'server-only';", 'export async function signIn() {', '  return 1;', '}'];
  assert.equal(symbolAt('a.ts', ts, 3), 'signIn');
  assert.equal(symbolAt('a.ts', ts, 1), '(modulo: imports y nivel superior)');
  const sql = ['create or replace function public.save_client(p uuid)', 'returns void as $$', 'begin end $$;'];
  assert.equal(symbolAt('m.sql', sql, 3), 'public.save_client');
  const hunks = parseHunks('@@ -3,0 +4,2 @@\n+a\n+b\n@@ -9 +11 @@\n-x\n+y');
  assert.deepEqual(hunks.added, [4, 5, 11]);
  assert.equal(hunks.text, 'a\nb\ny');
  console.log('contexto-del-cambio: autocomprobacion en verde');
  process.exit(0);
}

// --- Cambio a resumir -------------------------------------------------------------

const git = (args) => execFileSync('git', args, { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
const root = git(['rev-parse', '--show-toplevel']).trim();
process.chdir(root);

const [base = 'main', head] = process.argv.slice(2);
const mergeBase = git(['merge-base', base, head ?? 'HEAD']).trim();
const range = head ? [mergeBase, head] : [mergeBase];

const files = new Map(); // ruta -> { status, plus, minus }
for (const l of git(['diff', '--name-status', '-M', ...range]).split('\n').filter(Boolean)) {
  const parts = l.split('\t');
  files.set(parts.at(-1), { status: parts[0][0], plus: 0, minus: 0 });
}
for (const l of git(['diff', '--numstat', '-M', ...range]).split('\n').filter(Boolean)) {
  const [plus, minus, ...rest] = l.split('\t');
  // Renombres: `a/{x => y}/b` o `x => y` -> ruta nueva.
  const path = rest.join('\t').replace(/\{[^}]* => ([^}]*)\}/, '$1').replace(/^.* => /, '').replace('//', '/');
  if (files.has(path)) Object.assign(files.get(path), { plus: Number(plus) || 0, minus: Number(minus) || 0 });
}
if (!head) {
  for (const p of git(['ls-files', '--others', '--exclude-standard']).split('\n').filter(Boolean)) {
    const n = readFileSync(p, 'utf8').split('\n').length;
    files.set(p, { status: 'A', plus: n, minus: 0, untracked: true });
  }
}

const read = (p) => (head ? git(['show', `${head}:${p}`]) : readFileSync(p, 'utf8'));
const isTest = (p) => /(^|\/)tests?\//.test(p) || /\.test\.[jt]sx?$/.test(p);
// Generado por una herramienta (shadcn/ui, `supabase gen types`, lockfile): no se revisa ni se documenta a mano.
const isGenerated = (p) => /^apps\/web\/src\/components\/ui\/|database\.types\.ts$|pnpm-lock\.yaml$/.test(p);
const isSource = (p) =>
  /^(worker\/src|apps\/web\/src|supabase\/migrations)\//.test(p) && /\.(py|tsx?|sql)$/.test(p) && !isGenerated(p);
const isCode = (p) => /\.(py|m?[jt]sx?|sql)$/.test(p) && !isGenerated(p);

/** Rutas de pruebas y de codigo donde buscar usos, segun la zona del archivo. */
function zoneOf(p) {
  if (p.startsWith('worker/')) return { tests: ['worker/tests'], src: ['worker/src', 'worker/scripts'] };
  if (p.startsWith('apps/web/')) return { tests: ['apps/web/src/**/*.test.ts', 'apps/web/src/**/*.test.tsx'], src: ['apps/web/src'] };
  if (p.startsWith('supabase/')) return { tests: ['supabase/tests'], src: ['supabase/migrations', 'apps/web/src', 'worker/src'] };
  return null;
}

/** `git grep -o -w` de varios nombres a la vez -> nombre => [archivos]. */
function grepNames(names, paths, exclude) {
  const out = new Map(names.map((n) => [n, new Set()]));
  if (!names.length) return out;
  const args = ['grep', '-o', '-w', '-I', ...(head ? [] : ['--untracked'])];
  for (const n of names) args.push('-e', n);
  if (head) args.push(head);
  args.push('--', ...paths);
  const r = spawnSync('git', args, { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
  for (const l of (r.stdout ?? '').split('\n').filter(Boolean)) {
    const parts = l.split(':');
    const name = parts.pop();
    const file = parts.join(':').replace(head ? `${head}:` : '', '');
    if (file !== exclude && isCode(file) && out.has(name)) out.get(name).add(file);
  }
  return out;
}

// --- Reglas que ya revisa el hook, ahora tambien sobre lo que escribio una persona -

const hook = join(dirname(fileURLToPath(import.meta.url)), '..', 'hooks', 'check-reglas.mjs');
function hookProblems(p, addedText) {
  if (head || !existsSync(hook)) return [];
  const input = JSON.stringify({ tool_name: 'Write', tool_input: { file_path: join(root, p), content: addedText } });
  const r = spawnSync(process.execPath, [hook, 'post'], { input, encoding: 'utf8' });
  if (r.status !== 2) return [];
  return r.stderr.split('\n').filter((l) => l.startsWith('- [')).map((l) => l.slice(2));
}

// --- Informe ----------------------------------------------------------------------

const out = [];
const short = mergeBase.slice(0, 7);
out.push(`# Contexto del cambio: ${base} (${short}) -> ${head ?? 'arbol de trabajo, con lo no commiteado'}`, '');
out.push(`## Archivos (${files.size})`, '');
const statusName = { A: 'nuevo', M: 'cambiado', D: 'borrado', R: 'renombrado' };
for (const [p, f] of [...files].sort()) {
  const notes = [f.untracked && 'sin seguimiento en git', isGenerated(p) && 'generado, no se revisa'].filter(Boolean);
  out.push(`- ${p}: ${statusName[f.status] ?? f.status}${notes.length ? ` (${notes.join(', ')})` : ''}, +${f.plus} -${f.minus}`);
}

const problems = [];
const symbolSections = [];
for (const [p, f] of [...files].sort()) {
  if (f.status === 'D' || !isSource(p) || isTest(p)) continue;
  const content = read(p);
  const lines = content.split('\n');
  const { added, text } = f.untracked
    ? { added: lines.map((_, i) => i + 1), text: content }
    : parseHunks(git(['diff', '-U0', '-M', ...range, '--', p]));
  for (const msg of hookProblems(p, text)) problems.push(`${p}: ${msg}`);

  // En un archivo nuevo, "imports cambiados" no dice nada: todo es nuevo.
  const symbols = [...new Set(added.map((n) => symbolAt(p, lines, n)).filter(Boolean))].filter(
    (s) => f.status !== 'A' || !s.startsWith('('),
  );
  if (!symbols.length) continue;
  // Para buscar usos sirve el ultimo tramo (`Cam.move` -> `move`) y el nombre de la tabla o funcion SQL.
  const leaf = (s) => (s.startsWith('(') ? null : s.split('.').at(-1));
  const names = [...new Set(symbols.map(leaf).filter((n) => n && n.length >= MIN_NAME))];
  const zone = zoneOf(p);
  const tests = zone ? grepNames(names, zone.tests, p) : new Map();
  const users = zone ? grepNames(names, zone.src, p) : new Map();
  const list = (set) => {
    const a = [...(set ?? [])].sort();
    return a.length ? a.slice(0, MAX_LIST).join(', ') + (a.length > MAX_LIST ? ` y ${a.length - MAX_LIST} mas` : '') : 'ninguno';
  };

  symbolSections.push(`### ${p}`, '');
  for (const s of symbols) {
    const n = leaf(s);
    if (!n || n.length < MIN_NAME) {
      symbolSections.push(`- \`${s}\``);
      continue;
    }
    const testFiles = [...(tests.get(n) ?? [])].filter(isTest);
    symbolSections.push(`- \`${s}\` · pruebas: ${list(testFiles)} · lo usan: ${list(users.get(n))}`);
  }
  symbolSections.push('');
}

out.push('', '## Simbolos tocados', '');
out.push('Cada simbolo con una linea nueva o cambiada (codigo, docstring o comentario), las pruebas que lo nombran y los archivos de codigo que lo usan. Busqueda por nombre: puede haber falsos usos de nombres comunes.', '');
out.push(...(symbolSections.length ? symbolSections : ['Ninguno: el cambio no toca codigo de worker/src, apps/web/src ni supabase/migrations.', '']));

out.push('## Reglas que ya se comprueban con codigo', '');
out.push(
  head
    ? '- `check-reglas.mjs`: no se corrio (solo revisa el arbol de trabajo; sin <head> se revisa).'
    : problems.length
      ? `- \`check-reglas.mjs\` sobre las lineas nuevas encontro:\n${problems.map((x) => `  - ${x}`).join('\n')}`
      : '- `check-reglas.mjs` sobre las lineas nuevas: sin problemas (dominio puro, steps sin adapters, server-only, Lucide, clave secreta, limites de app/, version de prompts, sin citas, barrera del seed).',
);
out.push(
  '- `pnpm lint` (y el CI) comprueba con import-linter y dependency-cruiser: capas del worker, dominio puro, modulos solo por `api.py` o `index.ts`/`index.server.ts`, `app/` solo por esos dos, `ui/` y `hooks/` sin `index.server.ts`, `lib/` sin `modules/`, sin Lucide. No hace falta revisarlo a mano.',
);

process.stdout.write(out.join('\n') + '\n');
