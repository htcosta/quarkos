#!/usr/bin/env python3
"""Writes the Brave Search colours of one theme from the design tokens (design/palette.py). Run from
the repo root: python3 design/gen-brave-search.py   (QUARKOS_THEME=NAME for another theme than iris;
QUARKOS_OUT=DIR to write only the file of the theme into DIR, as quarkos theme add does)

Brave Search draws everything from its own colour tokens (CSS variables such as
--color-page-background). Brave's Shields take custom filters, and one cosmetic filter,
search.brave.com##:root:style(...), puts our values on the page root. Each value is
light-dark(LIGHT, DARK), so the page follows the dark or light look of the browser with no help from
us. The accent (links, the filled buttons, the active tab) is the accent of the theme.

Written to themes/NAME/brave-search.filters between two comment lines, which is how
`quarkos theme` finds its own block in the filters of a profile and replaces it without touching
rules you added yourself. For the default theme it also writes the starting profile: the
Brave-Origin "Local State" of /etc/skel, with the filters in it and the Origin first-run answer, and
the Preferences that switch Developer mode on (the filters do nothing without it).

That Local State also turns off Brave's cache of compiled filters (the brave://flags entry
brave-adblock-dat-cache). With the cache on, the custom filters of a new profile wait until every
filter list of Brave is downloaded, so the first page has no theme, and filters changed while Brave
is closed are not read at the next start.

Needs only python3."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import palette as g

SF = os.path.join(os.path.dirname(HERE), "system_files")
SYSTEM = "QUARKOS_OUT" not in os.environ
OUT = os.environ.get("QUARKOS_OUT") or os.path.join(SF, "usr/share/quarkos/themes", g.NAME)
BEGIN = "! quarkos brave search begin (written by quarkos theme, do not edit between the lines)"
END = "! quarkos brave search end"
HOST = "search.brave.com"
RADII = {"--border-radius-full": "6px", "--border-radius-xxl": "8px", "--border-radius-xl": "8px",
         "--border-radius-l": "6px", "--search-form-radius": "8px"}


def tokens(mode):
    v = lambda k: g.val(mode, k)
    mix = g.mix
    dark = mode == "dark"
    canvas, window, raised, sel, rule, ls = (v(k) for k in ("canvas", "window", "raised", "selection", "rule", "line-strong"))
    text, muted, acc, accs, onacc, accb = (v(k) for k in ("text", "text-muted", "accent", "accent-solid", "on-accent", "accent-border"))
    surface = window if dark else raised
    tint = mix(accs, surface, 0.14 if dark else 0.10)
    tint2 = mix(accs, surface, 0.07 if dark else 0.05)
    t = {}

    def S(names, val):
        for n in names.split():
            t[n] = val

    S("--color-page-background --color-schemes-background --color-schemes-surface --color-ntp-background "
      "--color-search-background-sidebar --color-neutral-5 --color-schemes-surface-container-low "
      "--color-schemes-surface-dim --color-search-background-page --color-search-background-landing-page "
      "--color-serp-header-background", canvas)
    S("--color-container-background --color-search-background-container --color-search-background-search-bar "
      "--color-search-background-enrichment-cards --color-search-fade-solid "
      "--color-search-background-ask-input-field --color-schemes-surface-container-lowest "
      "--color-schemes-surface-bright", surface)
    t["--color-search-fade-transparent"] = surface + "00"
    t["--color-search-fade-semi-transparent"] = surface + "d9"
    S("--color-container-highlight --color-search-background-highlight --color-search-background-suggest-highlight "
      "--color-search-background-user-message-bubble --color-container-disabled --color-schemes-surface-container "
      "--color-schemes-surface-container-high --color-schemes-surface-container-highest "
      "--color-schemes-surface-variant --color-search-background-settings", sel)
    S("--color-container-interactive --color-search-background-interactive-normal "
      "--color-search-button-pale-background-normal --color-search-button-outline-outline-hover "
      "--color-schemes-primary-container --color-search-button-ask-input-field-background-normal", tint)
    S("--color-search-background-interactive-pale", tint2)
    S("--color-search-button-pale-background-hover --color-search-button-ask-input-field-background-hover",
      mix(accs, surface, 0.22 if dark else 0.18))
    S("--color-text-primary --color-schemes-on-background --color-schemes-on-surface --color-text-wordmark "
      "--color-neutral-70", text)
    S("--color-text-secondary --color-schemes-on-surface-variant --color-neutral-60", mix(text, muted, 0.5))
    S("--color-text-tertiary --color-neutral-40 --color-schemes-outline", muted)
    S("--color-text-interactive --color-icon-interactive --color-search-links-link --color-search-icon-interactive "
      "--color-schemes-primary --color-schemes-surface-tint", acc)
    S("--color-text-interactive-visited --color-link-visited", mix(acc, muted, 0.45))
    S("--color-icon-default", mix(text, muted, 0.5))
    S("--color-icon-secondary", muted)
    S("--color-divider-faint --color-divider-subtle --color-search-divider-subtle --color-search-divider-strong "
      "--color-search-divider-subtle-container --color-divider-snippet --color-desktopbrowser-omnibar-divider", rule)
    S("--color-divider-strong --color-schemes-outline-variant --color-search-divider-ask-input-field", ls)
    S("--color-divider-interactive --color-search-divider-interactive", accb)
    S("--color-button-background --color-search-button-filled-background-normal", accs)
    S("--color-search-button-filled-background-hover", acc if dark else mix(accs, text, 0.85))
    S("--color-schemes-on-primary", onacc)
    for n, k in zip((10, 20, 30, 50), (0.06, 0.12, 0.38, 0.62)):
        t[f"--color-neutral-{n}"] = mix(text, canvas, k)
    ramp = [(5, .07), (10, .14), (20, .26), (30, .42), (40, .62)] if dark else [(5, .05), (10, .10), (20, .20), (30, .45), (40, .70)]
    for n, k in ramp:
        t[f"--color-search-primary-{n}"] = t[f"--color-primary-{n}"] = mix(accs, canvas, k)
    for n, c in ((50, acc), (60, mix(acc, text, 0.5)), (70, mix(acc, text, 0.8))):
        t[f"--color-search-primary-{n}"] = t[f"--color-primary-{n}"] = c
    for k in ("error", "warning", "success", "info"):
        S(f"--color-systemfeedback-{k}-text --color-systemfeedback-{k}-icon", v(k))
        S(f"--color-systemfeedback-{k}-background", mix(v(k), surface, 0.12))
    return {k: x.lower() for k, x in t.items()}


def filters():
    light, dark = tokens("light"), tokens("dark")
    body = "; ".join(f"{k}: light-dark({light[k]}, {dark[k]}) !important" for k in light)
    # no pills: the round shapes (the search box, the buttons, the chips) get a small radius
    body += "; " + "; ".join(f"{k}: {v} !important" for k, v in RADII.items())
    # the active tab and the Ask button take the accent too: only
    # the links carry it otherwise, and iris would not look different from Brave's own blue
    return "\n".join([
        BEGIN,
        f"{HOST}##:root:style(color-scheme: light dark !important; {body})",
        f"{HOST}##:root.dark:style(color-scheme: dark !important)",
        f"{HOST}##:root.light:style(color-scheme: light !important)",
        f"{HOST}##.tab-item.active a:style(color: var(--color-text-interactive) !important; border-radius: 0 !important; "
        "box-shadow: inset 0 -2px 0 var(--color-text-interactive) !important)",
        f"{HOST}##.ask-button:style(color: var(--color-text-interactive) !important)",
        f"{HOST}###searchform:style(border-radius: 8px !important)",
        f"{HOST}##.home-quick-nav a:style(border-radius: 6px !important)",
        # text only: no site icons next to the results and no picture cards
        f"{HOST}##.favicon-wrapper:style(display: none !important)",
        f"{HOST}##.enrichment-card-image-wrapper:style(display: none !important)",
        f"{HOST}##.thumbnail:style(display: none !important)",
        END,
        "",
    ])


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(data)


text = filters()
write(os.path.join(OUT, "brave-search.filters"), text)
if SYSTEM and g.NAME == "iris":
    # the starting profile of a new account: the free edition accepted (Brave Origin's first-run
    # page) and the Brave Search colours of the default theme
    state = {"brave": {"origin": {"free_tier_accepted": True}, "ad_block": {"custom_filters": text}},
             "browser": {"enabled_labs_experiments": ["brave-adblock-dat-cache@2"]}}
    base = os.path.join(SF, "etc/skel/.config/BraveSoftware/Brave-Origin")
    write(os.path.join(base, "Local State"), json.dumps(state, separators=(",", ":")) + "\n")
    # custom filters only work with Developer mode on (Shields, Content Filters)
    # Zyyy is the script of everything that has no own entry
    fonts = {k: {"Zyyy": v} for k, v in (("standard", "Inter"), ("serif", "Liberation Serif"),
             ("sansserif", "Inter"), ("fixed", "JetBrainsMono Nerd Font Mono"))}
    prefs = {"brave": {"ad_block": {"developer_mode": True}}, "webkit": {"webprefs": {"fonts": fonts}}}
    write(os.path.join(base, "Default/Preferences"), json.dumps(prefs, separators=(",", ":")) + "\n")
print("brave search files written:", g.NAME)
