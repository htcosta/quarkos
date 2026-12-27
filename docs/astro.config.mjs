// quarkos documentation and marketing site. Colours are not written here: design/gen-theme.py turns
// design/themes/iris.toml into src/styles/quarkos-tokens.css and tokens.json, and everything below
// reads those.
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import { ExpressiveCodeTheme } from '@astrojs/starlight/expressive-code';
import { readFileSync } from 'node:fs';

const tokens = JSON.parse(readFileSync(new URL('./src/styles/tokens.json', import.meta.url), 'utf8'));

// Code blocks wear the same colours as the Helix theme
// (system_files/usr/share/quarkos/themes/iris/*/helix.toml, generated from the same tokens):
// comments muted and italic, keywords fig, strings sage, numbers and constants ochre, functions
// slate, types yellow, attributes, directives and escapes cyan, plain variables and operators in
// the text colour.
function codeTheme(mode) {
  const t = tokens[mode];
  const rule = (scope, foreground, fontStyle) => ({ scope, settings: { foreground, ...(fontStyle ? { fontStyle } : {}) } });
  return new ExpressiveCodeTheme({
    name: `quarkos-${mode}`,
    type: mode,
    colors: {
      'editor.background': t.canvas,
      'editor.foreground': t.text,
      'editorLineNumber.foreground': t['text-muted'],
      'editor.selectionBackground': t.selection,
      'editorCursor.foreground': t.accent,
      'terminal.ansiRed': t['ansi-red'], 'terminal.ansiGreen': t['ansi-green'], 'terminal.ansiYellow': t['ansi-yellow'],
      'terminal.ansiBlue': t['ansi-blue'], 'terminal.ansiMagenta': t['ansi-magenta'], 'terminal.ansiCyan': t['ansi-cyan'],
    },
    tokenColors: [
      rule(['variable', 'variable.other', 'meta.object-literal.key', 'variable.other.property'], t.text),
      rule(['variable.language', 'support.variable'], t['syntax-number']),
      rule(['variable.parameter'], t.text, 'italic'),
      rule(['keyword', 'storage', 'storage.type', 'storage.modifier', 'keyword.control', 'keyword.operator.new'], t['accent-2']),
      rule(['meta.preprocessor', 'keyword.other.directive', 'punctuation.definition.directive'], t['ansi-cyan']),
      rule(['string', 'string.quoted', 'punctuation.definition.string'], t.success),
      rule(['string.regexp', 'constant.character.escape', 'constant.other.symbol'], t['ansi-cyan']),
      rule(['constant.numeric', 'constant.language', 'constant.character', 'support.constant', 'constant.other'], t['syntax-number']),
      rule(['entity.name.function', 'entity.name.command', 'support.function', 'meta.function-call'], t['ansi-blue']),
      rule(['entity.name.function.macro'], t['ansi-cyan']),
      rule(['entity.name.type', 'entity.name.class', 'entity.name.namespace', 'support.type', 'support.class', 'entity.other.inherited-class'], t['ansi-yellow']),
      rule(['entity.other.attribute-name'], t['ansi-cyan']),
      rule(['entity.name.tag'], t['accent-2']),
      rule(['entity.name.label'], t.accent),
      rule(['keyword.operator'], t.text),
      rule(['punctuation', 'meta.brace'], t['text-muted']),
      rule(['comment', 'punctuation.definition.comment'], t['text-muted'], 'italic'),
      rule(['markup.heading', 'entity.name.section'], t.accent, 'bold'),
      rule(['markup.bold'], t.text, 'bold'), rule(['markup.italic'], t.text, 'italic'),
      rule(['markup.underline.link'], t['ansi-blue'], 'underline'),
      rule(['markup.inline.raw', 'markup.raw'], t.success),
      rule(['markup.quote'], t['text-muted'], 'italic'),
      rule(['markup.inserted'], t.success), rule(['markup.deleted'], t.error), rule(['markup.changed'], t.warning),
    ],
  });
}

export default defineConfig({
  site: 'https://quarkos.org',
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
        styleOverrides: { borderRadius: '3px', borderColor: 'var(--q-line)', codeFontFamily: 'var(--q-font-mono)' },
      },
      components: { ThemeSelect: './src/components/ThemeSelect.astro' },
      lastUpdated: false,
      pagination: true,
      sidebar: [
        { label: 'Start', items: [
          { slug: 'start/what-is-quarkos' }, { slug: 'start/install' }, { slug: 'start/first-steps' },
        ] },
        { label: 'Use', collapsed: true, items: [
          { slug: 'use/boot-and-login' }, { slug: 'use/keys' }, { slug: 'use/terminal' }, { slug: 'use/windows' }, { slug: 'use/programs' }, { slug: 'use/recipes' }, { slug: 'use/commands' }, { slug: 'use/control' }, { slug: 'use/security-key' },
          { slug: 'use/notifications' }, { slug: 'use/look' }, { slug: 'use/your-own-theme' }, { slug: 'use/files' }, { slug: 'use/updates' }, { slug: 'use/troubleshooting' },
        ] },
        { label: 'Security', collapsed: true, items: [
          { slug: 'security/overview' }, { slug: 'security/disk-unlock' }, { slug: 'security/network' }, { slug: 'security/usbguard' },
          { slug: 'security/browser' }, { slug: 'security/selinux' }, { slug: 'security/browser-confinement' }, { slug: 'security/etc-drift' }, { slug: 'security/developer-tools' }, { slug: 'security/hardening' }, { slug: 'security/image-findings' },
        ] },
        { label: 'Build', collapsed: true, items: [
          { slug: 'build/building' }, { slug: 'build/procedures' }, { slug: 'build/tools' }, { slug: 'build/pipeline' }, { slug: 'build/testing' },
          { slug: 'build/verification' }, { slug: 'build/installer' }, { slug: 'build/boot-integrity' }, { slug: 'build/updates' }, { slug: 'build/lock-screen' },
        ] },
        { label: 'Design', collapsed: true, items: [
          { slug: 'design/identity' }, { slug: 'design/palette' }, { slug: 'design/generators' },
        ] },
        { slug: 'decisions' },
      ],
    }),
  ],
});
