import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, resolve } from 'node:path';

// Install these packages in an isolated directory passed as the first argument.
// @astryxdesign/core@0.7.19 @astryxdesign/theme-neutral@0.7.19 @astryxdesign/cli@0.7.19
// react@19.3.1 react-dom@19.3.1 daisyui@5.8.3 esbuild@0.28.2
if (!process.argv[2]) throw new Error('Supply the directory containing the prototype build dependencies.');
const dependencies = resolve(process.argv[2]);
const modules = join(dependencies, 'node_modules');
const require = createRequire(join(dependencies, 'package.json'));
const { build, transform } = require('esbuild');
const readPackageFile = (path) => readFileSync(join(modules, path), 'utf8');
const output = process.argv[3] ?? join(import.meta.dirname, 'desktop-console.html');

const lightTheme = readPackageFile('daisyui/theme/light.css');
const lightTokens = lightTheme.slice(lightTheme.indexOf('{') + 1, lightTheme.lastIndexOf('}'));
const palette = `:root {${lightTokens.replaceAll('--color-', '--daisy-')}}`;

// The inline preview grows with its contents. Keep vendor overlays on fixed limits.
const fixedViewport = (source) => source.replace(
  /\b(\d+(?:\.\d+)?)(?:vmax|vmin|[dls]?v[hb])\b/g,
  (_, amount) => `${Math.round(720 * Number(amount) / 100)}px`,
);
const componentCss = readPackageFile('@astryxdesign/core/dist/astryx.css');
const { code: css } = await transform(palette + '\n' + fixedViewport(componentCss), { loader: 'css', minify: true });
const { outputFiles: [{ text: script }] } = await build({
  entryPoints: [join(import.meta.dirname, 'desktop-console.jsx')],
  bundle: true,
  write: false,
  minify: true,
  define: { 'process.env.NODE_ENV': '"production"' },
  format: 'iife',
  target: ['safari17', 'chrome120'],
  nodePaths: [modules],
  legalComments: 'eof',
});
const licenses = ['@astryxdesign/cli/LICENSE', 'react/LICENSE', 'daisyui/LICENSE']
  .map(path => readPackageFile(path).trim());

writeFileSync(output, `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>灵动岛控制台 · Astryx</title>
<!-- Generated from desktop-console.jsx by build-desktop-console.mjs. -->
<!--
${licenses.join('\n\n')}
-->
<style>${css}</style>
</head>
<body>
<div id="root"></div>
<script>${fixedViewport(script).replace(/<\/script/gi, '<\\/script')}</script>
</body>
</html>
`);
