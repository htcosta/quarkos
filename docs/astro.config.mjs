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
        { label: 'User guide', items: [
          { slug: 'guide' }, { slug: 'guide/what-is-quarkos' }, { slug: 'guide/philosophy' }, { slug: 'guide/install' }, { slug: 'guide/first-steps' },
          { label: 'Using quarkos', items: [
            { slug: 'guide/using/boot-and-login' }, { slug: 'guide/using/keys' }, { slug: 'guide/using/programs' }, { slug: 'guide/using/commands' }, { slug: 'guide/using/control' },
            { slug: 'guide/using/notifications' }, { slug: 'guide/using/theme-switching' }, { slug: 'guide/using/wallpaper' }, { slug: 'guide/using/trash' }, { slug: 'guide/using/home-layout' },
            { slug: 'guide/using/recipes' }, { slug: 'guide/using/updates' }, { slug: 'guide/using/troubleshooting' },
          ] },
          { label: 'Security', items: [
            { slug: 'guide/security/overview' }, { slug: 'guide/security/disk-unlock' }, { slug: 'guide/security/network' }, { slug: 'guide/security/usbguard' },
            { slug: 'guide/security/browser' }, { slug: 'guide/security/selinux' }, { slug: 'guide/security/etc-drift' }, { slug: 'guide/security/developer-tools' },
          ] },
          { slug: 'guide/hardware' },
        ] },
        { label: 'Admin guide', items: [
          { slug: 'admin' }, { slug: 'admin/procedures' }, { slug: 'admin/verification' },
          { label: 'Building and testing', items: [
            { slug: 'admin/build/building' }, { slug: 'admin/build/updates' }, { slug: 'admin/build/testing' }, { slug: 'admin/build/pipeline' }, { slug: 'admin/build/tools' }, { slug: 'admin/build/installer' }, { slug: 'admin/build/bootloader-research' }, { slug: 'admin/build/boot-integrity' },
          ] },
          { label: 'Hardening records', items: [
            { slug: 'admin/hardening/services' }, { slug: 'admin/hardening/deferred' }, { slug: 'admin/hardening/test-record' }, { slug: 'admin/hardening/kernel-findings' }, { slug: 'admin/hardening/inventory' }, { slug: 'admin/hardening/hardened-malloc' },
          ] },
          { label: 'Design system', items: [
            { slug: 'admin/design/identity' }, { slug: 'admin/design/palette' }, { slug: 'admin/design/tooling' },
          ] },
          { label: 'Project history', collapsed: true, items: [{ slug: 'admin/project/current-state' }, { slug: 'admin/project/log' }, { slug: 'admin/project/archive-gnome-era' }] },
        ] },
      ],
    }),
  ],
});
