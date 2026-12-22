# docs/

All documentation of quarkos, and the marketing page, as an [Astro](https://astro.build) + [Starlight](https://starlight.astro.build) site.

```bash
mise run docs-dev      # live reload at http://localhost:4321
mise run docs-build    # regenerate the theme, build into docs/dist
```

(or `pnpm install && pnpm dev` here; Node and pnpm come from mise.)

## Serving the built site on the development machine

The documentation is **not** part of the quarkos image. On the machine that builds the image it is served by [static-web-server](https://static-web-server.net/) as the
system service `quarkos-docs.service` (source: `quarkos-docs.service` in this folder): port 8080 on every address, serving `docs/dist`, so `mise run docs-build` (or
`pnpm build` here) updates the site at once. The binary is the official v2.44.3 musl release, checked against SHA-256 `d97a9c74be2e547c80669bcf797c1254fb3d4bac92600967081dc60f594ce30a`, in `/usr/local/bin`.

```bash
sudo install -m 0644 docs/quarkos-docs.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now quarkos-docs.service
systemctl status quarkos-docs.service      # journalctl -u quarkos-docs.service
```

## Where things are

| Path | What |
|---|---|
| `src/content/docs/` | **the documentation** (Markdown and MDX), in two parts: `guide/` (the User guide: what quarkos is, install, using it, security, hardware) and `admin/` (the Admin guide: procedures, verification, building and testing, hardening records, the design system, project history) |
| `src/pages/index.astro` | the marketing page (standalone, not Starlight): a showcase for now, with no links into the documentation, and a WebGL veil behind the headline (no library; it stands still with reduced motion) |
| `src/styles/quarkos-tokens.css`, `tokens.json` | **generated** from `design/themes/iris.toml` by `python3 design/gen-theme.py`: never edit |
| `src/styles/theme.css` | which token plays which Starlight role |
| `src/styles/landing.css` | the marketing page's styles |
| `src/assets/`, `public/` | wordmark, monogram, favicon, the screenshots in `public/shots/` |
| `astro.config.mjs` | the sidebar, the logo, the code-block themes (built from the tokens) |

## Writing a page

Add a `.md` file under `src/content/docs/guide/` or `admin/` (the User guide is for people who use quarkos, the Admin guide for people who build and test it) with `title`, `description` and `sidebar.order` in the frontmatter, and list its slug in the sidebar in `astro.config.mjs`.
No em-dashes (house style). Say what is verified and how; mark what only the laptop can show.

## Supply chain

Versions are pinned exactly in `package.json`, `pnpm-lock.yaml` is committed, and `pnpm-workspace.yaml` applies the same rules as the image's mise policy: nothing younger than 7 days,
install scripts only for the packages listed there.
