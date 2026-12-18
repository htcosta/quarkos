// quarkos documentation and marketing site. Colours are not written here: design/gen-theme.py turns design/earth.py into
// src/styles/quarkos-tokens.css and tokens.json, and everything below reads those.
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import { ExpressiveCodeTheme } from '@astrojs/starlight/expressive-code';
import { readFileSync } from 'node:fs';

const tokens = JSON.parse(readFileSync(new URL('./src/styles/tokens.json', import.meta.url), 'utf8'));

// Code blocks wear the same earth palette: comments muted, strings sage, keywords clay, numbers ochre, functions slate, types fig.
function codeTheme(mode) {
  const t = tokens[mode];
  const rule = (scope, foreground, fontStyle) => ({ scope, settings: { foreground, ...(fontStyle ? { fontStyle } : {}) } });
  return new ExpressiveCodeTheme({
    name: `quarkos-${mode}`,
    type: mode,
    colors: {
      'editor.background': t.window,
      'editor.foreground': t.text,
      'editorLineNumber.foreground': t['text-muted'],
      'editor.selectionBackground': t.selection,
      'editorCursor.foreground': t.accent,
      'terminal.ansiRed': t['ansi-red'], 'terminal.ansiGreen': t['ansi-green'], 'terminal.ansiYellow': t['ansi-yellow'],
      'terminal.ansiBlue': t['ansi-blue'], 'terminal.ansiMagenta': t['ansi-magenta'], 'terminal.ansiCyan': t['ansi-cyan'],
    },
    tokenColors: [
      rule(['comment', 'punctuation.definition.comment'], t['text-muted'], 'italic'),
      rule(['string', 'string.quoted', 'punctuation.definition.string'], t.success),
      rule(['keyword', 'storage', 'storage.type', 'keyword.control', 'keyword.operator.new'], t.accent),
      rule(['constant.numeric', 'constant.language', 'constant.character', 'support.constant'], t['syntax-number']),
      rule(['entity.name.function', 'support.function', 'meta.function-call'], t.info),
      rule(['entity.name.type', 'entity.name.class', 'support.type', 'support.class', 'entity.other.attribute-name'], t['accent-2']),
      rule(['variable.parameter', 'variable.other.property', 'meta.object-literal.key'], t.text),
      rule(['entity.name.tag', 'markup.heading', 'entity.name.section'], t.accent),
      rule(['punctuation', 'meta.brace', 'keyword.operator'], t['text-muted']),
      rule(['markup.inserted'], t.success), rule(['markup.deleted'], t.error), rule(['markup.changed'], t.warning),
    ],
  });
}

export default defineConfig({
  site: 'https://quarkos.invalid',
  integrations: [
    starlight({
      title: 'quarkos',
      description: 'A lean, hardened sway workstation on Fedora bootc, defined as code.',
      logo: { light: './src/assets/wordmark-ink.svg', dark: './src/assets/wordmark-sand.svg', alt: 'quarkos', replacesTitle: true },
      favicon: '/favicon.svg',
      customCss: [
        '@fontsource-variable/inter',
        '@fontsource-variable/jetbrains-mono',
        './src/styles/quarkos-tokens.css',
        './src/styles/theme.css',
      ],
      expressiveCode: {
        themes: [codeTheme('dark'), codeTheme('light')],
        styleOverrides: { borderRadius: '10px', borderColor: 'var(--q-line)', codeFontFamily: 'var(--q-font-mono)' },
      },
      lastUpdated: false,
      pagination: true,
      sidebar: [
        { label: 'Start', items: [
          { slug: 'start/what-is-quarkos' }, { slug: 'start/install' }, { slug: 'start/first-steps' },
        ] },
        { label: 'Use', items: [
          { slug: 'use/boot-and-login' }, { slug: 'use/keys' }, { slug: 'use/programs' }, { slug: 'use/commands' }, { slug: 'use/control' },
          { slug: 'use/notifications' }, { slug: 'use/look' }, { slug: 'use/files' }, { slug: 'use/updates' }, { slug: 'use/troubleshooting' },
        ] },
        { label: 'Security', items: [
          { slug: 'security/overview' }, { slug: 'security/disk-unlock' }, { slug: 'security/network' }, { slug: 'security/usbguard' },
          { slug: 'security/browser' }, { slug: 'security/selinux' }, { slug: 'security/etc-drift' }, { slug: 'security/developer-tools' }, { slug: 'security/hardening' },
        ] },
        { label: 'Build', items: [
          { slug: 'build/building' }, { slug: 'build/procedures' }, { slug: 'build/tools' }, { slug: 'build/pipeline' }, { slug: 'build/testing' },
          { slug: 'build/verification' }, { slug: 'build/installer' }, { slug: 'build/boot-integrity' }, { slug: 'build/updates' },
        ] },
        { label: 'Design', items: [
          { slug: 'design/identity' }, { slug: 'design/palette' }, { slug: 'design/generators' },
        ] },
        { slug: 'decisions' },
      ],
    }),
  ],
});
